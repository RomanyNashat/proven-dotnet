namespace SkillSamples.CrossService;

/// <summary>
/// A test account a journey signs in as: the headers it sends. JOURNEY_TOKEN_&lt;ACCOUNT&gt; sends a bearer
/// token; JOURNEY_CALLER_&lt;ACCOUNT&gt; ("Header-Name: value", several joined by ';') sends the headers a
/// gateway would set, for a service that leaves the token to its gateway and is called directly. Printed,
/// it shows header names only.
/// </summary>
public sealed class JourneyAccount
{
    private readonly IReadOnlyList<KeyValuePair<string, string>> headers;

    public JourneyAccount(string name, string header, string value)
        : this(name, [new KeyValuePair<string, string>(header, value)])
    {
    }

    private JourneyAccount(string name, IReadOnlyList<KeyValuePair<string, string>> headers)
    {
        Name = name;
        this.headers = headers;
    }

    public string Name { get; }

    public static JourneyAccount FromEnvironment(Func<string, string?> read, string name)
    {
        var suffix = name.ToUpperInvariant().Replace('-', '_');
        string tokenVariable = "JOURNEY_TOKEN_" + suffix, callerVariable = "JOURNEY_CALLER_" + suffix;
        var token = read(tokenVariable);
        var caller = read(callerVariable);
        bool hasToken = !string.IsNullOrWhiteSpace(token), hasCaller = !string.IsNullOrWhiteSpace(caller);

        if (hasToken && hasCaller)
            throw new InvalidOperationException(
                $"{tokenVariable} and {callerVariable} are both set: keep the one the {name} account signs in with.");
        if (hasToken)
            return new JourneyAccount(name, [new("Authorization", "Bearer " + token!.Trim())]);
        if (!hasCaller)
            throw new InvalidOperationException(
                $"Neither {tokenVariable} (the {name} test account's token) nor {callerVariable} (the headers its " +
                "gateway would set) is set.");

        var parsed = new List<KeyValuePair<string, string>>();
        foreach (var part in caller!.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            var split = part.IndexOf(':');
            var header = split > 0 ? part[..split].Trim() : "";
            var value = split > 0 ? part[(split + 1)..].Trim() : "";
            if (header.Length == 0 || value.Length == 0)
                throw new InvalidOperationException(
                    $"{callerVariable} must be 'Header-Name: value', several joined by ';'.");
            if (parsed.Exists(h => string.Equals(h.Key, header, StringComparison.OrdinalIgnoreCase)))
                throw new InvalidOperationException($"{callerVariable} sets {header} twice.");
            parsed.Add(new(header, value));
        }
        return parsed.Count > 0
            ? new JourneyAccount(name, parsed)
            : throw new InvalidOperationException($"{callerVariable} must be 'Header-Name: value', several joined by ';'.");
    }

    public void SignIn(HttpRequestMessage request)
    {
        foreach (var (header, value) in headers)
            request.Headers.TryAddWithoutValidation(header, value);
    }

    public override string ToString() => $"{Name} ({string.Join(", ", headers.Select(h => h.Key))})";
}
