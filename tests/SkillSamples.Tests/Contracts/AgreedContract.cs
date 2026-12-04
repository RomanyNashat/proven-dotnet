using System.Text.Json.Nodes;

namespace SkillSamples.Contracts;

/// <summary>
/// The OpenAPI document a service builds, held to the contract the other teams were sent. The title, version
/// and servers change with every build and deployment, so they aren't part of the contract.
/// </summary>
public static class AgreedContract
{
    public static bool Matches(string agreedJson, string builtJson) =>
        JsonNode.DeepEquals(WithoutBuildDetails(agreedJson), WithoutBuildDetails(builtJson));

    private static JsonObject WithoutBuildDetails(string json)
    {
        var document = JsonNode.Parse(json)!.AsObject();
        document.Remove("info");
        document.Remove("servers");
        return document;
    }
}
