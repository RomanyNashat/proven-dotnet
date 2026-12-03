# localization: messages in resx or JSON

Part of the `localization` skill, kept here so the skill itself stays whole after a compact.

## 4. Pattern A — resx

<!-- sample: tests/SkillSamples.Tests/Localization/XLanguageCultureProvider.cs -->
```csharp
// The header picks the UI culture (text) only. The formatting culture is en-US for every request.
public sealed class XLanguageCultureProvider : RequestCultureProvider
{
    public override Task<ProviderCultureResult?> DetermineProviderCultureResult(HttpContext httpContext)
    {
        var ui = LanguageHeader.Parse(httpContext.Request.Headers[LanguageHeader.Name]) == LanguageHeader.Arabic ? "ar-SA" : "en-US";
        return Task.FromResult<ProviderCultureResult?>(new ProviderCultureResult(culture: "en-US", uiCulture: ui));
    }
}
```

```csharp
// Program.cs
builder.Services.AddLocalization(o => o.ResourcesPath = "Resources");
builder.Services.Configure<RequestLocalizationOptions>(o =>
{
    o.DefaultRequestCulture = new RequestCulture(culture: "en-US", uiCulture: "en-US");
    o.SupportedCultures = [new CultureInfo("en-US")];                             // formatting
    o.SupportedUICultures = [new CultureInfo("en-US"), new CultureInfo("ar-SA")];  // text
    o.RequestCultureProviders = [new XLanguageCultureProvider()];
});
// ...
GlobalizationGuard.RequireArabicCulture();   // before the first request, see below
app.UseRequestLocalization();                // before the endpoints
```

Files: `Resources/SharedResource.resx` (English) and `Resources/SharedResource.ar.resx`. Name the
Arabic file with the neutral **`ar`**: `ar-SA` falls back to it. Use it through
`IStringLocalizer<SharedResource> text` → `text["AppointmentNotFound", id]`.

**Gotcha: the assembly name differs from the root namespace.** The localizer finds the resources by
assembly name, so with an assembly `payments.api` and namespace `Payments.Api` it silently returns the
key instead of the text. Fix: `[assembly: RootNamespace("Payments.Api")]`.

**The ICU guard.** Without ICU, creating the cultures throws during startup with an error that doesn't
say why. This guard turns that into a clear message:

<!-- sample: tests/SkillSamples.Tests/Localization/GlobalizationGuard.cs -->
```csharp
public static class GlobalizationGuard
{
    public static void RequireArabicCulture()
    {
        try { _ = CultureInfo.GetCultureInfo("ar-SA", predefinedOnly: true); }
        catch (CultureNotFoundException ex)
        {
            throw new InvalidOperationException(
                "This service localizes with resx and needs the ar-SA culture, but the runtime has no ICU " +
                "(globalization-invariant mode). Add ICU to the runtime image, or use the JSON pattern.", ex);
        }
    }
}
```

Repos don't hold a Dockerfile; the image comes from your pipeline. If the guard
fires, the fix is ICU in that pipeline's runtime image (`icu-libs`, with invariant mode off), or the
JSON pattern. It is not a Dockerfile in the repo.

**Validation messages:** FluentValidation: `.WithMessage(_ => text["Field.Required"])`. Controllers
with DataAnnotations: `AddControllers().AddDataAnnotationsLocalization()`.

## 5. Pattern B — JSON

Text is looked up by language code (`"ar"`/`"en"`), never through `CultureInfo`, so it works on an
image with no ICU. The source is an interface: a file today, a central store later, with the same
callers.

<!-- sample: tests/SkillSamples.Tests/Localization/JsonTranslations.cs -->
```csharp
public interface ITranslationSource
{
    Task<IReadOnlyDictionary<string, string>> LoadAsync(string language, CancellationToken cancellationToken);
}

// i18n/{language}.json: { "Errors.AppointmentNotFound": "Appointment {0} was not found." }
public sealed class FileTranslationSource(IHostEnvironment environment) : ITranslationSource
{
    public async Task<IReadOnlyDictionary<string, string>> LoadAsync(string language, CancellationToken cancellationToken)
    {
        var path = Path.Combine(environment.ContentRootPath, "i18n", $"{language}.json");
        await using var stream = File.OpenRead(path);
        return await JsonSerializer.DeserializeAsync<Dictionary<string, string>>(stream, cancellationToken: cancellationToken)
               ?? new Dictionary<string, string>();
    }
}

// Each language loads once and stays in memory. Missing Arabic → English; missing key → the key itself.
public sealed class TranslationCatalog(ITranslationSource source)
{
    private readonly ConcurrentDictionary<string, Lazy<Task<IReadOnlyDictionary<string, string>>>> _languages = new();

    public async Task<string> GetAsync(string key, string language, CancellationToken cancellationToken = default)
    {
        var texts = await _languages
            .GetOrAdd(language, lang => new Lazy<Task<IReadOnlyDictionary<string, string>>>(() => source.LoadAsync(lang, CancellationToken.None)))
            .Value;
        if (texts.TryGetValue(key, out var text)) return text;
        return language == LanguageHeader.English ? key : await GetAsync(key, LanguageHeader.English, cancellationToken);
    }
}

public sealed class RequestLanguage(IHttpContextAccessor accessor)
{
    public string Value => LanguageHeader.Parse(accessor.HttpContext?.Request.Headers[LanguageHeader.Name]);
}
```

```csharp
// Program.cs
builder.Services.AddHttpContextAccessor();
builder.Services.AddSingleton<ITranslationSource, FileTranslationSource>();
builder.Services.AddSingleton<TranslationCatalog>();
builder.Services.AddScoped<RequestLanguage>();
// csproj: <Content Update="i18n/*.json" CopyToOutputDirectory="PreserveNewest" />
```

Fill placeholders with `string.Format(CultureInfo.InvariantCulture, text, args)`. A remote source
(central store, Redis, config service) implements the same `ITranslationSource`. It needs a cache with
expiry or a reload signal, plus a local file fallback so a store outage doesn't take the text with it.
