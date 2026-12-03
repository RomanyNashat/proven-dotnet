---
name: api-contract-evolution
description: "Draw an API contract before the code and hold the build to it; change an API installed mobile apps call without breaking them: enums, oasdiff, changes for the mobile team."
version: 1.2.0
---

# Changing an API that installed apps call

A web page updates with the release. An app on a phone doesn't: some patients stay on an old version for
months. So every response has to stay readable by every app version you still support, and every request
those versions send has to keep working.

## Contract first

When a story or an epic adds or changes an endpoint, the final contract is drawn before any test or code,
and sent as a file to every team that calls it (web, mobile, the gateway's integration team), so they work
while you build. In a story's ledger this is the `contract` step, after the story check (`story-flow`).

1. **Draw it as code with no logic.** Each endpoint mapped with its route and method; its request and
   response as records with every field (type, nullable, required, enum, the column's max length); its
   results typed (`Results<Ok<VisitDto>, NotFound, ProblemHttpResult>`); validation as 400 and each other
   failure as ProblemDetails with its error code; permission, headers, paging; an example where the shape
   isn't obvious. The handler bodies wait for the build. `api-design` has each piece.
2. **Export it.** The tests start the app in a test host (`testing-integration`) and save what
   `/openapi/v1.json` serves (or the Swagger JSON the service already serves) to
   `artifacts/openapi.built.json`; or generate it at build time (`Microsoft.Extensions.ApiDescription.Server`).
3. **Accept it and send it.** The file becomes the agreed contract, committed in the service:

```bash
python ~/.claude/skills/api-contract-evolution/scripts/contract_check.py accept artifacts/openapi.built.json \
  contracts/visits.openapi.json --handoff handoff.md --headers App-Version,x-language
```

   The first time there is no handoff: the file is what you send. An epic has one contract; each story
   builds its part of it.
4. **Hold the build to it.** After the tests export the built document, the pipeline (or the developer
   before an MR) runs:

```bash
python ~/.claude/skills/api-contract-evolution/scripts/contract_check.py diff contracts/visits.openapi.json \
  artifacts/openapi.built.json
```

   It exits 1 when the built API differs, naming each endpoint and what the difference means for an app
   already installed, and any other difference by its place in the document. The title, version and
   servers are not the contract. A change made on purpose goes through `accept` again, and its
   `handoff.md` goes to the same teams.

The same gate inside the service's tests, so it fails wherever the tests run: the test exports the built
document on every run (for `diff` to explain) and compares it with the agreed file, leaving out what isn't
the contract.

<!-- sample: tests/SkillSamples.Tests/Contracts/AgreedContract.cs -->
```csharp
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
```

<!-- sample: tests/SkillSamples.Tests/Contracts/ContractFirstTests.cs -->
```csharp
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
```

Tested: the built API matches the agreed file, and still does when only the title, version and servers
change. As a story, the contract was sent, then a later change made `reason` required on a new visit, and
the build stops. On a slim image the built API is still the agreed one, and CI runs `contract_check.py
diff` on the exported file as a pipeline would.

The failing tests (`qa-engineer`) are written against the contract: each journey calls the endpoints as
drawn and reads back through them (`rules/testing.md`).

## What breaks an installed app

Each row is tested (`Contracts/ContractTests.cs`) with the app's release-1 model read strictly, as typed
mobile clients do.

| Change in the new release | What last month's app does |
|---|---|
| A new optional field in a response | Ignores it. Safe |
| **A new value in a response enum** (`"Cancelled"`) | **Can't read the response at all**: the whole screen fails, not only the status |
| A field removed or renamed | An error if its model requires the field; if not, a silent blank where the value was |
| **A new required field in a request** | **Every request it sends is rejected** (400) |

A changed type, a narrowed format or a different error shape break it the same way. When in doubt, it's
breaking: the old app can't be fixed after the fact.

## Expand, migrate, contract

1. **Expand.** Add the new field or endpoint next to the old one. Old apps keep working.
2. **Migrate.** Ship the app version that uses it, and wait until the oldest version you support has it.
   The app sends its version (an `App-Version` header, or your equivalent): log it, and you know who still
   calls the old shape.
3. **Contract.** Remove the old one once no supported version reads it, after marking it deprecated.

A new enum value is an expand step too: send it only to app versions that know it (check the app's
version), and map it to an existing value for the others, until the oldest supported app knows it.

## Saying an endpoint is going away

<!-- sample: tests/SkillSamples.Tests/Contracts/Deprecation.cs -->
```csharp
public static class Deprecation
{
    /// <summary>
    /// Marks an endpoint as going away: <c>Deprecation</c> (RFC 9745, a Unix time), <c>Sunset</c> (RFC 8594, an
    /// HTTP date) and a link to what replaces it. Apps and their logs can see it long before it stops working.
    /// </summary>
    public static RouteHandlerBuilder Deprecated(this RouteHandlerBuilder endpoint, DateTimeOffset since, DateTimeOffset sunset, string replacement) =>
        endpoint.AddEndpointFilter(async (context, next) =>
        {
            var headers = context.HttpContext.Response.Headers;
            headers["Deprecation"] = "@" + since.ToUnixTimeSeconds().ToString(CultureInfo.InvariantCulture);
            headers["Sunset"] = sunset.ToString("R", CultureInfo.InvariantCulture);
            headers.Link = $"<{replacement}>; rel=\"deprecation\"";
            return await next(context);
        });
}
```

Use it as `app.MapGet(...).Deprecated(since, sunset, "/v2/visits/{id}")`. Tested: the response carries
`Deprecation: @1788220800`, `Sunset: Mon, 01 Mar 2027 00:00:00 GMT` and the link, the same on an image
without ICU.

## Catching it in CI: oasdiff, set for installed apps

[oasdiff](https://github.com/oasdiff/oasdiff) compares two OpenAPI documents and lists the breaking
changes. Run it on every merge request, comparing the document generated from the branch with the one from
the main branch:

```bash
oasdiff breaking --fail-on ERR --severity-levels oasdiff-levels.txt main.json branch.json
```

**At its defaults it lets the most common app-breaking change through.** It rates a new response enum value
a warning, so `--fail-on ERR` passes it. Tested: the two releases above, as ASP.NET Core generates their
documents, pass at the defaults and fail with this levels file:

<!-- sample: tests/SkillSamples.Tests/Contracts/oasdiff-levels.txt -->
```text
response-property-enum-value-added err
```

Removed response fields and new required request fields are errors already. `--fail-on WARN` also works,
but fails on warnings that don't matter to an app.

To get the documents: generate them at build time (`Microsoft.Extensions.ApiDescription.Server`), or start
the app in a test host and fetch `/openapi/v1.json`, as the tests do. Where the check runs (each service's
pipeline, or wherever the documents are collected) is the team's call.

## Telling the mobile team what changed

Before a release that touches what an app calls, the mobile team gets a handoff: each endpoint that
changed, an example request and response, its errors and headers, and what an installed app will see.
Build it from the same two documents oasdiff compares:

```bash
python ~/.claude/skills/api-contract-evolution/scripts/api_handoff.py main.json branch.json \
  --headers App-Version --out handoff.md
```

It judges each change by the table above: `breaks`, `risky` (a blank where a value was, or a field that
may now be missing), `safe`, or `note` (a new status code, a field the server stops reading, a deprecated
endpoint). What breaks comes first, each with the line an app developer needs ("send `Cancelled` only to
app versions that know it"). `--headers` names what every call already sends. Examples come from the
document's own `example` where it has one, and from the schema otherwise. On the two releases above it
puts `GET /visits/{id}` first, broken by `Cancelled`, with the room as safe and the new cancel endpoint's
404 and 409 as ProblemDetails. `--fail-on-break` exits 1 when anything breaks.

Send it through `simplicity` before it goes out: the tables stay, and the sentences around them get
shorter.

## Rules
- Every response stays readable by the oldest app version you support; every request it sends stays valid.
- New enum values in responses, removed fields and new required request fields are breaking for apps.
- Expand, migrate, contract. Deprecate with `Deprecation` and `Sunset` before removing.
- oasdiff on every merge request, with the enum rule raised to an error.
