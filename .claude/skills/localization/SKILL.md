---
name: localization
description: "Arabic/English in .NET: x-language header, resx or JSON messages, the ar-SA Hijri calendar and digit traps, ICU on Alpine, NameAr/NameEn data, Arabic search."
---

# Localization (Arabic / English)

Callers send `x-language: ar` or `en`. Every service reads it itself, and services localize their text
with either **resx** or **JSON** files. Both are supported here; neither is forced.

Three rules carry most of the value:
1. **The header changes the text, never the formatting.** `ar-SA`'s defaults come from the machine's
   ICU: its calendar is Hijri on one image and Gregorian on the next. If it becomes the formatting
   culture, dates and numbers change with the machine.
2. **Follow the service's existing pattern** (resx or JSON). Never mix the two in one service.
3. **Know whether the runtime has ICU.** Many teams' images are Alpine, which ships without ICU and
   tzdata. resx needs ICU; JSON doesn't.

## 1. The traps (measured on .NET 10, and tested in CI)

| What | What happens | Fix |
|---|---|---|
| `new CultureInfo("ar-SA")` | **Its calendar depends on the machine's ICU.** With Ubuntu 24.04's it is Umm al-Qura (Hijri): `DateTime.ToString()` gives `23/4/1448 بعد الهجرة` and `DateTime.Parse("2026-10-04")` **fails**. With Ubuntu 26.04's it is Gregorian. Both seen in CI: the laptop, the CI runner and the pod can each give a different date from the same code | Never make `ar-SA` the formatting culture (§3); where a person reads a date, name the calendar (§6) |
| Numbers under Arabic cultures | `1234.5.ToString("N2")` can give `1٬234٫50` (measured with Ubuntu 24.04's ICU); parsing `"1234.50"` back can fail | Same: formatting culture stays `en-US`; machine values use `InvariantCulture` |
| Alpine or chiseled image | No ICU, globalization-invariant mode: creating `ar-SA` **throws** `CultureNotFoundException`, and so does `en-US` (only the invariant culture exists). With resx set up, the service won't start. Tested on a slim image: the JSON pattern works there; the resx guard, Arabic dates and `en-US` all fail loudly | §4 guard; or use JSON (§5), with `InvariantCulture` for formatting |
| Same images, time zones | No tzdata: `FindSystemTimeZoneById("Asia/Riyadh")` **throws** | §7 fixed-offset fallback |
| A Windows time-zone id | `"Arab Standard Time"` resolves on Linux only through ICU. Tested on an image with tzdata but no ICU: `Asia/Riyadh` works, `Arab Standard Time` **throws** | IANA ids (`Asia/Riyadh`) everywhere, Windows included |
| `CultureInfo("ar")` (neutral) | Gregorian calendar, but still Arabic separators | Don't rely on it for formatting either |

**API values are never localized.** JSON bodies, query strings, logs, SQL, cache keys and message
payloads stay culture-free: ISO 8601 UTC dates, invariant numbers. System.Text.Json already does this;
string interpolation and `ToString()` don't, so any of those on a machine value needs
`CultureInfo.InvariantCulture`.

## 2. Reading the header (both patterns)

<!-- sample: tests/SkillSamples.Tests/Localization/LanguageHeader.cs -->
```csharp
public static class LanguageHeader
{
    public const string Name = "x-language";
    public const string Arabic = "ar";
    public const string English = "en";

    // "ar", "ar-SA", "AR" → ar. Anything else, or no header → en.
    public static string Parse(string? value) =>
        value is not null && value.Trim().StartsWith(Arabic, StringComparison.OrdinalIgnoreCase) ? Arabic : English;
}
```

## 3. Choosing the pattern

**Existing service: detect, then follow.**
- **resx:** `Resources/*.resx`, `AddLocalization`, `IStringLocalizer<T>`, `UseRequestLocalization`.
- **JSON:** `*.json` translation files (often `i18n/`, `Localization/`, `Translations/`) and a custom
  lookup class.

If a service has both, say so and ask which one is the keeper. Don't add a third.

**New service: ask.** The difference that matters:

| | resx (Pattern A) | JSON (Pattern B) |
|---|---|---|
| Needs ICU in the image | **Yes** | No: looks up by language code, not by culture |
| Validation messages | Plugs into `IStringLocalizer` and DataAnnotations directly | Pass text in yourself (`WithMessage`) |
| Where the text lives | Compiled into the assembly | Files today; **swappable source**, e.g. a central store later |
| Who can edit it | Developers (rebuild) | Anyone who can edit JSON (no rebuild once it's remote) |

## 4. Pattern A — resx

In `references/messages.md`: read it when adding or changing a message (after choosing the pattern, §3).

## 5. Pattern B — JSON

In `references/messages.md`: read it when adding or changing a message (after choosing the pattern, §3).

## 6. Dates a person reads

- **API:** ISO 8601 UTC, always. The frontend formats.
- **Text the backend writes itself** (SMS, push, email, PDF):
  - Arabic month names on the Gregorian calendar (`4 أكتوبر 2026`): a clone of `ar-SA` with the
    Gregorian calendar set.
  - **Hijri, only where the business asks for it** (`23 ربيع الآخر 1448`): a clone with `UmAlQuraCalendar`
    set, named as Hijri so nobody uses it by accident. Never plain `ar-SA` for either: its calendar is
    whatever the machine's ICU says.

<!-- sample: tests/SkillSamples.Tests/Localization/Cultures.cs -->
```csharp
public static class Cultures
{
    // ar-SA's default calendar comes from the machine's ICU: Umm al-Qura (Hijri) with Ubuntu 24.04's, Gregorian
    // with 26.04's. Both cultures set the calendar themselves, so a date reads the same on every machine.
    // Built on first use, not in a static initializer: on an image without ICU that would be a
    // TypeInitializationException on every use of the class; this way the error says what's missing.
    private static readonly Lazy<CultureInfo> Gregorian = new(() => ArabicWith(new GregorianCalendar(GregorianCalendarTypes.Localized)));
    private static readonly Lazy<CultureInfo> Hijri = new(() => ArabicWith(new UmAlQuraCalendar()));

    public static CultureInfo ArabicGregorian => Gregorian.Value;
    public static CultureInfo ArabicHijri => Hijri.Value;

    private static CultureInfo ArabicWith(Calendar calendar)
    {
        CultureInfo arSa;
        try
        {
            arSa = CultureInfo.GetCultureInfo("ar-SA");
        }
        catch (CultureNotFoundException ex)
        {
            throw new InvalidOperationException(
                "Arabic dates need the ar-SA culture, but the runtime has no ICU (globalization-invariant mode). " +
                "Add ICU to the runtime image.", ex);
        }

        var culture = (CultureInfo)arSa.Clone();
        culture.DateTimeFormat.Calendar = calendar;
        return CultureInfo.ReadOnly(culture);
    }
}
```

`date.ToString("d MMMM yyyy", Cultures.ArabicGregorian)` gives `4 أكتوبر 2026`; with `ArabicHijri`, `23 ربيع الآخر 1448`. Both are tested, and both need ICU.

To check which calendar a culture writes with, read `culture.DateTimeFormat.Calendar`. `culture.Calendar`
is the culture's *default* and doesn't change when you set one: `Cultures.ArabicHijri.Calendar` still
reports Gregorian on a machine whose ICU defaults `ar-SA` to Gregorian, while it writes Hijri dates
(tested; an assertion on `.Calendar` is how this repo's own test went wrong first).

On a JSON-pattern service without ICU, write the date as `yyyy-MM-dd` or keep Arabic
month names in the translation file.

## 7. Saudi time without tzdata

<!-- sample: tests/SkillSamples.Tests/Localization/RiyadhTime.cs -->
```csharp
// Saudi Arabia is UTC+3 all year, with no daylight saving, so a fixed offset is exact.
public static class RiyadhTime
{
    public static readonly TimeZoneInfo Zone = Resolve();

    private static TimeZoneInfo Resolve()
    {
        try { return TimeZoneInfo.FindSystemTimeZoneById("Asia/Riyadh"); }
        catch (TimeZoneNotFoundException) { return TimeZoneInfo.CreateCustomTimeZone("Asia/Riyadh", TimeSpan.FromHours(3), "Riyadh", "Riyadh"); }
    }
}
```
Store UTC (`timestamptz` on PostgreSQL, `datetime2(3)` holding UTC on SQL Server); convert to Riyadh time only for display or for business rules about the
local day ("before midnight Riyadh time"). Get "now" from `TimeProvider`.

## 8. Bilingual data: `NameAr` / `NameEn`

In `references/bilingual-data.md`: read it when a table holds names in two languages, or a search matches Arabic text.

## 9. Searching Arabic text

In `references/bilingual-data.md`: read it when a table holds names in two languages, or a search matches Arabic text.

## 10. Notifications and SMS

In `references/notifications.md`: read it when sending a notification or an SMS.

## 11. Logs and OpenAPI

- **Logs are never localized**: English messages, invariant values. With the culture split in §4 the
  formatting culture is already `en-US`; a Serilog sink can also pin
  `formatProvider: CultureInfo.InvariantCulture`.
- **OpenAPI:** document `x-language` once, as a global header parameter, not on every operation.

## 12. Testing

Tested as a story: a phone sends `AR-sa`; the reminder SMS comes out in Arabic with a Gregorian Arabic
date, a reference in western digits (it's typed into a search box later), and the English footer where
Arabic has no text yet.

Run the culture-sensitive code under `ar-SA` on purpose. On a developer machine it never is, which is
why these bugs reach production.

<!-- sample: tests/SkillSamples.Tests/Localization/CultureScope.cs -->
```csharp
public sealed class CultureScope : IDisposable
{
    private readonly CultureInfo _culture = CultureInfo.CurrentCulture;
    private readonly CultureInfo _uiCulture = CultureInfo.CurrentUICulture;

    public CultureScope(string name) : this(CultureInfo.GetCultureInfo(name))
    {
    }

    public CultureScope(CultureInfo culture)
    {
        CultureInfo.CurrentCulture = culture;
        CultureInfo.CurrentUICulture = culture;
    }

    public void Dispose()
    {
        CultureInfo.CurrentCulture = _culture;
        CultureInfo.CurrentUICulture = _uiCulture;
    }
}
```

The trap it catches, tested: `$"APT-{date:yyyyMMdd}"` under a Hijri culture (`ar-SA` with older ICU)
writes a **Hijri** date, while `string.Create(CultureInfo.InvariantCulture, $"APT-{date:yyyyMMdd}")` stays
`APT-20261004`. Test under `Cultures.ArabicHijri`, not `ar-SA`: with newer ICU, `ar-SA` is Gregorian and
the bug hides.

In a service test (FluentAssertions, as in the rules):

```csharp
[Fact]
public void BuildReference_UnderArabicCulture_StaysGregorianAndLatin()
{
    using var _ = new CultureScope("ar-SA");
    var reference = AppointmentReference.Build(new DateTime(2026, 10, 4), 1234);
    reference.Should().Be("APT-20261004-1234");
}
```
- Each localized endpoint gets a test with `x-language: ar` and one with `en`.
- Pattern B: one test that every key in `en.json` exists in `ar.json`.

## 13. Review checklist (used by `code-reviewer`)

- `ToString()`, `Parse`, `TryParse` or interpolation on a date or number that reaches an API, log, SQL,
  cache key or file, without `CultureInfo.InvariantCulture` or an explicit format.
- `ar-SA` (or the header) used as the formatting culture rather than the UI culture.
- A Hijri date produced anywhere the business didn't ask for one.
- Plain `ar-SA` formatting a date a person reads: its calendar differs by machine. Use the named cultures.
- `FindSystemTimeZoneById` with no fallback, or `DateTime.Now`.
- resx and JSON both in one service, or a third pattern added.
- resx in a service whose runtime has no ICU, without the guard.
- A bilingual column without `HasMaxLength`, or both languages returned when the caller wanted one.
- Arabic search on the raw column instead of a normalized one.
- A count in Arabic text with one template for every number, instead of a text per plural form.
