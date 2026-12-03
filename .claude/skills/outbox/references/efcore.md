# outbox: the outbox on EF Core (PostgreSQL and SQL Server)

Part of the `outbox` skill, kept here so the skill itself stays whole after a compact.

## EF Core: PostgreSQL and SQL Server

The code in this section is compiled and run in CI against **both** PostgreSQL 17 and SQL Server 2022
(`tests/SkillSamples.Tests/EfOutbox/`); the same tests run on each engine: the row and the data commit
together or not at all, the relay keeps the order and stops at a failure, only one pod relays, and ten
simultaneous deliveries of one message change the data once.

Where the engines differ, the samples carry both branches so CI checks both. A service has one engine
and keeps only its own branch.

| | PostgreSQL | SQL Server |
|---|---|---|
| Payload | `jsonb` (allowed on PostgreSQL) | `nvarchar(4000)`: no `(max)`, so events carry ids, not documents |
| Timestamps | `timestamptz` | `datetime2(3)` in UTC, with a converter for `DateTimeOffset` (`efcore-patterns` §2) |
| Keys | `UseIdentityAlwaysColumn()`, HiLo sequence | `UseIdentityColumn()`, HiLo sequence |
| One relay | `pg_try_advisory_xact_lock` | `sp_getapplock` owned by the transaction |
| Inbox claim | `INSERT ... ON CONFLICT DO NOTHING` | `INSERT ... WHERE NOT EXISTS (... WITH (UPDLOCK, HOLDLOCK))` |

**The table** (DBA rules: bounded strings, UTC timestamps, `bigint` identity for a table that grows; the
column types per engine are in `ClinicDbContext.cs` in the samples folder):

<!-- sample: tests/SkillSamples.Tests/EfOutbox/OutboxMessage.cs -->
```csharp
public sealed class OutboxMessage
{
    public long Id { get; private set; }                    // bigint identity: the order, and the id consumers dedupe on
    public required string Type { get; init; }
    public required string AggregateKey { get; init; }      // the Kafka key: one aggregate's events stay in order
    public required string Payload { get; init; }           // jsonb; ids, not whole documents
    public required DateTimeOffset OccurredAt { get; init; }
    public DateTimeOffset? PublishedAt { get; set; }
    public int Attempts { get; set; }
    public string? LastError { get; set; }

    public static OutboxMessage From(IDomainEvent domainEvent, string aggregateKey, DateTimeOffset now) => new()
    {
        Type = domainEvent.GetType().Name,
        AggregateKey = aggregateKey,
        Payload = JsonSerializer.Serialize(domainEvent, domainEvent.GetType()),
        OccurredAt = now,
    };
}
```

**Events need the aggregate's id, which an identity column only assigns during the INSERT.** Give the
aggregate a HiLo key (`UseHiLo("appointments_hilo")`, still an `int`), and add it with `AddAsync` (HiLo
may fetch the next block of ids). Events are raised as factories and built when SaveChanges collects
them, by which time the id exists:

<!-- sample: tests/SkillSamples.Tests/EfOutbox/Aggregates.cs -->
```csharp
public interface IDomainEvent;

public abstract class AggregateRoot
{
    private readonly List<Func<IDomainEvent>> _events = [];

    public abstract string AggregateKey { get; }

    public bool HasDomainEvents => _events.Count > 0;

    // Events are built when SaveChanges collects them, not when they're raised, so they can carry an id
    // assigned in between: HiLo gives the aggregate its id when it's added to the context.
    public IReadOnlyList<IDomainEvent> CollectDomainEvents() => _events.Select(create => create()).ToList();

    public void ClearDomainEvents() => _events.Clear();

    protected void Raise(Func<IDomainEvent> domainEvent) => _events.Add(domainEvent);
}

public sealed record AppointmentBooked(int AppointmentId, int ClinicId, DateTimeOffset StartsAt) : IDomainEvent;

public sealed record AppointmentCancelled(int AppointmentId) : IDomainEvent;

public sealed class Appointment : AggregateRoot
{
    private Appointment()
    {
    }

    public int Id { get; private set; }
    public int ClinicId { get; private set; }
    public DateTimeOffset StartsAt { get; private set; }
    public string? Notes { get; private set; }
    public bool IsCancelled { get; private set; }

    public override string AggregateKey => $"appointment-{Id}";

    public static Appointment Book(int clinicId, DateTimeOffset startsAt, string? notes)
    {
        var appointment = new Appointment { ClinicId = clinicId, StartsAt = startsAt, Notes = notes };
        appointment.Raise(() => new AppointmentBooked(appointment.Id, appointment.ClinicId, appointment.StartsAt));
        return appointment;
    }

    public void Cancel()
    {
        if (IsCancelled)
        {
            return;
        }

        IsCancelled = true;
        Raise(() => new AppointmentCancelled(Id));
    }
}
```

**The interceptor** writes the rows inside the same SaveChanges, so application code only raises events:

<!-- sample: tests/SkillSamples.Tests/EfOutbox/OutboxInterceptor.cs -->
```csharp
// Turns the domain events on tracked aggregates into outbox rows inside the same SaveChanges, so they
// commit or fail with the data. Application code raises events and never writes the outbox by hand.
public sealed class OutboxInterceptor(TimeProvider time) : SaveChangesInterceptor
{
    public override InterceptionResult<int> SavingChanges(DbContextEventData eventData, InterceptionResult<int> result)
    {
        AddOutboxMessages(eventData.Context);
        return result;
    }

    public override ValueTask<InterceptionResult<int>> SavingChangesAsync(
        DbContextEventData eventData, InterceptionResult<int> result, CancellationToken cancellationToken = default)
    {
        AddOutboxMessages(eventData.Context);
        return ValueTask.FromResult(result);
    }

    private void AddOutboxMessages(DbContext? db)
    {
        if (db is null)
        {
            return;
        }

        var now = time.GetUtcNow();
        var aggregates = db.ChangeTracker.Entries<AggregateRoot>()
            .Select(e => e.Entity)
            .Where(a => a.HasDomainEvents)
            .ToList();   // materialise first: adding rows below changes the tracker
        foreach (var aggregate in aggregates)
        {
            foreach (var domainEvent in aggregate.CollectDomainEvents())
            {
                db.Set<OutboxMessage>().Add(OutboxMessage.From(domainEvent, aggregate.AggregateKey, now));
            }

            // Safe even if the save then fails: the rows stay tracked as Added, so a retried
            // SaveChanges (an execution strategy) still inserts them.
            aggregate.ClearDomainEvents();
        }
    }
}
```

Register it on the context: `options.UseNpgsql(cs)` (or `UseSqlServer(cs)`) `.AddInterceptors(new OutboxInterceptor(TimeProvider.System))`.

**The relay: one at a time, oldest first, stop at the first failure.**

<!-- sample: tests/SkillSamples.Tests/EfOutbox/OutboxRelay.cs -->
```csharp
public interface IOutboxPublisher
{
    Task PublishAsync(OutboxMessage message, CancellationToken ct);
}

// Oldest first, stop at the first failure, and one relay at a time. Several relays with FOR UPDATE SKIP
// LOCKED don't publish a row twice, but they do break the order: one relay holds an appointment's first
// event while another skips past it and publishes the second.
public sealed class OutboxRelay(ClinicDbContext db, IOutboxPublisher publisher, TimeProvider time)
{
    private const long RelayLockKey = 7_410_001;   // any constant, unique per service database
    private const string RelayLockName = "outbox-relay";

    public async Task<int> PublishPendingAsync(int batchSize, CancellationToken ct)
    {
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        if (!await TryTakeRelayLockAsync(ct))
        {
            return 0;   // another pod is relaying
        }

        var batch = await db.Outbox
            .Where(m => m.PublishedAt == null)
            .OrderBy(m => m.Id)
            .Take(batchSize)
            .ToListAsync(ct);

        var published = 0;
        foreach (var message in batch)
        {
            try
            {
                await publisher.PublishAsync(message, ct);
            }
            catch (Exception ex) when (!ct.IsCancellationRequested)
            {
                message.Attempts++;
                message.LastError = ex.GetType().Name;   // the type: a message can echo patient data
                break;                                   // keep the order: this one goes first next time
            }

            message.PublishedAt = time.GetUtcNow();
            published++;
        }

        await db.SaveChangesAsync(ct);
        await tx.CommitAsync(ct);
        return published;
    }

    /// <summary>
    /// A lock owned by the transaction: released at commit or rollback, and by the database if the pod
    /// dies. PostgreSQL: an advisory lock. SQL Server: sp_getapplock (0 or 1 = granted, negative = not).
    /// </summary>
    private async Task<bool> TryTakeRelayLockAsync(CancellationToken ct)
    {
        if (!db.Database.IsSqlServer())
        {
            return await db.Database
                .SqlQuery<bool>($"SELECT pg_try_advisory_xact_lock({RelayLockKey}) AS \"Value\"")
                .SingleAsync(ct);
        }

        var result = new SqlParameter("@result", SqlDbType.Int) { Direction = ParameterDirection.Output };
        await db.Database.ExecuteSqlRawAsync(
            "EXEC @result = sp_getapplock @Resource = @name, @LockMode = 'Exclusive', @LockOwner = 'Transaction', @LockTimeout = 0",
            [result, new SqlParameter("@name", RelayLockName)], ct);
        return (int)result.Value >= 0;
    }
}
```

Both locks belong to the transaction: they're released at commit or rollback, and by the database if
the pod dies, so a crashed relay never blocks the next one. On SQL Server, `sp_getapplock` returns 0 or 1
when granted and a negative number when not; `@LockTimeout = 0` means "don't wait".

The batch holds a transaction while it publishes, so keep batches small (tens, not thousands). Run it
from a `BackgroundService` on a `PeriodicTimer` (`worker-patterns`), with a new scope (and DbContext) per
run. The publisher sends `AggregateKey` as the Kafka key and the outbox `Id` in a header, which is what
consumers dedupe on (`kafka-patterns`).

**CDC instead of polling.** Debezium tailing the outbox table (logical replication on PostgreSQL, CDC on
SQL Server) removes the polling load and most of the latency, at the cost of running Debezium. Start
with polling; move when the latency or the load matters (`postgresql-patterns`, `sqlserver-patterns`).
