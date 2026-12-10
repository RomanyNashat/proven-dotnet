namespace SkillSamples.CrossService;

/// <summary>
/// A test account a journey signs in as: a header and its value. JOURNEY_TOKEN_&lt;ACCOUNT&gt; sends a bearer
/// token; JOURNEY_CALLER_&lt;ACCOUNT&gt; ("Header-Name: value") sends the header a gateway would set, for a
/// service that leaves the token to its gateway and is called directly. Printed, it shows its name only.
/// </summary>
public sealed class JourneyAccount(string name, string header, string value)
{
    public string Name { get; } = name;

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
            return new JourneyAccount(name, "Authorization", "Bearer " + token!.Trim());
        if (!hasCaller)
            throw new InvalidOperationException(
                $"Neither {tokenVariable} (the {name} test account's token) nor {callerVariable} (the header its " +
                "gateway would set) is set.");

        var split = caller!.IndexOf(':');
        var header = split > 0 ? caller[..split].Trim() : "";
        var value = split > 0 ? caller[(split + 1)..].Trim() : "";
        return header.Length > 0 && value.Length > 0
            ? new JourneyAccount(name, header, value)
            : throw new InvalidOperationException($"{callerVariable} must be 'Header-Name: value'.");
    }

    public void SignIn(HttpRequestMessage request) => request.Headers.TryAddWithoutValidation(header, value);

    public override string ToString() => $"{Name} ({header})";
}
