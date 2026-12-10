using System.Net;
using System.Net.Http.Json;
using FluentAssertions;
using Microsoft.AspNetCore.Builder;
using Microsoft.Extensions.DependencyInjection;
using SkillSamples.Integration;
using SkillSamples.Kafka;
using SkillSamples.Production;
using Xunit;

namespace SkillSamples.CrossService;

/// <summary>
/// A journey against a deployed test environment: the two sample services listen on real ports, as they
/// would on Dev, and the journey reaches them only through the URLs, host list and account its
/// environment variables give, over named clients that keep the evidence. What it books it takes back.
/// </summary>
public sealed class DeployedJourneyTests(CrossServiceFixture databases) : IClassFixture<CrossServiceFixture>, IAsyncLifetime
{
    private static readonly TimeSpan Deadline = TimeSpan.FromSeconds(30);
    private static readonly Uri Listen = new("http://127.0.0.1:0");
    private readonly List<WebApplication> _apps = [];
    private readonly string _evidence = Path.Combine(Path.GetTempPath(), $"journeys-{Guid.NewGuid():N}");
    private readonly JourneyCleanup _cleanup = new();
    private Dictionary<string, string?> _shell = [];
    private ServiceProvider? _clients;

    public async Task InitializeAsync()
    {
        var topic = await CrossServiceFixture.NewTopicAsync();
        var visits = await StartAsync(VisitsService.Build(databases.VisitsDb, CrossServiceFixture.Kafka, topic, Listen));
        var refunds = await StartAsync(RefundsService.Build(databases.RefundsDb, new KafkaConsumerOptions
        {
            BootstrapServers = CrossServiceFixture.Kafka, GroupId = $"refunds-{Guid.NewGuid():N}", Topic = topic,
        }, consume: true, Listen));

        // What the laptop's shell would hold for Dev; a test account's token in JOURNEY_TOKEN_<ACCOUNT>.
        _shell = new Dictionary<string, string?>
        {
            ["JOURNEY_ENV"] = "test",
            ["JOURNEY_HOSTS"] = "127.0.0.1",
            ["JOURNEY_URL_VISITS"] = visits.Urls.Single(),
            ["JOURNEY_URL_REFUNDS"] = refunds.Urls.Single(),
        };
    }

    public async Task DisposeAsync()
    {
        // The cleanup runs here, not in an `await using` inside the test: a red journey keeps its own failure,
        // and anything left behind is reported beside it.
        try
        {
            await _cleanup.DisposeAsync();
        }
        finally
        {
            if (_clients is not null)
            {
                await _clients.DisposeAsync();
            }

            foreach (var app in _apps)
            {
                await app.StopAsync();
                await app.DisposeAsync();
            }

            if (Directory.Exists(_evidence))
            {
                Directory.Delete(_evidence, recursive: true);
            }
        }
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public async Task Story_AJourneyOnTheTestEnvironment_CancelsAVisit_AndReadsTheRefundFromTheOtherService()
    {
        // Given the visits and refunds services deployed to the test environment, and a patient's test account
        var http = Clients("cancel-visit-refund");
        var patient = new JourneyAccount("patient", TestAuthHandler.UserHeader, "7");

        // When the journey books a visit, through the visits service's own URL, and cancels it
        var visit = await BookAsync(http, patient, fee: 120.00m);
        (await SendAsync(http, "visits", patient, HttpMethod.Post, $"/visits/{visit.Id}/cancel")).StatusCode.Should().Be(HttpStatusCode.NoContent);

        // Then the refunds service, reached directly at its own URL, shows the refund within the deadline
        var refund = await PollRefundsAsync(http, patient, visit.Id);
        refund.Should().ContainSingle().Which.Amount.Should().Be(120.00m);

        // And the run's evidence holds each call to both services
        var lines = await File.ReadAllLinesAsync(Path.Combine(_evidence, "cancel-visit-refund.jsonl"));
        lines.Should().Contain(l => l.Contains($"/visits/{visit.Id}/cancel")).And.Contain(l => l.Contains($"/visits/{visit.Id}/refunds"));
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public async Task Story_AJourneyFailsRightAfterBooking_ItsVisitIsStillCancelledOnTheEnvironment()
    {
        // Given a journey that booked a visit on the shared environment
        var http = Clients("book-then-fail");
        var patient = new JourneyAccount("patient", TestAuthHandler.UserHeader, "7");
        var visit = await BookAsync(http, patient, fee: 45.00m);

        // When it goes red before it gets to cancel, and the run ends
        await _cleanup.DisposeAsync();

        // Then the visit it booked doesn't stay on Dev: it has been cancelled
        using var read = await SendAsync(http, "visits", patient, HttpMethod.Get, $"/visits/{visit.Id}");
        (await read.Content.ReadFromJsonAsync<VisitView>())!.Cancelled.Should().BeTrue();
    }

    private IHttpClientFactory Clients(string journey)
    {
        var target = JourneyTarget.FromEnvironment(name => _shell.GetValueOrDefault(name), "visits", "refunds");
        var services = new ServiceCollection();
        foreach (var service in new[] { "visits", "refunds" })
        {
            services.AddHttpClient(service, c =>
                {
                    c.BaseAddress = target.UrlOf(service);
                    c.Timeout = TimeSpan.FromSeconds(10);
                })
                .AddHttpMessageHandler(() => new JourneyEvidence(Path.Combine(_evidence, $"{journey}.jsonl"), TimeProvider.System));
        }

        _clients = services.BuildServiceProvider();
        return _clients.GetRequiredService<IHttpClientFactory>();
    }

    private async Task<VisitView> BookAsync(IHttpClientFactory http, JourneyAccount account, decimal fee)
    {
        using var response = await SendAsync(http, "visits", account, HttpMethod.Post, "/visits", new BookVisit(fee));
        response.StatusCode.Should().Be(HttpStatusCode.Created);
        var visit = (await response.Content.ReadFromJsonAsync<VisitView>())!;

        // Taken back at the end whatever happens; a visit the journey already cancelled answers 409, and that's done too.
        _cleanup.Add($"visit {visit.Id}", async ct =>
        {
            using var undo = await SendAsync(http, "visits", account, HttpMethod.Post, $"/visits/{visit.Id}/cancel", ct: ct);
            if (undo.StatusCode is not (HttpStatusCode.NoContent or HttpStatusCode.Conflict or HttpStatusCode.NotFound))
            {
                throw new HttpRequestException($"cancel answered {(int)undo.StatusCode}");
            }
        });
        return visit;
    }

    private async Task<List<RefundView>> PollRefundsAsync(IHttpClientFactory http, JourneyAccount account, int visitId)
    {
        var until = DateTimeOffset.UtcNow + Deadline;
        while (true)
        {
            using var response = await SendAsync(http, "refunds", account, HttpMethod.Get, $"/visits/{visitId}/refunds");
            var found = (await response.Content.ReadFromJsonAsync<List<RefundView>>())!;
            if (found.Count > 0 || DateTimeOffset.UtcNow > until)
            {
                return found;
            }

            await Task.Delay(200);
        }
    }

    private static async Task<HttpResponseMessage> SendAsync(
        IHttpClientFactory http, string service, JourneyAccount account, HttpMethod method, string path, object? body = null,
        CancellationToken ct = default)
    {
        using var request = new HttpRequestMessage(method, path) { Content = body is null ? null : JsonContent.Create(body) };
        account.SignIn(request);
        return await http.CreateClient(service).SendAsync(request, ct);
    }

    private async Task<WebApplication> StartAsync(WebApplication app)
    {
        await app.StartAsync();
        _apps.Add(app);
        return app;
    }
}
