# localization: bilingual data and Arabic search

Part of the `localization` skill, kept here so the skill itself stays whole after a compact.

## 8. Bilingual data: `NameAr` / `NameEn`

The shape here is **two bounded columns**, both under the column rules (explicit length), plus the search
column from §9. Tested on PostgreSQL and SQL Server (`tests/SkillSamples.Tests/Localization/`):

<!-- sample: tests/SkillSamples.Tests/Localization/HospitalConfiguration.cs -->
```csharp
// A service has one engine and keeps one branch; both are here so CI checks both.
public sealed class HospitalConfiguration(bool sqlServer) : IEntityTypeConfiguration<Hospital>
{
    public void Configure(EntityTypeBuilder<Hospital> builder)
    {
        builder.ToTable("hospitals");
        var id = builder.Property(h => h.Id).HasColumnName("id");
        if (sqlServer)
        {
            id.UseIdentityColumn();
        }
        else
        {
            id.UseIdentityAlwaysColumn();
        }

        // IsUnicode() makes nvarchar(n) on SQL Server. A varchar column there stores Arabic as "???" (tested),
        // with no error. PostgreSQL's varchar(n) is UTF-8 and ignores IsUnicode.
        builder.Property(h => h.NameAr).HasColumnName("name_ar").HasMaxLength(200).IsUnicode();
        builder.Property(h => h.NameEn).HasColumnName("name_en").HasMaxLength(200).IsUnicode();
        builder.Property(h => h.NameArSearch).HasColumnName("name_ar_search").HasMaxLength(200).IsUnicode();

        // Prefix search. PostgreSQL needs varchar_pattern_ops for LIKE 'x%' unless the database collation is C;
        // on SQL Server a plain index serves it.
        var search = builder.HasIndex(h => h.NameArSearch).HasDatabaseName("ix_hospitals_name_ar_search");
        if (!sqlServer)
        {
            search.HasOperators("varchar_pattern_ops");
        }
    }
}
```

- **SQL Server: Arabic needs `nvarchar(n)`** (`IsUnicode()`). In a `varchar(n)` column under the default
  collation, every Arabic letter is stored as `?`, with no error and no warning (tested: `مستشفى` comes back
  as `??????`). The same goes for hand-written DDL and Dapper table scripts. PostgreSQL's `varchar(n)` is
  UTF-8 and stores it as is.
- EF maps a string to Unicode by default, so the trap is in scripts and in `IsUnicode(false)` "to save
  space", not in a plain `HasMaxLength`.

Pick the column **in the query**, so only one language leaves the database:

<!-- sample: tests/SkillSamples.Tests/Localization/HospitalSearch.cs -->
```csharp
public sealed record HospitalItem(int Id, string Name);

public static class HospitalSearch
{
    /// <summary>
    /// Matches what the user typed against the normalized column, and returns the name in the request's
    /// language only: the CASE runs in SQL, so the other language never leaves the database.
    /// </summary>
    public static Task<List<HospitalItem>> SearchAsync(
        this HospitalsDbContext db, string language, string typed, CancellationToken ct)
    {
        var term = ArabicSearch.NormalizeForSearch(typed);
        return db.Hospitals.AsNoTracking()
            .Where(h => h.NameArSearch.StartsWith(term))
            .OrderBy(h => h.Id)
            .Select(h => new HospitalItem(h.Id, language == LanguageHeader.Arabic ? h.NameAr : h.NameEn))
            .ToListAsync(ct);
    }
}
```

Dapper: `SELECT id, CASE WHEN @lang = 'ar' THEN name_ar ELSE name_en END AS name ...`. MongoDB: the same
two fields (`nameAr`, `nameEn`) and a projection. When one language is optional, fall back to the other
in the projection rather than returning null.

## 9. Searching Arabic text

People type the same word several ways: أحمد/احمد, مستشفى/مستشفي, with or without tashkeel. A plain
`ILIKE`, collation or index won't match them. Store a **normalized search column** next to the name,
filled by the app on every write, and normalize the search input with the same function:

<!-- sample: tests/SkillSamples.Tests/Localization/ArabicSearch.cs -->
```csharp
public static class ArabicSearch
{
    public static string NormalizeForSearch(string value)
    {
        var builder = new StringBuilder(value.Length);
        foreach (var ch in value)
        {
            if (ch is >= 'ً' and <= 'ْ' or 'ٰ' or 'ـ') continue;   // tashkeel, tatweel
            builder.Append(ch switch
            {
                'أ' or 'إ' or 'آ' or 'ٱ' => 'ا',
                'ى' => 'ي',
                'ة' => 'ه',
                'ؤ' => 'و',
                'ئ' => 'ي',
                _ => ch,
            });
        }
        return builder.ToString().Trim();
    }
}
```

`"أَحْمَد"` → `"احمد"`, `"مستشفى المَدينة"` → `"مستشفي المدينه"` (tested).
Column: `name_ar_search`, the same type as the name (`nvarchar(n)` on SQL Server, `varchar(n)` on
PostgreSQL), filled by the entity whenever the name changes, and indexed for prefix search: a b-tree with
`varchar_pattern_ops` on PostgreSQL, a plain index on SQL Server (both in the configuration above).
Tested on both engines: "مستشفي احمد" finds "مستشفى أحمد التخصصي". It's derived data, so a backfill
script fills it for existing rows. MongoDB: the same field
plus an index. This is deterministic, unlike collation strength settings, and behaves the same on
every engine.
