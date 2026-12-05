namespace SkillSamples.CrossService;

/// <summary>
/// A test account a journey signs in as: a header and its value, from JOURNEY_TOKEN_&lt;ACCOUNT&gt; as a bearer
/// token. Printed, it shows its name only.
/// </summary>
public sealed class JourneyAccount(string name, string header, string value)
{
    public string Name { get; } = name;

    public static JourneyAccount FromEnvironment(Func<string, string?> read, string name)
    {
        var variable = "JOURNEY_TOKEN_" + name.ToUpperInvariant().Replace('-', '_');
        var token = read(variable);
        return string.IsNullOrWhiteSpace(token)
            ? throw new InvalidOperationException($"{variable} is not set: the token of the {name} test account.")
            : new JourneyAccount(name, "Authorization", "Bearer " + token.Trim());
    }

    public void SignIn(HttpRequestMessage request) => request.Headers.TryAddWithoutValidation(header, value);

    public override string ToString() => $"{Name} ({header})";
}
