#!/usr/bin/env python3
"""Every sample project fails its restore on a known-vulnerable package, as the zero-vulns rule asks of a
service: NuGet's audit on, and NU1901-NU1904 errors (TreatWarningsAsErrors, or the four codes listed).

    python tools/ci/check-sample-audit.py [--root tests]

Each project is evaluated by MSBuild itself (`dotnet msbuild -getProperty`), so a setting inherited from a
Directory.Build.props counts and one a csproj overrides doesn't. Then a probe with a known high-severity
package is restored under the same setting, and must fail with NU1903: the proof the setting works. The
probe is written to a temporary folder, never committed, so the repo's dependency graph doesn't list it.

Not samples, so not checked: the eval fixtures (tests/evals), the trap fixtures that plant mistakes on
purpose (tests/traps/fixture), and the Roslyn tool's tests (the tool accepts NU1903 on Microsoft.Build,
with the reason in its csproj).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP = ("tests/evals/", "tests/traps/fixture/", "tests/ProvenRoslynMcp.Tests/")
CODES = {"NU1901", "NU1902", "NU1903", "NU1904"}
# Newtonsoft.Json 12.0.1: GHSA-5crp-9r3c-p9vr, high. The same setting the samples use.
PROBE = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>
  </PropertyGroup>
  <ItemGroup>
    <PackageReference Include="Newtonsoft.Json" Version="12.0.1" />
  </ItemGroup>
</Project>
"""


def projects(root: Path) -> list[Path]:
    found = []
    for p in sorted(root.rglob("*.csproj")):
        rel = p.relative_to(ROOT).as_posix()
        if any(part in ("bin", "obj", "artifacts") for part in p.parts) or rel.startswith(SKIP):
            continue
        found.append(p)
    return found


def audited(props: dict) -> bool:
    if (props.get("NuGetAudit") or "true").lower() == "false":
        return False
    if (props.get("TreatWarningsAsErrors") or "").lower() == "true":
        return True
    listed = {c.strip() for c in (props.get("WarningsAsErrors") or "").replace(",", ";").split(";")}
    return CODES <= listed


def evaluate(project: Path) -> dict:
    done = subprocess.run(["dotnet", "msbuild", str(project), "-getProperty:NuGetAudit",
                           "-getProperty:TreatWarningsAsErrors", "-getProperty:WarningsAsErrors"],
                          capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        raise SystemExit(f"MSBuild couldn't evaluate {project}: {(done.stdout + done.stderr).strip()[-400:]}")
    return json.loads(done.stdout)["Properties"]


def probe_fails() -> bool:
    with tempfile.TemporaryDirectory(prefix="zero-vulns probe ") as folder:
        project = Path(folder) / "Probe.csproj"
        project.write_text(PROBE, encoding="utf-8")
        (Path(folder) / "Directory.Build.props").write_text("<Project />\n", encoding="utf-8")
        (Path(folder) / "Directory.Packages.props").write_text("<Project />\n", encoding="utf-8")
        done = subprocess.run(["dotnet", "restore", str(project)], capture_output=True, text=True, encoding="utf-8")
    return done.returncode != 0 and "NU1903" in done.stdout + done.stderr


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=str(ROOT / "tests"))
    args = ap.parse_args(argv)
    missing = [p.relative_to(ROOT).as_posix() for p in projects(Path(args.root)) if not audited(evaluate(p))]
    for m in missing:
        print(f"::error file={m}::a known-vulnerable package only warns here: set TreatWarningsAsErrors, or "
              "NU1901;NU1902;NU1903;NU1904 in WarningsAsErrors (zero-vulns)")
    if not probe_fails():
        print("::error title=zero-vulns probe::the probe restored a known-vulnerable package without NU1903: "
              "the audit setting no longer fails the restore")
        return 1
    print(f"{len(projects(Path(args.root))) - len(missing)} sample projects fail on a known-vulnerable package; "
          "the probe's restore fails with NU1903")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
