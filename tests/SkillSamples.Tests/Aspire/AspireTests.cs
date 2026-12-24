using System.Collections.Concurrent;
using System.Diagnostics;
using System.Net;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using OpenTelemetry;
using OpenTelemetry.Trace;
using SkillSamples.Production;
using Xunit;

namespace SkillSamples.Aspire;

public sealed class AspireTests
{
    private sealed class Recorder : DelegatingHandler
    {
        public List<Uri> Requests { get; } = [];

        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
        {
            Requests.Add(request.RequestUri!);
            return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK));
        }
    }

    // Activity sources belong to the process, so this also records the spans of tests running beside this one,
    // from their threads: the list is concurrent, and a test reads only its own trace.
    private sealed class SpanRecorder : BaseProcessor<Activity>
    {
        public ConcurrentQueue<Activity> Ended { get; } = [];

        public override void OnEnd(Activity data) => Ended.Enqueue(data);
    }

    private static async Task<WebApplication> StartServiceAsync(SpanRecorder? spans = null, Action<WebApplication>? map = null)
    {
        var builder = WebApplication.CreateBuilder(new WebApplicationOptions { EnvironmentName = Environments.Production });
        builder.WebHost.UseTestServer();
        builder.Logging.ClearProviders();
        builder.AddServiceDefaults();
        if (spans is not null)
        {
            builder.Services.AddOpenTelemetry().WithTracing(t => t.AddProcessor(spans));
        }

        var app = builder.Build();
        app.MapDefaultEndpoints();
        app.MapGet("/api/ping", () => "pong");
        map?.Invoke(app);
        await app.StartAsync();
        return app;
    }

    private static HttpClient ClientInTrace(WebApplication app, ActivityTraceId trace)
    {
        var client = app.GetTestClient();
        client.DefaultRequestHeaders.Add("traceparent", $"00-{trace}-{ActivitySpanId.CreateRandom()}-01");
        return client;
    }

    private static async Task<List<string?>> RecordedPathsAsync(SpanRecorder spans, ActivityTraceId trace)
    {
        for (var i = 0; i < 20 && spans.Ended.All(s => s.TraceId != trace); i++)
        {
            await Task.Delay(100);   // the server span ends just after the response
        }

        return spans.Ended.Where(s => s.TraceId == trace).Select(s => s.GetTagItem("url.path") as string).ToList();
    }

    // A downstream payments API that is having a bad minute: every POST gets a 503.
    private static async Task<(WebApplication App, Func<int> Posts)> StartFailingPaymentsAsync()
    {
        var posts = 0;
        var builder = WebApplication.CreateBuilder();
        builder.WebHost.UseTestServer();
        builder.Logging.ClearProviders();
        var app = builder.Build();
        app.MapPost("/payments", () =>
        {
            Interlocked.Increment(ref posts);
            return Results.StatusCode(StatusCodes.Status503ServiceUnavailable);
        });
        await app.StartAsync();
        return (app, () => Volatile.Read(ref posts));
    }

    private static async Task PostOnceAsync(Action<HostApplicationBuilder> defaults, WebApplication payments)
    {
        var builder = Host.CreateApplicationBuilder();
        builder.Logging.ClearProviders();
        defaults(builder);
        builder.Services.AddHttpClient("payments", c => c.BaseAddress = new Uri("http://payments"))
            .ConfigurePrimaryHttpMessageHandler(() => payments.GetTestServer().CreateHandler());
        using var host = builder.Build();
        using var response = await host.Services.GetRequiredService<IHttpClientFactory>().CreateClient("payments")
            .PostAsync("/payments", new StringContent("{\"amount\":100}"));
        Assert.Equal(HttpStatusCode.ServiceUnavailable, response.StatusCode);
    }

    [Fact]
    public async Task HealthEndpoints_AreMappedInProduction()
    {
        await using var app = await StartServiceAsync();

        Assert.Equal(HttpStatusCode.OK, (await app.GetTestClient().GetAsync("/health/live")).StatusCode);
        Assert.Equal(HttpStatusCode.OK, (await app.GetTestClient().GetAsync("/health/ready")).StatusCode);
    }

    [Fact]
    public async Task Tracing_RecordsRequests_ButNotTheProbes()
    {
        var spans = new SpanRecorder();
        var trace = ActivityTraceId.CreateRandom();
        await using var app = await StartServiceAsync(spans);

        using var client = ClientInTrace(app, trace);
        await client.GetAsync("/health/live");
        await client.GetAsync("/api/ping");

        Assert.Equal(["/api/ping"], await RecordedPathsAsync(spans, trace));
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public async Task Story_AnotherServiceInTheProcessAnswersFirst_OurRequestIsStillFoundInTheTraces()
    {
        // Given a service whose response is out while its request, and so its span, is still open
        var spans = new SpanRecorder();
        var trace = ActivityTraceId.CreateRandom();
        var close = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        await using var app = await StartServiceAsync(spans, a => a.MapGet("/api/slow", async (HttpContext http) =>
        {
            await http.Response.Body.FlushAsync();   // the headers go out; the request stays open
            await close.Task;
        }));

        // And another service in the same process (a test running beside this one) whose span is already recorded
        var (payments, _) = await StartFailingPaymentsAsync();
        await using var __ = payments;
        await payments.GetTestClient().PostAsync("/payments", content: null);
        for (var i = 0; i < 20 && spans.Ended.IsEmpty; i++)
        {
            await Task.Delay(100);
        }

        Assert.NotEmpty(spans.Ended);

        // When our request is answered, and its span ends a moment after we start looking
        using var client = ClientInTrace(app, trace);
        using var answer = await client.GetAsync("/api/slow", HttpCompletionOption.ResponseHeadersRead);
        var looking = RecordedPathsAsync(spans, trace);
        close.SetResult();

        // Then the other service's span doesn't end the search: ours is found
        Assert.Equal(["/api/slow"], await looking);
    }

    [Theory]
    [InlineData(false, "http://localhost:5080/orders/7")]
    [InlineData(true, "https://localhost:5443/orders/7")]
    public async Task ServiceDiscovery_HttpsPlusHttp_PrefersHttps_FallsBackToHttp(bool httpsEndpoint, string expected)
    {
        var config = new Dictionary<string, string?> { ["services:orders:http:0"] = "http://localhost:5080" };
        if (httpsEndpoint)
        {
            config["services:orders:https:0"] = "https://localhost:5443";
        }

        var builder = Host.CreateApplicationBuilder();
        builder.Configuration.AddInMemoryCollection(config);
        builder.AddServiceDefaults();
        var recorder = new Recorder();
        builder.Services.AddHttpClient("orders", c => c.BaseAddress = new Uri("https+http://orders"))
            .ConfigurePrimaryHttpMessageHandler(() => recorder);
        using var host = builder.Build();

        await host.Services.GetRequiredService<IHttpClientFactory>().CreateClient("orders").GetAsync("/orders/7");

        Assert.Equal(new Uri(expected), Assert.Single(recorder.Requests));
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public async Task Story_PaymentsApiReturns503_TheTemplateSendsThePaymentFourTimes_TheseDefaultsOnce()
    {
        // Given a payments API that answers 503 for a minute (it may still have taken the money)
        var (payments, posts) = await StartFailingPaymentsAsync();
        await using var _ = payments;

        // When a service built on the template's defaults posts one payment
        await PostOnceAsync(b => b.Services.ConfigureHttpClientDefaults(http => http.AddStandardResilienceHandler()), payments);
        var template = posts();

        // And one built on these defaults posts one payment
        await PostOnceAsync(b => b.AddServiceDefaults(), payments);

        // Then the template sent it four times (one try, three retries); these defaults sent it once
        Assert.Equal(4, template);
        Assert.Equal(1, posts() - template);
    }

    [Fact]
    public void ZeroRetries_IsRejected_SoATestCantTurnRetriesOffThatWay()
    {
        var services = new ServiceCollection();
        services.AddHttpClient("orders").AddStandardResilienceHandler(o => o.Retry.MaxRetryAttempts = 0);
        using var provider = services.BuildServiceProvider();

        Assert.Throws<OptionsValidationException>(() => provider.GetRequiredService<IHttpClientFactory>().CreateClient("orders"));
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Production)]
    public async Task Production_NoIcuNoTzdata_TheDefaultsStartAndAnswer()
    {
        ProductionConditions.Require();
        await using var app = await StartServiceAsync();

        Assert.Equal(HttpStatusCode.OK, (await app.GetTestClient().GetAsync("/health/ready")).StatusCode);
    }
}
