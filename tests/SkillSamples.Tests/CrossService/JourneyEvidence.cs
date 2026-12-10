using System.Globalization;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace SkillSamples.CrossService;

/// <summary>
/// Keeps what a journey sent and got back, one JSON line per call, so a red run can be read afterwards
/// without running it again. Secrets never reach the file: credential headers and the named JSON fields
/// are masked, and each body is cut at <see cref="MaxBody"/> characters. For test accounts and test data
/// only: a journey never runs against production.
/// </summary>
public sealed class JourneyEvidence(string file, TimeProvider time, IEnumerable<string>? maskedFields = null) : DelegatingHandler
{
    public const int MaxBody = 4096;
    public const string Masked = "***";

    private static readonly HashSet<string> SecretHeaders = new(StringComparer.OrdinalIgnoreCase)
    {
        "Authorization", "Proxy-Authorization", "Cookie", "Set-Cookie", "X-Api-Key",
    };

    private static readonly string[] DefaultFields = ["password", "token", "access_token", "refresh_token", "id_token", "secret", "apiKey"];

    // Calls in one journey can overlap (a poll beside a write): the lock keeps each line whole.
    private readonly SemaphoreSlim _write = new(1, 1);
    private readonly HashSet<string> _fields = new(maskedFields ?? DefaultFields, StringComparer.OrdinalIgnoreCase);

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
    {
        var started = time.GetTimestamp();
        var sentAt = time.GetUtcNow();
        string? requestBody = null;
        if (request.Content is not null)
        {
            // Buffered first, so the body read here is still there to send.
            await request.Content.LoadIntoBufferAsync(cancellationToken);
            requestBody = await request.Content.ReadAsStringAsync(cancellationToken);
        }

        var response = await base.SendAsync(request, cancellationToken);
        await response.Content.LoadIntoBufferAsync(cancellationToken);
        var responseBody = await response.Content.ReadAsStringAsync(cancellationToken);

        var line = new JsonObject
        {
            ["at"] = sentAt.UtcDateTime.ToString("yyyy-MM-ddTHH:mm:ss.fffZ", CultureInfo.InvariantCulture),
            ["method"] = request.Method.Method,
            // The host says which service answered (the file stays on the developer's machine); a collection
            // made from it names the service, never the host.
            ["host"] = request.RequestUri?.Host,
            ["url"] = request.RequestUri?.PathAndQuery,
            ["requestHeaders"] = Headers(request.Headers),
            ["requestBody"] = Body(requestBody),
            ["status"] = (int)response.StatusCode,
            ["responseHeaders"] = Headers(response.Headers),
            ["responseBody"] = Body(responseBody),
            ["ms"] = Math.Round(time.GetElapsedTime(started).TotalMilliseconds, 1),
        };

        await _write.WaitAsync(cancellationToken);
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(file))!);
            await File.AppendAllTextAsync(file, line.ToJsonString() + "\n", Encoding.UTF8, cancellationToken);
        }
        finally
        {
            _write.Release();
        }

        return response;
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            _write.Dispose();
        }

        base.Dispose(disposing);
    }

    private static JsonObject Headers(HttpHeaders headers)
    {
        var kept = new JsonObject();
        foreach (var (name, values) in headers)
        {
            kept[name] = SecretHeaders.Contains(name) ? Masked : string.Join(", ", values);
        }

        return kept;
    }

    private string? Body(string? text)
    {
        if (string.IsNullOrEmpty(text))
        {
            return null;
        }

        string masked;
        try
        {
            var node = JsonNode.Parse(text);
            MaskFields(node);
            masked = node?.ToJsonString() ?? text;
        }
        catch (JsonException)
        {
            // Not JSON (a problem page, plain text): kept as it came, still cut to size.
            masked = text;
        }

        return masked.Length <= MaxBody ? masked : string.Concat(masked.AsSpan(0, MaxBody), "…(cut)");
    }

    private void MaskFields(JsonNode? node)
    {
        switch (node)
        {
            case JsonObject obj:
                foreach (var name in obj.Select(p => p.Key).ToList())
                {
                    if (_fields.Contains(name))
                    {
                        obj[name] = Masked;
                    }
                    else
                    {
                        MaskFields(obj[name]);
                    }
                }

                break;
            case JsonArray array:
                foreach (var item in array)
                {
                    MaskFields(item);
                }

                break;
        }
    }

    /// <summary>The evidence file for a journey: under JOURNEY_EVIDENCE_DIR when set (CI uploads it), else TestResults/journeys.</summary>
    public static string FileFor(string journey) =>
        Path.Combine(Environment.GetEnvironmentVariable("JOURNEY_EVIDENCE_DIR") ?? Path.Combine("TestResults", "journeys"), journey + ".jsonl");
}
