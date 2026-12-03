using System.Text.Json.Nodes;
using Microsoft.AspNetCore.TestHost;
using SkillSamples.Production;
using Xunit;

namespace SkillSamples.Contracts;

/// <summary>Contract first: the API the tests build is the one the web, mobile and integration teams were sent.</summary>
public sealed class ContractFirstTests
{
    private static readonly string Agreed = Path.Combine(AppContext.BaseDirectory, "Contracts", "visits.contract.json");
    private static readonly string Built = Path.Combine(AppContext.BaseDirectory, "artifacts", "openapi.built.json");

    // Exported on every run, so `contract_check.py diff` can say what differs when the test fails.
    private static async Task<string> BuiltContractAsync(bool newRequiredField = false)
    {
        await using var api = await VisitsApi.StartV2Async(newRequiredField);
        var json = await api.GetTestClient().GetStringAsync("/openapi/v1.json");
        Directory.CreateDirectory(Path.GetDirectoryName(Built)!);
        await File.WriteAllTextAsync(Built, json);
        return json;
    }

    [Fact]
    public async Task Contract_TheBuiltApiIsTheAgreedOne()
    {
        var built = await BuiltContractAsync();

        Assert.True(AgreedContract.Matches(await File.ReadAllTextAsync(Agreed), built),
            $"The built API differs from the contract the other teams were sent. What differs: "
            + $"python contract_check.py diff \"{Agreed}\" \"{Built}\"");
    }

    [Fact]
    public async Task Contract_OnlyTheTitleVersionAndServersDiffer_StillTheAgreedOne()
    {
        var agreed = JsonNode.Parse(await File.ReadAllTextAsync(Agreed))!.AsObject();
        agreed["info"] = new JsonObject { ["title"] = "Visits", ["version"] = "2.0.0-build.42" };
        agreed["servers"] = new JsonArray(new JsonObject { ["url"] = "https://visits.dev.example" });

        Assert.True(AgreedContract.Matches(agreed.ToJsonString(), await BuiltContractAsync()));
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public async Task Story_TheContractWasSent_ThenAFieldWasMadeRequired_TheBuildStops()
    {
        // Given: the contract the mobile and integration teams were sent before the code was written
        var agreed = await File.ReadAllTextAsync(Agreed);

        // When: a later change makes "reason" required on the new visit, which installed apps never send
        var built = await BuiltContractAsync(newRequiredField: true);

        // Then: the built API is no longer the agreed one, and the build stops before any team finds out
        Assert.False(AgreedContract.Matches(agreed, built));
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Production)]
    public async Task Production_NoIcuNoTzdata_TheBuiltApiIsStillTheAgreedOne()
    {
        ProductionConditions.Require();

        Assert.True(AgreedContract.Matches(await File.ReadAllTextAsync(Agreed), await BuiltContractAsync()));
    }
}
