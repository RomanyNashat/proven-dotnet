# outbox: the outbox on MongoDB

Part of the `outbox` skill, kept here so the skill itself stays whole after a compact.

## MongoDB

Same pattern, MongoDB shapes. The code in this section is compiled and run in CI against a real MongoDB 7
replica set (`tests/SkillSamples.Tests/MongoOutbox/`), including the failure cases.

**Two ways to make the event atomic with the data:**
- **An `outbox` collection, written in a multi-document transaction.** This is the general shape and
  works for any write. Transactions need a replica set, which production MongoDB is.
- **Pending events embedded in the changed document itself**, as an array on the aggregate. A
  single-document write is atomic without a transaction. It fits when one aggregate changes at a time;
  the relay then reads documents that have pending events and removes each one after publishing.

The rest of this section is the collection shape.

**The message** (the conventions: `ObjectId` ids, camelCase fields, enums as strings; see
`mongodb-patterns`):

<!-- sample: tests/SkillSamples.Tests/MongoOutbox/OutboxMessage.cs -->
```csharp
public sealed class OutboxMessage
{
    public ObjectId Id { get; init; } = ObjectId.GenerateNewId();   // also the event id consumers dedupe on
    public required string Type { get; init; }
    public required string AggregateId { get; init; }               // the Kafka key: one aggregate's events stay in order
    public required string Payload { get; init; }                   // JSON; keep it small, ids not documents
    public required DateTime OccurredAt { get; init; }
    public OutboxStatus Status { get; set; } = OutboxStatus.Pending;
    public DateTime? PublishedAt { get; set; }
    public int Attempts { get; set; }
    public string? LastError { get; set; }

    public static OutboxMessage For<TEvent>(TEvent @event, string aggregateId, DateTime occurredAt)
        where TEvent : notnull => new()
        {
            Type = typeof(TEvent).Name,
            AggregateId = aggregateId,
            Payload = JsonSerializer.Serialize(@event),
            OccurredAt = occurredAt,
        };
}
```

**Writing it, in the same transaction as the data** (the callback API retries transient errors, so the
callback can run more than once; nothing inside it may call the broker):

<!-- sample: tests/SkillSamples.Tests/MongoOutbox/BookingService.cs -->
```csharp
        using var session = await client.StartSessionAsync(cancellationToken: ct);
        await session.WithTransactionAsync(async (s, token) =>
        {
            await _appointments.InsertOneAsync(s, appointment, cancellationToken: token);
            await _outbox.InsertOneAsync(s,
                OutboxMessage.For(booked, appointment.Id.ToString(), time.GetUtcNow().UtcDateTime),
                cancellationToken: token);
            return true;   // no broker call in here: the callback can run more than once
        }, cancellationToken: ct);

        return appointment;
    }
}
```
Tested: when the callback throws after both inserts, neither document is saved.

**The relay: oldest first, stop at the first failure.** Events of one aggregate must leave in order, so
the relay never skips past a message it failed to publish:

<!-- sample: tests/SkillSamples.Tests/MongoOutbox/OutboxRelay.cs -->
```csharp
        var pending = await _outbox
            .Find(m => m.Status == OutboxStatus.Pending)
            .SortBy(m => m.OccurredAt).ThenBy(m => m.Id)
            .Limit(batchSize)
            .ToListAsync(ct);

        var published = 0;
        foreach (var message in pending)
        {
            try
            {
                await publisher.PublishAsync(message, ct);
            }
            catch (Exception ex) when (!ct.IsCancellationRequested)
            {
                await _outbox.UpdateOneAsync(m => m.Id == message.Id,
                    Builders<OutboxMessage>.Update.Inc(m => m.Attempts, 1).Set(m => m.LastError, ex.GetType().Name),
                    cancellationToken: ct);
                break;   // keep the order: retry this one first on the next run
            }

            await _outbox.UpdateOneAsync(m => m.Id == message.Id,
                Builders<OutboxMessage>.Update
                    .Set(m => m.Status, OutboxStatus.Published)
                    .Set(m => m.PublishedAt, time.GetUtcNow().UtcDateTime),
                cancellationToken: ct);
            published++;
        }

        return published;
    }
}
```
After publishing, the message is marked `Published` with `PublishedAt`. A crash between the two
publishes it again, which is why consumers dedupe on the message `Id` (below). Store the exception
**type** in `LastError`, never its message, which can echo patient data.

**One relay at a time.** With several pods, two relays would publish the same messages and break the
order. A lease document makes one pod the publisher; it renews the lease on each run, and if it dies,
another pod takes over when the lease expires:

<!-- sample: tests/SkillSamples.Tests/MongoOutbox/RelayLease.cs -->
```csharp
        var now = time.GetUtcNow().UtcDateTime;
        var filter = Builders<LeaseDocument>.Filter.Eq(l => l.Name, Name)
                   & (Builders<LeaseDocument>.Filter.Lt(l => l.ExpiresAt, now)
                      | Builders<LeaseDocument>.Filter.Eq(l => l.Owner, owner));
        var update = Builders<LeaseDocument>.Update
            .Set(l => l.Owner, owner)
            .Set(l => l.ExpiresAt, now + duration);
        try
        {
            await _leases.FindOneAndUpdateAsync(filter, update,
                new FindOneAndUpdateOptions<LeaseDocument> { IsUpsert = true }, ct);
            return true;
        }
        catch (MongoCommandException ex) when (ex.Code == 11000)
        {
            return false;   // someone else holds a live lease: the upsert hit the existing _id
        }
    }
}
```
Run it from a `BackgroundService` on a `PeriodicTimer` (see `worker-patterns`): acquire or renew the
lease, then `PublishPendingAsync`. Keep the lease a few times longer than one run.

**Indexes, as a reviewed script** (the app never creates indexes at startup):
```javascript
// db-scripts/mongo/outbox-indexes.js — run by the pipeline/DBA with mongosh
db.outbox.createIndex({ occurredAt: 1, _id: 1 },
  { name: "ix_pending_occurredAt", partialFilterExpression: { status: "Pending" } });
db.outbox.createIndex({ publishedAt: 1 },
  { name: "ix_ttl_published_7d", expireAfterSeconds: 604800 });   // pending messages have no date, so they never expire
```
Tested: the relay's query uses `ix_pending_occurredAt`, and the stored field names match the script.

**Change streams instead of polling** (`mongodb-patterns` §8) cut the latency to near zero. But the
consumer must persist its resume token, still needs a single active reader to keep the order, and still
has to mark messages published. Start with polling; move only when the latency matters.
