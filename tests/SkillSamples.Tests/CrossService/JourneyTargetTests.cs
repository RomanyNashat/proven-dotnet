using FluentAssertions;
using SkillSamples.Production;
using Xunit;

namespace SkillSamples.CrossService;

/// <summary>
/// Where a deployed journey may go: a named test environment, hosts on a list, never production. Every
/// refusal comes before the first call, and none prints a token.
/// </summary>
public sealed class JourneyTargetTests
{
    private static readonly Dictionary<string, string?> Dev = new()
    {
        ["JOURNEY_ENV"] = "dev",
        ["JOURNEY_HOSTS"] = "*.dev.example.test, refunds.example.test",
        ["JOURNEY_URL_VISITS"] = "https://visits.dev.example.test/",
        ["JOURNEY_URL_REFUNDS"] = "https://refunds.example.test",
        ["JOURNEY_TOKEN_PATIENT"] = "eyJ.dev.token",
    };

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public void Story_ALaptopStillPointsAtProduction_TheJourneyRefusesBeforeAnyCall()
    {
        // Given a shell left with the production URL from yesterday's incident, its host on the list by mistake
        var env = With(("JOURNEY_HOSTS", "*.example.test"), ("JOURNEY_URL_VISITS", "https://visits.prod.example.test"));

        // When the journey reads where to go
        var act = () => JourneyTarget.FromEnvironment(Read(env), "visits", "refunds");

        // Then it refuses, naming the service and the host, and nothing has been called
        act.Should().Throw<InvalidOperationException>().WithMessage("*visits*visits.prod.example.test*production*");
    }

    [Fact]
    public void FromEnvironment_DevWithAllowedHosts_GivesEachServiceItsUrl()
    {
        var target = JourneyTarget.FromEnvironment(Read(Dev), "visits", "refunds");

        target.Environment.Should().Be("dev");
        target.UrlOf("visits").Should().Be(new Uri("https://visits.dev.example.test/"));
        target.UrlOf("refunds").Should().Be(new Uri("https://refunds.example.test/"));
    }

    [Fact]
    public void FromEnvironment_AServiceNameWithADash_ReadsItsVariableWithAnUnderscore()
    {
        var env = With(("JOURNEY_URL_PAYMENT_API", "https://payment-api.dev.example.test"));

        JourneyTarget.FromEnvironment(Read(env), "payment-api").UrlOf("payment-api").Host.Should().Be("payment-api.dev.example.test");
    }

    [Fact]
    public void FromEnvironment_NoEnvironmentName_Refuses()
    {
        var act = () => JourneyTarget.FromEnvironment(Read(With(("JOURNEY_ENV", null))), "visits");

        act.Should().Throw<InvalidOperationException>().WithMessage("*JOURNEY_ENV*");
    }

    [Theory]
    [InlineData("prod")]
    [InlineData("Production")]
    [InlineData("PRD")]
    [InlineData("live")]
    [InlineData("prod-eu")]
    public void FromEnvironment_AnEnvironmentNamedLikeProduction_Refuses(string name)
    {
        var act = () => JourneyTarget.FromEnvironment(Read(With(("JOURNEY_ENV", name))), "visits");

        act.Should().Throw<InvalidOperationException>().WithMessage("*production*");
    }

    [Theory]
    [InlineData("products")]
    [InlineData("preprod-like-qa")]
    public void FromEnvironment_AWordThatOnlyContainsProd_IsNotProduction(string name)
    {
        var env = With(("JOURNEY_ENV", name), ("JOURNEY_HOSTS", "*.dev.example.test"));

        JourneyTarget.FromEnvironment(Read(env), "visits").Environment.Should().Be(name);
    }

    [Fact]
    public void FromEnvironment_NoHostList_Refuses()
    {
        var act = () => JourneyTarget.FromEnvironment(Read(With(("JOURNEY_HOSTS", " "))), "visits");

        act.Should().Throw<InvalidOperationException>().WithMessage("*JOURNEY_HOSTS*");
    }

    [Fact]
    public void FromEnvironment_AHostNotOnTheList_RefusesNamingIt()
    {
        var env = With(("JOURNEY_URL_VISITS", "https://visits.qa.example.test"));

        var act = () => JourneyTarget.FromEnvironment(Read(env), "visits");

        act.Should().Throw<InvalidOperationException>().WithMessage("*visits*visits.qa.example.test*JOURNEY_HOSTS*");
    }

    [Theory]
    [InlineData("dev.example.test")]
    [InlineData("visits.dev.example.test.evil.io")]
    [InlineData("visitsdev.example.test")]
    public void FromEnvironment_AStarCoversSubdomainsOnly(string host)
    {
        var env = With(("JOURNEY_URL_VISITS", $"https://{host}"));

        var act = () => JourneyTarget.FromEnvironment(Read(env), "visits");

        act.Should().Throw<InvalidOperationException>().WithMessage($"*{host}*");
    }

    [Theory]
    [InlineData(null)]
    [InlineData("visits.dev.example.test")]
    [InlineData("ftp://visits.dev.example.test")]
    public void FromEnvironment_AMissingOrNonHttpUrl_Refuses(string? url)
    {
        var act = () => JourneyTarget.FromEnvironment(Read(With(("JOURNEY_URL_VISITS", url))), "visits");

        act.Should().Throw<InvalidOperationException>().WithMessage("*JOURNEY_URL_VISITS*");
    }

    [Fact]
    public void UrlOf_AServiceNotAskedFor_Refuses()
    {
        var target = JourneyTarget.FromEnvironment(Read(Dev), "visits");

        var act = () => target.UrlOf("refunds");

        act.Should().Throw<InvalidOperationException>().WithMessage("*refunds*");
    }

    [Fact]
    public void Account_FromEnvironment_SendsItsTokenAsABearer()
    {
        var account = JourneyAccount.FromEnvironment(Read(Dev), "patient");
        using var request = new HttpRequestMessage(HttpMethod.Get, "https://visits.dev.example.test/visits/1");

        account.SignIn(request);

        request.Headers.Authorization!.ToString().Should().Be("Bearer eyJ.dev.token");
    }

    [Fact]
    public void Account_NoToken_RefusesNamingTheVariable()
    {
        var act = () => JourneyAccount.FromEnvironment(Read(Dev), "guardian");

        act.Should().Throw<InvalidOperationException>().WithMessage("*JOURNEY_TOKEN_GUARDIAN*JOURNEY_CALLER_GUARDIAN*");
    }

    [Fact]
    [Trait("Kind", "Story")]
    public void Account_BehindAGateway_SignsInWithTheHeaderTheGatewayWouldSet()
    {
        // Given a service that checks no token: its gateway checks it and passes the caller on in a header,
        // and the journey calls the service directly, as the services call each other
        var shell = new Dictionary<string, string?>(Dev) { ["JOURNEY_TOKEN_PATIENT"] = null,
            ["JOURNEY_CALLER_PATIENT"] = "X-Caller-Id: 1000000001" };
        using var request = new HttpRequestMessage(HttpMethod.Get, "https://visits.dev.example.test/visits/1");

        // When the journey signs in as the test account
        JourneyAccount.FromEnvironment(Read(shell), "patient").SignIn(request);

        // Then the request carries that header, and no bearer token
        request.Headers.GetValues("X-Caller-Id").Should().Equal("1000000001");
        request.Headers.Authorization.Should().BeNull();
    }

    [Fact]
    [Trait("Kind", "Story")]
    public void Account_GatewaySetsSeveralHeaders_SignsInWithEachOfThem()
    {
        // Given a gateway that passes the caller on in several headers (their id and their date of birth),
        // and a service that reads both
        var shell = new Dictionary<string, string?> {
            ["JOURNEY_CALLER_GUARDIAN"] = "X-Caller-Id: 1000000001; X-Caller-Birth-Date: 1990-01-31" };
        using var request = new HttpRequestMessage(HttpMethod.Get, "https://visits.dev.example.test/visits/1");

        // When the journey signs in as the test account
        var account = JourneyAccount.FromEnvironment(Read(shell), "guardian");
        account.SignIn(request);

        // Then the request carries each header once, and printed it names them without a value
        request.Headers.GetValues("X-Caller-Id").Should().Equal("1000000001");
        request.Headers.GetValues("X-Caller-Birth-Date").Should().Equal("1990-01-31");
        $"{account}".Should().Be("guardian (X-Caller-Id, X-Caller-Birth-Date)");
    }

    [Fact]
    public void Account_SameHeaderTwice_RefusesNamingIt()
    {
        var shell = new Dictionary<string, string?> { ["JOURNEY_CALLER_PATIENT"] = "X-Caller-Id: 1; x-caller-id: 2" };

        var act = () => JourneyAccount.FromEnvironment(Read(shell), "patient");

        act.Should().Throw<InvalidOperationException>().WithMessage("*sets x-caller-id twice*");
    }

    [Theory]
    [InlineData("1000000001")]
    [InlineData(": 1000000001")]
    [InlineData("X-Caller-Id:")]
    [InlineData("X-Caller-Id: 1000000001; 1990-01-31")]
    [InlineData(" ; ")]
    public void Account_CallerWithoutHeaderAndValue_RefusesNamingTheShape(string caller)
    {
        var shell = new Dictionary<string, string?> { ["JOURNEY_CALLER_PATIENT"] = caller };

        var act = () => JourneyAccount.FromEnvironment(Read(shell), "patient");

        act.Should().Throw<InvalidOperationException>().WithMessage("*'Header-Name: value'*");
    }

    [Fact]
    public void Account_TokenAndCallerBoth_RefusesRatherThanGuess()
    {
        var shell = new Dictionary<string, string?>(Dev) { ["JOURNEY_CALLER_PATIENT"] = "X-Caller-Id: 1000000001" };

        var act = () => JourneyAccount.FromEnvironment(Read(shell), "patient");

        act.Should().Throw<InvalidOperationException>().WithMessage("*both*");
    }

    [Fact]
    public void Account_ByHeader_PrintedShowsTheHeaderNameAndNeverTheValue()
    {
        var shell = new Dictionary<string, string?> { ["JOURNEY_CALLER_PATIENT"] = "X-Caller-Id: 1000000001" };

        $"{JourneyAccount.FromEnvironment(Read(shell), "patient")}".Should().Be("patient (X-Caller-Id)");
    }

    [Fact]
    public void Account_Printed_ShowsItsNameAndNeverTheToken()
    {
        var account = JourneyAccount.FromEnvironment(Read(Dev), "patient");

        $"{account}".Should().Contain("patient").And.NotContain("eyJ.dev.token");
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Production)]
    public void Production_NoIcuNoTzdata_TheGuardStillTellsDevFromProduction()
    {
        ProductionConditions.Require();

        // Names and hosts in upper case: compared without the machine's culture, so a slim image decides the same.
        var dev = With(("JOURNEY_ENV", "DEV"), ("JOURNEY_HOSTS", "*.DEV.EXAMPLE.TEST"), ("JOURNEY_URL_VISITS", "https://VISITS.dev.example.test"));
        JourneyTarget.FromEnvironment(Read(dev), "visits").UrlOf("visits").Host.Should().Be("visits.dev.example.test");

        var live = () => JourneyTarget.FromEnvironment(Read(With(("JOURNEY_ENV", "LIVE"))), "visits");
        live.Should().Throw<InvalidOperationException>().WithMessage("*production*");
    }

    private static Dictionary<string, string?> With(params (string Key, string? Value)[] changes)
    {
        var env = new Dictionary<string, string?>(Dev);
        foreach (var (key, value) in changes)
        {
            env[key] = value;
        }

        return env;
    }

    private static Func<string, string?> Read(Dictionary<string, string?> env) => name => env.GetValueOrDefault(name);
}
