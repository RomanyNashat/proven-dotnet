---
name: outbox
description: "Transactional outbox: publish an event only if the database write commits (dual write), relay rows to the broker, an inbox for consumers."
---

# Transactional Outbox — reliable event publishing

Solves the **dual-write problem**: a service that saves business data *and* publishes an event has
two separate systems (its DB and the message broker) that can't commit atomically. Save the order →
crash before publishing → the event is lost forever, and no one downstream knows the order exists.
The outbox makes the event part of the same transaction as the data.

## The pattern
1. In the **same DB transaction** as the business write, insert a row into an `outbox` table
   describing the event (type, payload JSON, timestamp, status).
2. Commit. Now the data and the intent-to-publish are atomic — either both land or neither does.
3. A **background relay** reads unpublished outbox rows, publishes them to the broker (Kafka/RabbitMQ),
   and marks them published.

If the relay crashes mid-publish, the row is still `unpublished`, so it retries on restart. Nothing is
lost. The cost: the event is published **at-least-once** (a crash after publish but before marking
done → republish), so consumers must be **idempotent**.

## EF Core: PostgreSQL and SQL Server

In `references/efcore.md`: read it when the service is on EF Core.

## MongoDB

In `references/mongodb.md`: read it when the service is on MongoDB.

## The consumer side: the inbox (non-negotiable)

Delivery is at-least-once, so **every consumer must be idempotent**: processing a message twice must
have the same effect as once. The reliable way is an inbox row in the same transaction as the change:

<!-- sample: tests/SkillSamples.Tests/EfOutbox/Inbox.cs -->
```csharp
public sealed class InboxMessage
{
    public required string Consumer { get; init; }
    public required string MessageId { get; init; }
    public required DateTimeOffset ProcessedAt { get; init; }
}

public sealed class ClinicDailyCount
{
    public int ClinicId { get; init; }
    public DateOnly Day { get; init; }
    public int Booked { get; set; }
}

// An idempotent consumer. The inbox row and the change commit in one transaction, so a message is
// applied once however often it arrives. Two deliveries at the same moment: the second claim waits for
// the first transaction, then inserts nothing, and the handler skips. A service has one engine and
// keeps one branch.
public sealed class AppointmentBookedConsumer(ClinicDbContext db, TimeProvider time)
{
    private const string Name = "clinic-stats";

    public async Task<bool> HandleAsync(string messageId, AppointmentBooked booked, CancellationToken ct)
    {
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        var now = time.GetUtcNow();
        // The clinic's own day: a 01:00 appointment in Riyadh is 22:00 UTC the day before.
        var day = DateOnly.FromDateTime(TimeZoneInfo.ConvertTime(booked.StartsAt, RiyadhTime.Zone).DateTime);
        if (db.Database.IsSqlServer())
        {
            // UPDLOCK + HOLDLOCK: a second delivery waits on the key range, then finds the row.
            var claimedHere = await db.Database.ExecuteSqlAsync($"""
                INSERT INTO inbox (consumer, message_id, processed_at)
                SELECT {Name}, {messageId}, {now.UtcDateTime}
                WHERE NOT EXISTS (SELECT 1 FROM inbox WITH (UPDLOCK, HOLDLOCK) WHERE consumer = {Name} AND message_id = {messageId})
                """, ct);
            if (claimedHere == 0)
            {
                return false;   // already applied
            }

            await db.Database.ExecuteSqlAsync($"""
                UPDATE clinic_daily_counts WITH (UPDLOCK, HOLDLOCK) SET booked = booked + 1 WHERE clinic_id = {booked.ClinicId} AND day = {day};
                IF @@ROWCOUNT = 0 INSERT INTO clinic_daily_counts (clinic_id, day, booked) VALUES ({booked.ClinicId}, {day}, 1);
                """, ct);
        }
        else
        {
            var claimed = await db.Database.ExecuteSqlAsync(
                $"INSERT INTO inbox (consumer, message_id, processed_at) VALUES ({Name}, {messageId}, {now}) ON CONFLICT DO NOTHING", ct);
            if (claimed == 0)
            {
                return false;   // already applied
            }

            await db.Database.ExecuteSqlAsync($"""
                INSERT INTO clinic_daily_counts (clinic_id, day, booked) VALUES ({booked.ClinicId}, {day}, 1)
                ON CONFLICT (clinic_id, day) DO UPDATE SET booked = clinic_daily_counts.booked + 1
                """, ct);
        }

        await tx.CommitAsync(ct);
        return true;
    }
}
```

Tested on both engines: ten deliveries of the same message at the same moment change the count once.
As a story: the broker is down all morning; bookings still save, the relay sends nothing, and when the
broker is back they go out oldest first; a redelivered event counts once.

**The day is the clinic's, not UTC's.** This consumer used to count by `StartsAt.UtcDateTime`, so a
01:30 booking in Riyadh landed on the day before. A production test (no tzdata, the pod in UTC) caught
it; the count now uses the clinic's time zone (`RiyadhTime`, `localization`).
On SQL Server, a plain `IF NOT EXISTS ... INSERT` is not enough: two transactions both see no row, and
one fails on the key. `UPDLOCK, HOLDLOCK` makes the second wait on the key range, then find the row. The inbox key is
(consumer, message id), so two consumers in one service can each process the same message. Clean the
table with a job that deletes rows older than the topic's retention; a message older than that can't be
redelivered.

Not this: "check Redis for the id, handle, then mark Redis". Two deliveries at once both pass the check.

## When to reach for it
- Any "save data AND publish an event" flow where losing the event is unacceptable (orders, payments,
  state changes other services depend on). If you run Kafka or RabbitMQ, you almost certainly have
  dual-writes that need this.
- For a turnkey library that bundles the outbox + relay, see DotNetCore.CAP (the `cap-library` per-project skill).

## See also
- **`efcore-patterns`** — §5 says why events are never published from a `SaveChanges` interceptor, and
  §1/§4 how interceptors work with pooled contexts.
- **`polly-resilience`** — the relay retries against a broker that will sometimes be unavailable.

## Rules
- Event row and business data commit in the **same transaction** — that's the whole point.
- Consumers are idempotent, always: an inbox row in the same transaction as the change.
- One relay at a time (an advisory lock on PostgreSQL, `sp_getapplock` on SQL Server, a lease on
  MongoDB). `SKIP LOCKED` / `READPAST` with several relays avoids duplicates but breaks the order of one
  aggregate's events.
- Don't put huge payloads in the outbox; store an id/reference if the payload is large.
