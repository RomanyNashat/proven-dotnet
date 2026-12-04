# Across services: one journey, two services, real Kafka and PostgreSQL

Read this when a story's effect lands in another service: a write in one service's API that the other
service learns of from a topic. The test hosts both services in-process, each with its own database, and
joins them only by the topic, as production does. It writes through the first service's API and reads the
effect back through the second's, polling to a deadline (`rules/testing.md`: never a sleep, never the
other service's tables). No images or Dockerfiles: the services are the code under test.

The sample is `tests/SkillSamples.Tests/CrossService/`, run in CI against PostgreSQL 17 and Kafka 3.9: the
visits service (a patient cancels a visit; the cancellation leaves through its outbox) and the refunds
service (it refunds each cancellation once, and shows the refund through its own API).

## The sending side: the outbox, relayed to the topic

The cancellation and its outbox row commit in one `SaveChanges` (the `outbox` skill's interceptor). A
relay publishes the rows in order, keyed by the visit, with the row's id as the message id consumers
dedupe on.

<!-- sample: tests/SkillSamples.Tests/CrossService/VisitsService.cs -->
```csharp
// One relay per service here. With several pods, take the relay lock first, as the outbox skill's
// OutboxRelay does, or two pods publish the same rows out of order.
public sealed class OutboxToKafka(IServiceScopeFactory scopes, IProducer<string, string> producer, string topic, TimeProvider time)
    : BackgroundService
{
    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var tick = new PeriodicTimer(TimeSpan.FromMilliseconds(100), time);
        while (await tick.WaitForNextTickAsync(stoppingToken))
        {
            await using var scope = scopes.CreateAsyncScope();
            var db = scope.ServiceProvider.GetRequiredService<VisitsDb>();
            var pending = await db.Outbox.Where(m => m.PublishedAt == null).OrderBy(m => m.Id).Take(50).ToListAsync(stoppingToken);
            foreach (var message in pending)
            {
                await producer.ProduceAsync(topic, new Message<string, string>
                {
                    Key = message.AggregateKey,
                    Value = message.Payload,
                    // The id consumers dedupe on: a relay that dies after publishing and before saving
                    // publishes the row again, with the same id.
                    Headers = new Headers { { "message-id", Encoding.UTF8.GetBytes(message.Id.ToString(System.Globalization.CultureInfo.InvariantCulture)) } },
                }, stoppingToken);
                message.PublishedAt = time.GetUtcNow();
                await db.SaveChangesAsync(stoppingToken);
            }
        }
    }
}
```

## The receiving side: applied once

At-least-once delivery means the same message can come twice: a relay that died between publishing and
saving, or a consumer that crashed before storing its offset. The inbox row and the refund commit together,
so the second arrival changes nothing. The consumer loop is `kafka-patterns`' `KafkaConsumerWorker`.

<!-- sample: tests/SkillSamples.Tests/CrossService/RefundsService.cs -->
```csharp
public sealed class RefundOnVisitCancelled(RefundsDb db, TimeProvider time) : IKafkaMessageHandler
{
    public async Task HandleAsync(ConsumeResult<string, string> message, CancellationToken ct)
    {
        var messageId = Encoding.UTF8.GetString(message.Message.Headers.GetLastBytes("message-id"));
        var cancelled = JsonSerializer.Deserialize<VisitCancelled>(message.Message.Value)
            ?? throw new InvalidOperationException("an empty VisitCancelled");
        var now = time.GetUtcNow();

        await using var tx = await db.Database.BeginTransactionAsync(ct);
        var claimed = await db.Database.ExecuteSqlAsync(
            $"INSERT INTO inbox (\"MessageId\", \"ProcessedAt\") VALUES ({messageId}, {now}) ON CONFLICT DO NOTHING", ct);
        if (claimed == 0)
        {
            return;   // applied before: a relay that published twice, or a redelivery after a crash
        }

        db.Refunds.Add(new Refund { VisitId = cancelled.VisitId, PatientId = cancelled.PatientId, Amount = cancelled.Fee, CreatedAt = now });
        await db.SaveChangesAsync(ct);
        await tx.CommitAsync(ct);
    }
}
```

## The journey, and the story that matters

Each test starts the services it needs: in-process hosts on the test server, one database each, a topic of
its own with one partition. The story below is the one a cross-service change most often breaks: the
other service is down when the event leaves, and must catch up, once.

<!-- sample: tests/SkillSamples.Tests/CrossService/CrossServiceTests.cs -->
```csharp
    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public async Task Story_TheRefundsConsumerIsDownWhenAVisitIsCancelled_ItComesBack_AndRefundsOnce()
    {
        _journey = "refund-after-consumer-outage";
        // Given the refunds service's API is up but its consumer isn't
        var visits = await StartAsync(VisitsService.Build(databases.VisitsDb, CrossServiceFixture.Kafka, _topic));
        var refundsApi = await StartAsync(Refunds(consume: false));
        var visit = await BookAsync(visits, fee: 80.00m);

        // When the visit is cancelled while it is down
        (await Call(visits, HttpMethod.Post, $"/visits/{visit.Id}/cancel")).StatusCode.Should().Be(HttpStatusCode.NoContent);
        (await RefundsOf(refundsApi, visit.Id)).Should().BeEmpty("nothing consumes the topic yet");

        // Then, once a pod with the consumer starts, the refund appears, once
        await StartAsync(Refunds(consume: true));
        (await PollAsync(refundsApi, visit.Id, count: 1)).Should().ContainSingle().Which.Amount.Should().Be(80.00m);
    }
```

The read goes through the API to a deadline:

<!-- sample: tests/SkillSamples.Tests/CrossService/CrossServiceTests.cs -->
```csharp
    // A later effect is polled through the API to a deadline, never slept on.
    private async Task<List<RefundView>> PollAsync(WebApplication refunds, int visitId, int count)
    {
        var until = DateTimeOffset.UtcNow + Deadline;
        while (true)
        {
            var found = await RefundsOf(refunds, visitId);
            if (found.Count >= count || DateTimeOffset.UtcNow > until)
            {
                found.Should().HaveCount(count, $"the refund for visit {visitId} should show within {Deadline.TotalSeconds:0} s");
                return found;
            }

            await Task.Delay(100);
        }
    }
```

The other tests in the file: the happy path; a message published twice is refunded once (a second
cancellation behind it on the one partition shows the repeat was handled, so the test never waits on
nothing); another patient sees no refund for a visit that isn't theirs; and a production test under a
slim image's conditions.

## When to write one

- A story whose acceptance criterion is seen in another service: one journey like the first test, and the
  consumer-down story if the effect matters to a patient or to money.
- Each service's own behaviour stays in its own tests (§3); the cross-service test proves only the seam:
  the event leaves, arrives, and is applied once.
- After a deploy, the same journey runs backend to backend against Dev (E2E2); this one runs on every PR.
