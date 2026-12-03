# efcore-patterns: transactions, concurrency and reads

Part of the `efcore-patterns` skill, kept here so the skill itself stays whole after a compact.

## 7. Transactions with retries

<!-- sample: tests/SkillSamples.Tests/EfCore/TransactionalSave.cs -->
```csharp
public static class TransactionalSave
{
    /// <summary>
    /// With EnableRetryOnFailure, a transaction opened outside the execution strategy throws. Inside it, the
    /// whole unit runs again after a transient failure. So the unit creates its own entities and calls
    /// SaveChangesAsync itself, as often as it needs, and does only database work (no HTTP, no Kafka).
    /// Each attempt starts with an empty change tracker: entities from a rolled-back attempt would
    /// otherwise look saved and be skipped. Anything tracked before the call is dropped too.
    /// </summary>
    public static Task<T> InTransactionAsync<T>(this DbContext db, Func<CancellationToken, Task<T>> unit, CancellationToken ct) =>
        db.Database.CreateExecutionStrategy().ExecuteAsync(
            async attemptCt =>
            {
                db.ChangeTracker.Clear();
                await using var tx = await db.Database.BeginTransactionAsync(attemptCt);
                var result = await unit(attemptCt);
                await tx.CommitAsync(attemptCt);
                return result;
            },
            ct);
}
```

```csharp
var orderId = await db.InTransactionAsync(async ct =>
{
    var order = Order.Place(command.PatientId, command.Total);   // created inside: a retry starts again here
    db.Orders.Add(order);
    await db.SaveChangesAsync(ct);
    db.Payments.Add(Payment.Pending(order.Id, command.Total));
    await db.SaveChangesAsync(ct);
    return order.Id;
}, ct);
```

Tested: with `EnableRetryOnFailure`, a transaction opened directly throws `InvalidOperationException`;
the same work through the helper commits. With a transient failure on the second of two saves, the retry
commits both rows once.
- First ask whether one save does it: with a navigation (`order.AddPayment(...)`) EF inserts both in one
  `SaveChangesAsync`, which is already a transaction and is retried on its own.
- A commit whose reply is lost to a dropped connection is retried too, and can insert twice. Where that
  matters (payments), give the row a unique idempotency key.

## 8. Concurrency

The token is `xmin` (a `uint`) on PostgreSQL and a `rowversion` (8 bytes) on SQL Server, mapped as the
shadow property in §2. The client gets it as an opaque string and sends it back:

<!-- sample: tests/SkillSamples.Tests/EfCore/VersionToken.cs -->
```csharp
/// <summary>
/// The concurrency token as the client sees it: an opaque string. PostgreSQL's xmin is a uint, SQL
/// Server's rowversion is 8 bytes, and the client doesn't need to know which.
/// </summary>
public static class VersionToken
{
    public static string Read(DbContext db, object entity) =>
        db.Entry(entity).Property(VisitConfiguration.Version).CurrentValue switch
        {
            uint xmin => xmin.ToString(CultureInfo.InvariantCulture),
            byte[] rowVersion => Convert.ToBase64String(rowVersion),
            var other => throw new InvalidOperationException($"Unexpected concurrency token {other?.GetType().Name}"),
        };

    /// <summary>The save compares against the version the client loaded, not the one loaded just now.</summary>
    public static void Expect(DbContext db, object entity, string token)
    {
        var property = db.Entry(entity).Property(VisitConfiguration.Version);
        property.OriginalValue = property.Metadata.ClrType == typeof(uint)
            ? uint.Parse(token, CultureInfo.InvariantCulture)
            : Convert.FromBase64String(token);
    }
}
```

```csharp
var visit = await db.Visits.SingleAsync(v => v.Id == id, ct);
VersionToken.Expect(db, visit, request.Version);   // the version the client loaded, not the one loaded just now
visit.Amend(request.Notes);
await db.SaveChangesAsync(ct);                     // DbUpdateConcurrencyException if someone saved in between
```

Without `Expect`, the check only covers the milliseconds between this request's load and save; two
admins with the form open for minutes overwrite each other silently.

Tested: two requests edit the same visit; the second `SaveChangesAsync` throws
`DbUpdateConcurrencyException`. Return that as a conflict (409, a Result) and let the user reload.
Don't catch it, reload and save again: that overwrites the first user's change without telling anyone.

Tested as a story: a patient edits the same note on a phone and a tablet. The phone saves; the tablet's
save is refused; the tablet reloads, sees the phone's text, adds to it, and the audit names the last edit.

## 9. Reads

- A projection (`Select` into a DTO) for every read; lists never return whole patient entities.
  `AsNoTracking()` on a read that returns entities. A projection to plain values tracks nothing already,
  so `AsNoTracking()` there changes nothing and isn't a review finding; an entity inside a projection
  (`new { Visit = v }`) is tracked (both tested).
- Keyset paging (`WHERE id > @after ORDER BY id`), not `Skip`/`Take`, on anything that grows
  (`rules/performance.md`).
- **The page order is unique.** Sorting by a column rows can share (a timestamp, a status, a name) and
  paging on it loses rows: a cursor of "later than the last row" skips the rest of that row's ties.
  Tested as a story: five visits saved in one instant, paged two at a time by time alone, show two and
  lose three, with no error. End the order with the id and put the id in the cursor:

<!-- sample: tests/SkillSamples.Tests/EfCore/VisitPages.cs -->
```csharp
    public static Task<List<VisitRow>> NextAsync(VisitsDbContext db, VisitCursor? after, int size, CancellationToken ct)
    {
        var visits = db.Visits.AsQueryable();
        if (after is not null)
        {
            visits = visits.Where(v => v.CreatedAt > after.CreatedAt || (v.CreatedAt == after.CreatedAt && v.Id > after.Id));
        }

        return visits
            .OrderBy(v => v.CreatedAt).ThenBy(v => v.Id)
            .Take(size)
            .Select(v => new VisitRow(v.Id, v.CreatedAt, v.Notes))
            .ToListAsync(ct);
    }
```

  The same holds for `Skip`/`Take`: the database promises no order among ties, so two requests can
  return them differently, and a row shows on two pages or on none. An index on `(CreatedAt, Id)` serves
  the cursor.
- `AsSplitQuery()` when including two or more collections; `Include` chains no deeper than two levels.
  What it costs: one round trip per collection, and the queries don't see the same moment. A row
  changed between them gives a parent and children that never existed together. When that matters, run
  them in a transaction at snapshot or repeatable-read isolation. With `Skip`/`Take`, the order must be
  unique, or the parents and their children come from different pages.
- **`AsNoTracking()` copies shared rows.** Fifty visits that include the same doctor get fifty doctor
  objects. Usually harmless; when the results are big or the code compares references, use
  `AsNoTrackingWithIdentityResolution()`, which shares one instance per key and still tracks nothing. A
  projection avoids the question.
- Compiled queries (`EF.CompileAsyncQuery`) only for a measured hot path. Reports and complex reads go to
  Dapper.
- Slow queries show up as database spans in Elastic APM (`observability`); no logging interceptor needed.
- **A local day is a UTC range.** Timestamps are stored in UTC, so "visits on 10 October" in Riyadh is
  `>= 2026-10-09T21:00Z` and `< 2026-10-10T21:00Z`: build it from local midnight with the zone's offset,
  then `ToUniversalTime()` (Npgsql only takes offset 0 for `timestamptz`). Tested on a slim image (no
  tzdata, the pod in UTC): a 23:30 visit is in the day, a 00:30 one isn't. `RiyadhTime` (`localization`)
  falls back to a fixed UTC+3 when tzdata is missing.
