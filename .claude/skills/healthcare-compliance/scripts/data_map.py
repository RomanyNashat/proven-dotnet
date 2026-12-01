#!/usr/bin/env python3
"""Where a .NET service keeps and sends personal and health data, read from its code.

    python data_map.py <repo> [--fields NationalId,Mobile,...] [--json]

For each field on the list (a national id, a mobile number, a name, a date of birth, a blood type, a
diagnosis...) it finds:
- **stored:** the entity tables that hold it (entities named in `DbSet<>` or `IEntityTypeConfiguration<>`,
  the table from `ToTable`);
- **logged:** a log call that carries it;
- **cached:** a cache write that carries it, and how long it is kept (or that no expiry was found);
- **sent:** a Kafka message (its topic) or an outside HTTP call that carries it, and whether the method
  that sends it checks consent first;
and, for the service: where consent is checked, which tables something deletes from, and which tables
holding these fields nothing ever deletes from. Test projects and comments are left out.

It reads code, not data: it can't say where the logs end up, how long a topic or a log index keeps a
message, or who reads the tables. The report lists those as questions.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FIELDS = ("NationalId", "Iqama", "IqamaNumber", "PassportNumber", "Mrn", "MedicalRecordNumber", "Mobile",
          "MobileNumber", "Phone", "PhoneNumber", "Email", "FullName", "FirstName", "LastName", "PatientName",
          "DateOfBirth", "BirthDate", "BloodType", "Diagnosis", "Allergies", "Medication", "Address")
LOG = re.compile(r"\.Log(?:Information|Warning|Error|Debug|Trace|Critical)\s*\(|\bLog\.(?:Information|Warning|Error|Debug|Verbose|Fatal)\s*\(")
CACHE = re.compile(r"\b(?:SetStringAsync|SetString|SetAsync|StringSetAsync|StringSet|HashSetAsync|GetOrCreateAsync)\s*\(|\bcache\w*\.Set\s*\(", re.I)
KAFKA = re.compile(r"\bProduce(?:Async)?\s*\(\s*\"(?P<topic>[^\"]+)\"")
HTTP = re.compile(r"\b(?P<client>\w+)\.(?P<verb>Post|Put|Patch)(?:AsJson)?Async\s*\(\s*\"(?P<path>[^\"]*)\"")
CONSENT = re.compile(r"\b(?:Has|Check|Verify|Ensure|Require|Is)\w*Consent\w*\s*\(|Policy\s*=\s*\"[^\"]*Consent", re.I)
METHOD = re.compile(r"^\s*(?:public|private|protected|internal)\b[^=;]*\(")
TTL = re.compile(r"TimeSpan\.From(?P<unit>Seconds|Minutes|Hours|Days)\s*\(\s*(?P<n>\d+)")
DELETE = re.compile(r"\b(?P<ctx>\w+)\.(?P<set>\w+)\b[^;]*\b(?:ExecuteDelete(?:Async)?|RemoveRange)\s*\(")
ENTITY = re.compile(r"(?:IEntityTypeConfiguration|DbSet|EntityTypeBuilder)<(?P<name>\w+)>")
DBSET = re.compile(r"DbSet<(?P<entity>\w+)>\s+(?P<prop>\w+)")
TO_TABLE = re.compile(r"ToTable\(\s*\"(?P<table>[^\"]+)\"")
CLASS = re.compile(r"\b(?:class|record)\s+(?P<name>\w+)")
PROPERTY = re.compile(r"^\s*public\s+[\w<>?\[\], .]+\s+(?P<name>\w+)\s*\{")


def is_test(path: Path) -> bool:
    return any(p.lower() in ("tests", "test") or p.endswith((".Tests", ".Test", ".IntegrationTests")) for p in path.parts)


def source(repo: Path) -> dict[str, list[str]]:
    files = {}
    for path in sorted(repo.rglob("*.cs")):
        rel = path.relative_to(repo)
        if is_test(rel) or {"bin", "obj"} & set(rel.parts):
            continue
        text = path.read_bytes().decode("utf-8-sig", errors="replace").replace("\r\n", "\n")
        files[rel.as_posix()] = [("" if line.lstrip().startswith("//") else line) for line in text.split("\n")]
    return files


def statement(lines: list[str], start: int) -> str:
    """The statement from `start` to its `;`, across lines, as one string."""
    text, depth = "", 0
    for line in lines[start:start + 12]:
        text += " " + line
        depth += line.count("(") + line.count("{") - line.count(")") - line.count("}")
        if line.rstrip().endswith(";") and depth <= 0:
            break
    return text


def has(field: str, text: str) -> bool:
    return re.search(rf"\b{field}\b", text) is not None


def kept_for(text: str) -> str:
    m = TTL.search(text)
    if not m:
        return "no expiry found"
    unit = m["unit"].lower() if m["n"] != "1" else m["unit"].lower().rstrip("s")
    return f"kept {m['n']} {unit}"


def consent_before(lines: list[str], at: int) -> bool:
    for i in range(at, -1, -1):
        if CONSENT.search(lines[i]):
            return True
        if METHOD.match(lines[i]):
            return False
    return False


def build(repo: Path, fields: tuple[str, ...]) -> dict:
    files = source(repo)
    entities, tables, sets = set(), {}, {}
    for lines in files.values():
        text = "\n".join(lines)
        entities |= {m["name"] for m in ENTITY.finditer(text)}
        sets |= {m["prop"]: m["entity"] for m in DBSET.finditer(text)}
        config = re.search(r"IEntityTypeConfiguration<(?P<name>\w+)>", text)
        if config and (table := TO_TABLE.search(text)):
            tables[config["name"]] = table["table"]
    found: dict[str, list[dict]] = {}
    add = lambda field, entry: found.setdefault(field, []).append(entry)
    consent_checks, deleted_by, stored_in = [], {}, set()
    for rel, lines in files.items():
        current = None
        for i, line in enumerate(lines):
            at = f"{rel}:{i + 1}"
            if (c := CLASS.search(line)) and not line.strip().startswith("["):
                current = c["name"]
            if current in entities and (p := PROPERTY.match(line)) and p["name"] in fields:
                table = tables.get(current, current)
                add(p["name"], {"kind": "stored", "at": at, "detail": table})
                stored_in.add(table)
            if CONSENT.search(line):
                consent_checks.append({"at": at, "text": line.strip()[:120]})
            if (d := DELETE.search(statement(lines, i))) and ("ExecuteDelete" in line or "RemoveRange" in line):
                entity = sets.get(d["set"])
                if entity:
                    deleted_by.setdefault(tables.get(entity, entity), at)
            for pattern, kind in ((LOG, "logged"), (CACHE, "cached"), (KAFKA, "sent"), (HTTP, "sent")):
                m = pattern.search(line)
                if not m:
                    continue
                text = statement(lines, i)
                detail = ""
                if kind == "cached":
                    detail = kept_for(text)
                elif pattern is KAFKA:
                    detail = f"topic {m['topic']}"
                elif pattern is HTTP:
                    detail = f"call {m['client']}.{m['verb']} \"{m['path']}\""
                for field in fields:
                    if has(field, text):
                        entry = {"kind": kind, "at": at, "detail": detail}
                        if kind == "sent":
                            entry["no_consent"] = not consent_before(lines, i)
                        add(field, entry)
    never = sorted(t for t in stored_in if t not in deleted_by)
    return {"fields": found, "consent_checks": consent_checks, "deleted_by": deleted_by, "never_deleted": never}


def report(data: dict) -> str:
    def cell(entries: list[dict], kind: str) -> str:
        parts = []
        for e in entries:
            if e["kind"] == kind:
                flag = " **no consent check in the method**" if e.get("no_consent") else ""
                parts.append(f"{e['detail']} ({e['at']}){flag}" if e["detail"] else e["at"])
        return "<br>".join(parts) or "-"
    out = ["# Personal and health data in this service", "",
           "| Field | Stored | Logged | Cached | Sent |", "|---|---|---|---|---|"]
    for field, entries in sorted(data["fields"].items()):
        out.append(f"| {field} | " + " | ".join(cell(entries, k) for k in ("stored", "logged", "cached", "sent")) + " |")
    out += ["", "## Consent checks", ""] + ([f"- {c['at']}: `{c['text']}`" for c in data["consent_checks"]] or ["- none found"])
    out += ["", "## Deleted, and kept for good", ""]
    out += [f"- {t}: deleted at {at}" for t, at in sorted(data["deleted_by"].items())]
    out += [f"- {t}: nothing in the code deletes from it" for t in data["never_deleted"]]
    out += ["", "## What the code can't say", "",
            "- where the logs go and how long they are kept (the logging config, the log index's retention);",
            "- how long each topic keeps a message, and who consumes it;",
            "- backups, copies to other environments, and who can read the tables;",
            "- data that arrives in a field under another name, or in free text."]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("repo", type=Path)
    p.add_argument("--fields", help="comma-separated property names, instead of the default list")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    fields = tuple(f.strip() for f in a.fields.split(",")) if a.fields else FIELDS
    data = build(a.repo, fields)
    print(json.dumps(data, ensure_ascii=False, indent=1) if a.json else report(data), end="" if not a.json else "\n")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
