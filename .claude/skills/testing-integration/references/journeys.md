# Journeys: named in one file, quarantined with a cause, kept as evidence

Read this when a story adds or changes a journey (`rules/testing.md`: a write through the API, read back
through the endpoint that shows it), when a journey goes red for a reason outside the change, or when a
red run has to be read the next morning. It holds for one service (§3) and across services
(`across-services.md`), in CI and on a shared test environment after a deploy.

## One file per service

`tests/journeys.txt` names each journey on one line: its name, its test, and what it writes and where the
result is read back. The read side is a `GET` on the endpoint that shows it, or `db: <why no endpoint
shows it>` (an audit row, a soft delete). `qa-engineer` adds the story's journey here when it writes the
test; review reads the file to see what the change proves end to end.

<!-- sample: tests/SkillSamples.Tests/CrossService/journeys.txt -->
```text
cancel-visit-refund | CrossServiceTests.Story_APatientCancelsAVisit_TheRefundsServiceShowsTheRefund | POST /visits/{id}/cancel (visits) -> GET /visits/{id}/refunds (refunds)
refund-after-consumer-outage | CrossServiceTests.Story_TheRefundsConsumerIsDownWhenAVisitIsCancelled_ItComesBack_AndRefundsOnce | POST /visits/{id}/cancel (visits), refunds consumer down then up -> GET /visits/{id}/refunds (refunds)
deployed-cancel-visit-refund | DeployedJourneyTests.Story_AJourneyOnTheTestEnvironment_CancelsAVisit_AndReadsTheRefundFromTheOtherService | POST /visits/{id}/cancel (visits) -> GET /visits/{id}/refunds (refunds)
```

`journeys.py check` (this skill's `scripts/`) fails when a line is malformed, a name or test is listed
twice, a test was renamed or removed, a result is read back through a write, or a quarantine has run out.
Run it in CI beside the tests:

```bash
python .claude/skills/testing-integration/scripts/journeys.py check --file tests/journeys.txt --tests tests
```

## A flaky journey is quarantined, not skipped

A journey that fails and passes on the same code, for a reason outside the change (a topic still
rebalancing, a shared environment's data), is quarantined on its own line, never deleted, `[Skip]`ped or
retried until green:

```text
cancel-visit-refund | ... | ...  # quarantined: consumer joins before the topic exists, #412, since 2026-12-05
```

It names the cause it suspects, the issue and the day. While quarantined it leaves the gate and still runs,
in a step of its own that doesn't fail the build, so the team sees whether it is still flaky:

```bash
gate=$(python .claude/skills/testing-integration/scripts/journeys.py filter)
held=$(python .claude/skills/testing-integration/scripts/journeys.py filter --quarantined)
dotnet test ${gate:+--filter "$gate"}                                 # the gate
[ -z "$held" ] || dotnet test --filter "$held" || echo "quarantined journeys still red"   # never fails the build
```

A quarantine ends: after 14 days (`--max-days`) `check` fails until the cause is fixed or the journey is
taken out with the reviewer's agreement. A plain test that flakes goes in `.claude/flaky-tests.txt` with
its cause instead (`/known-failures`); a journey has this file, so the two don't overlap.

## Each run keeps its evidence

A journey's calls are kept as it runs, one JSON line per call (time, method, URL, headers, bodies, status,
milliseconds), so a red run is read afterwards instead of run again. Credential headers and secret JSON
fields are masked before anything is written, and each body is cut at 4 KB. The handler sits on the
journey's client: `HttpClient` over the test server's handler in-process, or `AddHttpMessageHandler` on the
named client when the journey calls a deployed test environment. Never against production, and with test
accounts only: the file holds what the API answered.

<!-- sample: tests/SkillSamples.Tests/CrossService/JourneyEvidence.cs -->
```csharp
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
```

CI keeps the folder (`JOURNEY_EVIDENCE_DIR`) as the run's artifact whether the run passed or failed. The
cross-service sample's two journeys write theirs, and `JourneyEvidenceTests` holds the handler to its word:
a 500 at night shows the call and its answer and no token, secret fields are masked at any depth, a large
body is cut, overlapping calls each keep a whole line, and on a slim image the time is UTC and the numbers
invariant.

## On a deployed test environment

After a deploy, the same journeys run against the environment itself: the services' own URLs, not a
gateway in front of them, so a write in one service is read back through the other service's API on that
environment. A few per service: its health, a read, and a write that takes itself back. Test accounts
only, never production, and one person running a service's journeys at a time on a shared environment.

Where a journey may go comes from the shell, never from the repo, and is refused before the first call
when anything is missing, a host isn't on the list, or a name or host says production (a broad host
pattern or yesterday's shell can both point there by mistake):

```bash
export JOURNEY_ENV=dev JOURNEY_HOSTS='*.dev.example.test'
export JOURNEY_URL_VISITS=https://visits.dev.example.test JOURNEY_URL_REFUNDS=https://refunds.dev.example.test
export JOURNEY_TOKEN_PATIENT=...   # the test account's token, from wherever the team keeps it; never committed
# or, for a service that leaves the token to its gateway and takes the caller from a header:
# export JOURNEY_CALLER_PATIENT='X-Caller-Id: <the test account's id>'
# several headers, joined by ';': 'X-Caller-Id: <id>; X-Caller-Birth-Date: <date>'
dotnet test --filter "Journey=Deployed"
```

Each line of evidence names the host that answered, so `api-collections` can turn a journey's evidence into a
collection the team imports, with the service named and never the host.

A service takes the four files into its own test project (`JourneyTarget`, `JourneyAccount`,
`JourneyCleanup`, `JourneyEvidence`, from `tests/SkillSamples.Tests/CrossService/`) and names its deployed
journeys in the same `tests/journeys.txt`. They carry `[Trait("Journey", "Deployed")]`, so its pipeline's own run leaves them
out (`--filter "Journey!=Deployed"`): they need the environment, and run from a machine that reaches it.

<!-- sample: tests/SkillSamples.Tests/CrossService/JourneyTarget.cs -->
```csharp
public sealed class JourneyTarget
{
    private static readonly HashSet<string> ProductionWords = new(StringComparer.OrdinalIgnoreCase) { "prod", "production", "prd", "live" };
    private static readonly char[] WordBreaks = ['.', '-', '_', ' '];

    private readonly Dictionary<string, Uri> _urls;

    private JourneyTarget(string environment, Dictionary<string, Uri> urls)
    {
        Environment = environment;
        _urls = urls;
    }

    public string Environment { get; }

    public static JourneyTarget FromEnvironment(Func<string, string?> read, params string[] services)
    {
        var environment = read("JOURNEY_ENV")?.Trim();
        if (string.IsNullOrWhiteSpace(environment))
        {
            throw new InvalidOperationException("JOURNEY_ENV is not set: name the test environment (dev, qa) the journey runs on.");
        }

        if (NamesProduction(environment))
        {
            throw new InvalidOperationException($"JOURNEY_ENV '{environment}' names production: journeys run on a test environment only.");
        }

        var hosts = (read("JOURNEY_HOSTS") ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        if (hosts.Length == 0)
        {
            throw new InvalidOperationException("JOURNEY_HOSTS is not set: list the hosts this environment's services answer on.");
        }

        var urls = new Dictionary<string, Uri>(StringComparer.OrdinalIgnoreCase);
        foreach (var service in services)
        {
            var variable = "JOURNEY_URL_" + service.ToUpperInvariant().Replace('-', '_');
            if (!Uri.TryCreate(read(variable), UriKind.Absolute, out var url) || url.Scheme is not ("http" or "https"))
            {
                throw new InvalidOperationException($"{variable} is not an http or https URL: set it to the {service} service's address on {environment}.");
            }

            // A host on the list can still be production by mistake (a broad pattern, yesterday's shell).
            if (NamesProduction(url.Host))
            {
                throw new InvalidOperationException($"{service}: {url.Host} names production: journeys run on a test environment only.");
            }

            if (!hosts.Any(allowed => Allows(allowed, url.Host)))
            {
                throw new InvalidOperationException($"{service}: {url.Host} is not in JOURNEY_HOSTS ({string.Join(", ", hosts)}).");
            }

            urls[service] = url;
        }

        return new JourneyTarget(environment, urls);
    }

    public Uri UrlOf(string service) => _urls.TryGetValue(service, out var url)
        ? url
        : throw new InvalidOperationException($"{service} wasn't read for this journey: name it in FromEnvironment.");

    private static bool NamesProduction(string name) =>
        name.Split(WordBreaks, StringSplitOptions.RemoveEmptyEntries).Any(ProductionWords.Contains);

    private static bool Allows(string allowed, string host) => allowed.StartsWith("*.", StringComparison.Ordinal)
        ? host.EndsWith(allowed[1..], StringComparison.OrdinalIgnoreCase)
        : string.Equals(allowed, host, StringComparison.OrdinalIgnoreCase);
}
```

Each service gets a named client with a timeout and the evidence handler (`AddHttpMessageHandler`), and
signs in as a `JourneyAccount`: `JOURNEY_TOKEN_<ACCOUNT>` as a bearer token, or `JOURNEY_CALLER_<ACCOUNT>`
(`Header-Name: value`, several joined by `;`) where a gateway checks the token and passes the caller on in a header, so the
service, called directly, reads that header instead. Neither is ever printed. What the
journey writes it registers to take back as soon as it is written, and the test class takes it all back in
its `DisposeAsync`, newest first, even when the journey went red; whatever couldn't be taken back is named
in the run's failure, so nobody finds it on Dev next week. Taking back counts "already gone" as done:

<!-- sample: tests/SkillSamples.Tests/CrossService/JourneyCleanup.cs -->
```csharp
public sealed class JourneyCleanup(TimeSpan? perUndo = null) : IAsyncDisposable
{
    private readonly TimeSpan _limit = perUndo ?? TimeSpan.FromSeconds(30);
    private readonly Stack<(string What, Func<CancellationToken, Task> Undo)> _undos = new();
    private bool _disposed;

    public void Add(string what, Func<CancellationToken, Task> undo)
    {
        ObjectDisposedException.ThrowIf(_disposed, this);
        _undos.Push((what, undo));
    }

    public async ValueTask DisposeAsync()
    {
        if (_disposed)
        {
            return;
        }

        _disposed = true;
        var left = new List<string>();
        while (_undos.TryPop(out var step))
        {
            using var limit = new CancellationTokenSource(_limit);
            try
            {
                await step.Undo(limit.Token);
            }
            catch (OperationCanceledException) when (limit.IsCancellationRequested)
            {
                left.Add($"{step.What}: no answer within {_limit.TotalSeconds.ToString("0.#", CultureInfo.InvariantCulture)} s");
            }
            catch (Exception problem)
            {
                left.Add($"{step.What}: {problem.Message}");
            }
        }

        if (left.Count > 0)
        {
            throw new InvalidOperationException("Left on the environment, take it back by hand: " + string.Join("; ", left));
        }
    }
}
```

`DeployedJourneyTests` runs the two sample services on real ports, the way a deployed environment has
them, and holds this to its word: the journey reaches each service only through its own URL and reads the
refund back from the other service; a journey that goes red right after booking still leaves the visit
cancelled; a shell pointed at a production host refuses before any call; and on a slim image the guard
decides the same. A deployed journey's evidence holds what that environment answered, so it is kept only
for test data.

## Browser journeys

Playwright only for a web screen the team owns (a portal, a dashboard) when the story changes that screen;
never for the mobile app, whose journeys are its API calls. The same file, quarantine and evidence apply.
