using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json.Nodes;
using FluentAssertions;
using Microsoft.Extensions.Time.Testing;
using SkillSamples.Production;
using Xunit;

namespace SkillSamples.CrossService;

/// <summary>What a journey keeps as evidence: whole lines, nothing secret, nothing unbounded.</summary>
public sealed class JourneyEvidenceTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), $"journeys-{Guid.NewGuid():N}");
    private readonly FakeTimeProvider _time = new(new DateTimeOffset(2026, 12, 5, 3, 0, 0, TimeSpan.Zero));

    public void Dispose()
    {
        if (Directory.Exists(_dir))
        {
            Directory.Delete(_dir, recursive: true);
        }
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public async Task Story_AJourneyFailsInTheNight_TheEvidenceShowsTheFailedCall_WithoutTheToken()
    {
        // Given a journey whose refund endpoint answers 500 at three in the morning
        using var client = Client("night-refund", _ => Reply(HttpStatusCode.InternalServerError,
            """{"title":"An error occurred","status":500,"traceId":"00-abc"}"""));

        // When it books with a bearer token and the call fails
        using var request = new HttpRequestMessage(HttpMethod.Post, "/visits/41/cancel") { Content = JsonContent.Create(new { reason = "ill" }) };
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", "eyJ.secret.part");
        using var response = await client.SendAsync(request);

        // Then the morning's reader finds the call, its body and the answer, and no token
        var text = await File.ReadAllTextAsync(Path.Combine(_dir, "night-refund.jsonl"));
        var line = JsonNode.Parse(text.Trim())!;
        line["method"]!.GetValue<string>().Should().Be("POST");
        line["url"]!.GetValue<string>().Should().Be("/visits/41/cancel");
        line["host"]!.GetValue<string>().Should().Be("refunds.test", "a collection made from the file says which service answered");
        line["status"]!.GetValue<int>().Should().Be(500);
        line["requestBody"]!.GetValue<string>().Should().Contain("ill");
        line["responseBody"]!.GetValue<string>().Should().Contain("00-abc");
        line["requestHeaders"]!["Authorization"]!.GetValue<string>().Should().Be(JourneyEvidence.Masked);
        text.Should().NotContain("eyJ.secret.part");
    }

    [Fact]
    public async Task SendAsync_SecretFieldsAtAnyDepth_AreMasked()
    {
        using var client = Client("login", _ => Reply(HttpStatusCode.OK,
            """{"access_token":"tok-1","user":{"name":"test","password":"p@ss"},"keys":[{"apiKey":"k-1"}]}"""));

        using var response = await client.GetAsync("/session");

        var text = await File.ReadAllTextAsync(Path.Combine(_dir, "login.jsonl"));
        text.Should().NotContain("tok-1").And.NotContain("p@ss").And.NotContain("k-1");
        text.Should().Contain("test", "a field that isn't secret is kept");
    }

    [Fact]
    public async Task SendAsync_ABodyOverTheLimit_IsCut()
    {
        using var client = Client("big", _ => Reply(HttpStatusCode.OK, new string('x', JourneyEvidence.MaxBody * 3)));

        using var response = await client.GetAsync("/report");

        var line = JsonNode.Parse(File.ReadAllText(Path.Combine(_dir, "big.jsonl")).Trim())!;
        line["responseBody"]!.GetValue<string>().Length.Should().BeLessThan(JourneyEvidence.MaxBody + 16);
        (await response.Content.ReadAsStringAsync()).Length.Should().Be(JourneyEvidence.MaxBody * 3, "the caller still gets the whole body");
    }

    [Fact]
    public async Task SendAsync_OverlappingCalls_EachLineIsWhole()
    {
        using var client = Client("poll", _ => Reply(HttpStatusCode.OK, """{"count":0}"""));

        await Task.WhenAll(Enumerable.Range(0, 40).Select(async i =>
        {
            using var response = await client.GetAsync($"/refunds?try={i}");
        }));

        var lines = File.ReadAllLines(Path.Combine(_dir, "poll.jsonl"));
        lines.Should().HaveCount(40);
        lines.Select(l => JsonNode.Parse(l)!["url"]!.GetValue<string>()).Should().OnlyHaveUniqueItems();
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Production)]
    public async Task Production_NoIcuNoTzdata_TheTimeIsUtcAndTheNumbersInvariant()
    {
        ProductionConditions.Require();
        using var client = Client("slim", _ =>
        {
            _time.Advance(TimeSpan.FromMilliseconds(12.5));
            return Reply(HttpStatusCode.OK, "{}");
        });

        using var response = await client.GetAsync("/health");

        var raw = File.ReadAllText(Path.Combine(_dir, "slim.jsonl"));
        JsonNode.Parse(raw.Trim())!["at"]!.GetValue<string>().Should().Be("2026-12-05T03:00:00.000Z");
        raw.Should().Contain("\"ms\":12.5", "a decimal point, whatever the culture");
    }

    private HttpClient Client(string journey, Func<HttpRequestMessage, HttpResponseMessage> answer) =>
        new(new JourneyEvidence(Path.Combine(_dir, journey + ".jsonl"), _time) { InnerHandler = new Stub(answer) })
        {
            BaseAddress = new Uri("http://refunds.test"),
        };

    private static HttpResponseMessage Reply(HttpStatusCode status, string json) =>
        new(status) { Content = new StringContent(json, System.Text.Encoding.UTF8, "application/json") };

    private sealed class Stub(Func<HttpRequestMessage, HttpResponseMessage> answer) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            Task.FromResult(answer(request));
    }
}
