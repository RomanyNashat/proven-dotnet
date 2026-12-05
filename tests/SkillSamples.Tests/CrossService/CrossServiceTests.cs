using System.Net;
using System.Net.Http.Json;
using System.Text.RegularExpressions;
using Confluent.Kafka;
using Confluent.Kafka.Admin;
using FluentAssertions;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.TestHost;
using Microsoft.EntityFrameworkCore;
using Npgsql;
using SkillSamples.Integration;
using SkillSamples.Kafka;
using SkillSamples.Production;
using Xunit;

namespace SkillSamples.CrossService;

/// <summary>
/// Two services, each with its own database, joined only by a Kafka topic: real PostgreSQL and Kafka, both
/// services hosted in-process. A journey writes through one service's API and reads the effect back
/// through the other's, polling to a deadline: no sleeps, no peeking into the other service's tables.
/// </summary>
public sealed class CrossServiceFixture : IAsyncLifetime
{
    private static readonly string Server =
        Environment.GetEnvironmentVariable("PG_URL") ?? "Host=localhost;Username=postgres;Password=postgres;Database=postgres";

    public static string Kafka { get; } = Environment.GetEnvironmentVariable("KAFKA_BOOTSTRAP") ?? "localhost:9092";

    public string VisitsDb { get; } = Named($"visits_{Guid.NewGuid():N}");
    public string RefundsDb { get; } = Named($"refunds_{Guid.NewGuid():N}");

    public async Task InitializeAsync()
    {
        await CreateAsync(VisitsDb, o => new VisitsDb(new DbContextOptionsBuilder<VisitsDb>().UseNpgsql(o).Options));
        await CreateAsync(RefundsDb, o => new RefundsDb(new DbContextOptionsBuilder<RefundsDb>().UseNpgsql(o).Options));
    }

    public Task DisposeAsync() => Task.CompletedTask;

    /// <summary>A topic of its own with one partition, so the messages the tests send arrive in order.</summary>
    public static async Task<string> NewTopicAsync()
    {
        var topic = $"samples.visits.cancelled.{Guid.NewGuid():N}";
        using var admin = new AdminClientBuilder(new AdminClientConfig { BootstrapServers = Kafka }).Build();
        await admin.CreateTopicsAsync([new TopicSpecification { Name = topic, NumPartitions = 1, ReplicationFactor = 1 }]);
        return topic;
    }

    private static string Named(string database) => new NpgsqlConnectionStringBuilder(Server) { Database = database }.ConnectionString;

    // The schema from a script generated from the model, the path a reviewed migration script takes; nothing
    // here calls EnsureCreated or Migrate.
    private static async Task CreateAsync(string connectionString, Func<string, DbContext> context)
    {
        var name = new NpgsqlConnectionStringBuilder(connectionString).Database!;
        await using (var admin = new NpgsqlConnection(Server))
        {
            await admin.OpenAsync();
#pragma warning disable CA2100 // DDL takes no parameters; the name is a prefix and a generated GUID, never input
            await using var create = new NpgsqlCommand($"CREATE DATABASE {name}", admin);
#pragma warning restore CA2100
            await create.ExecuteNonQueryAsync();
        }

        await using var db = context(connectionString);
        foreach (var batch in Regex.Split(db.Database.GenerateCreateScript(), @"^\s*GO\s*$", RegexOptions.Multiline))
        {
            if (!string.IsNullOrWhiteSpace(batch))
            {
                await db.Database.ExecuteSqlRawAsync(batch);
            }
        }
    }
}

public sealed class CrossServiceTests(CrossServiceFixture databases) : IClassFixture<CrossServiceFixture>, IAsyncLifetime
{
    private const int Patient = 7;
    private static readonly TimeSpan Deadline = TimeSpan.FromSeconds(30);
    private readonly List<WebApplication> _apps = [];
    private string _topic = "";
    private string _group = "";
    private string? _journey;

    public async Task InitializeAsync()
    {
        _topic = await CrossServiceFixture.NewTopicAsync();
        _group = $"refunds-{Guid.NewGuid():N}";
    }

    public async Task DisposeAsync()
    {
        foreach (var app in _apps)
        {
            await app.StopAsync();
            await app.DisposeAsync();
        }
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public async Task Story_APatientCancelsAVisit_TheRefundsServiceShowsTheRefund()
    {
        _journey = "cancel-visit-refund";
        // Given the visits service and the refunds service, each with its own database
        var visits = await StartAsync(VisitsService.Build(databases.VisitsDb, CrossServiceFixture.Kafka, _topic));
        var refunds = await StartAsync(Refunds(consume: true));
        var visit = await BookAsync(visits, fee: 150.00m);

        // When the patient cancels it through the visits service
        (await Call(visits, HttpMethod.Post, $"/visits/{visit.Id}/cancel")).StatusCode.Should().Be(HttpStatusCode.NoContent);

        // Then the refunds service's own API shows one refund of the fee
        var found = await PollAsync(refunds, visit.Id, count: 1);
        found.Should().ContainSingle().Which.Amount.Should().Be(150.00m);
    }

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

    [Fact]
    public async Task AMessagePublishedTwice_IsRefundedOnce()
    {
        var visits = await StartAsync(VisitsService.Build(databases.VisitsDb, CrossServiceFixture.Kafka, _topic));
        var refunds = await StartAsync(Refunds(consume: true));
        var first = await BookAsync(visits, fee: 60.00m);
        (await Call(visits, HttpMethod.Post, $"/visits/{first.Id}/cancel")).EnsureSuccessStatusCode();
        await PollAsync(refunds, first.Id, count: 1);

        // A relay that died between publishing and saving publishes the same row again, same message id.
        await RepublishLastAsync();
        // Then a second visit's cancellation, behind it on the one partition: once its refund shows, the
        // repeat was handled.
        var second = await BookAsync(visits, fee: 70.00m);
        (await Call(visits, HttpMethod.Post, $"/visits/{second.Id}/cancel")).EnsureSuccessStatusCode();
        await PollAsync(refunds, second.Id, count: 1);

        (await RefundsOf(refunds, first.Id)).Should().ContainSingle();
    }

    [Fact]
    public async Task AnotherPatient_SeesNoRefundForAVisitThatIsntTheirs()
    {
        var visits = await StartAsync(VisitsService.Build(databases.VisitsDb, CrossServiceFixture.Kafka, _topic));
        var refunds = await StartAsync(Refunds(consume: true));
        var visit = await BookAsync(visits, fee: 50.00m);
        (await Call(visits, HttpMethod.Post, $"/visits/{visit.Id}/cancel")).EnsureSuccessStatusCode();
        await PollAsync(refunds, visit.Id, count: 1);

        (await RefundsOf(refunds, visit.Id, patient: 8)).Should().BeEmpty();
        (await Call(visits, HttpMethod.Get, $"/visits/{visit.Id}", patient: 8)).StatusCode.Should().Be(HttpStatusCode.NotFound);
    }

    private WebApplication Refunds(bool consume) => RefundsService.Build(databases.RefundsDb, new KafkaConsumerOptions
    {
        BootstrapServers = CrossServiceFixture.Kafka, GroupId = _group, Topic = _topic, MaxAttempts = 3,
        RetryDelay = TimeSpan.FromMilliseconds(50),
    }, consume);

    private async Task<WebApplication> StartAsync(WebApplication app)
    {
        await app.StartAsync();
        _apps.Add(app);
        return app;
    }

    private async Task<VisitView> BookAsync(WebApplication visits, decimal fee)
    {
        using var response = await Call(visits, HttpMethod.Post, "/visits", new BookVisit(fee));
        response.StatusCode.Should().Be(HttpStatusCode.Created);
        return (await response.Content.ReadFromJsonAsync<VisitView>())!;
    }

    private async Task<HttpResponseMessage> Call(WebApplication app, HttpMethod method, string path, object? body = null, int patient = Patient)
    {
        using var request = new HttpRequestMessage(method, path) { Content = body is null ? null : JsonContent.Create(body) };
        request.Headers.Add(TestAuthHandler.UserHeader, patient.ToString(System.Globalization.CultureInfo.InvariantCulture));
        if (_journey is null)
        {
            return await app.GetTestClient().SendAsync(request);
        }

        // A named journey keeps its calls as evidence (journeys.txt names it). The client wraps the test
        // server's handler, as WebApplicationFactory.CreateDefaultClient does.
        using var client = new HttpClient(new JourneyEvidence(JourneyEvidence.FileFor(_journey), TimeProvider.System)
        {
            InnerHandler = app.GetTestServer().CreateHandler(),
        }) { BaseAddress = new Uri("http://localhost") };
        return await client.SendAsync(request);
    }

    private async Task<List<RefundView>> RefundsOf(WebApplication refunds, int visitId, int patient = Patient)
    {
        using var response = await Call(refunds, HttpMethod.Get, $"/visits/{visitId}/refunds", patient: patient);
        response.EnsureSuccessStatusCode();
        return (await response.Content.ReadFromJsonAsync<List<RefundView>>())!;
    }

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

    private async Task RepublishLastAsync()
    {
        using var consumer = new ConsumerBuilder<string, string>(new ConsumerConfig
        {
            BootstrapServers = CrossServiceFixture.Kafka, GroupId = $"peek-{Guid.NewGuid():N}", AutoOffsetReset = AutoOffsetReset.Earliest,
        }).Build();
        consumer.Assign(new TopicPartitionOffset(_topic, 0, Offset.Beginning));
        var last = consumer.Consume(Deadline);
        using var producer = new ProducerBuilder<string, string>(KafkaPublisher.Config(CrossServiceFixture.Kafka)).Build();
        await producer.ProduceAsync(_topic, new Message<string, string> { Key = last.Message.Key, Value = last.Message.Value, Headers = last.Message.Headers });
    }
}

public sealed class CrossServiceProductionTests(CrossServiceFixture databases) : IClassFixture<CrossServiceFixture>
{
    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Production)]
    public async Task Production_NoIcuNoTzdata_ACancellationReachesTheOtherServicesApi()
    {
        ProductionConditions.Require();
        var topic = await CrossServiceFixture.NewTopicAsync();
        var visits = VisitsService.Build(databases.VisitsDb, CrossServiceFixture.Kafka, topic);
        var refunds = RefundsService.Build(databases.RefundsDb, new KafkaConsumerOptions
        {
            BootstrapServers = CrossServiceFixture.Kafka, GroupId = $"refunds-{Guid.NewGuid():N}", Topic = topic,
        }, consume: true);
        await visits.StartAsync();
        await refunds.StartAsync();
        try
        {
            using var booked = await Send(visits, HttpMethod.Post, "/visits", new BookVisit(99.50m));
            var visit = (await booked.Content.ReadFromJsonAsync<VisitView>())!;
            (await Send(visits, HttpMethod.Post, $"/visits/{visit.Id}/cancel")).StatusCode.Should().Be(HttpStatusCode.NoContent);

            var until = DateTimeOffset.UtcNow.AddSeconds(30);
            List<RefundView> found;
            do
            {
                using var response = await Send(refunds, HttpMethod.Get, $"/visits/{visit.Id}/refunds");
                found = (await response.Content.ReadFromJsonAsync<List<RefundView>>())!;
                if (found.Count == 0)
                {
                    await Task.Delay(100);
                }
            }
            while (found.Count == 0 && DateTimeOffset.UtcNow < until);

            found.Should().ContainSingle().Which.Amount.Should().Be(99.50m);
        }
        finally
        {
            await refunds.StopAsync();
            await visits.StopAsync();
        }
    }

    private static Task<HttpResponseMessage> Send(WebApplication app, HttpMethod method, string path, object? body = null)
    {
        var request = new HttpRequestMessage(method, path) { Content = body is null ? null : JsonContent.Create(body) };
        request.Headers.Add(TestAuthHandler.UserHeader, "7");
        return app.GetTestClient().SendAsync(request);
    }
}
