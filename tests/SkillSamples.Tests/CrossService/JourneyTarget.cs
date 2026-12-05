namespace SkillSamples.CrossService;

/// <summary>
/// Where a deployed journey may go, read from the environment: a named test environment, a list of hosts it
/// may call, and one URL per service. Anything missing, any host off the list, and anything that names
/// production is refused before the first call.
/// </summary>
/// <remarks>
/// JOURNEY_ENV=dev, JOURNEY_HOSTS=*.dev.example.test (a list; "*." covers subdomains only),
/// JOURNEY_URL_VISITS=https://visits.dev.example.test (one per service, "-" read as "_").
/// </remarks>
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
