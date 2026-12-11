"""The C# projects CodeQL builds to scan, and the check that none is left out by accident.

    python3 tools/ci/codeql-projects.py list  [--root DIR]   # the project folders to build, one per line
    python3 tools/ci/codeql-projects.py check [--root DIR]   # exit 1 if a .csproj is in neither list

The lists are in tools/ci/codeql-projects.txt. A project counts as scanned when it is a `build` entry or a
project one of them references (followed through ProjectReference, as the build does). Every other
.csproj must sit under a `skip` prefix, which carries its reason. `check` also fails on a `build` entry
with no project and on a `skip` prefix that no longer matches anything, so the list can't go stale.
"""
import pathlib
import re
import sys

REFERENCE = re.compile(r'<ProjectReference\s+Include="([^"]+)"', re.IGNORECASE)
IGNORED_DIRS = {"bin", "obj", ".git", "node_modules"}


def read_lists(root):
    build, skip = [], []
    for line in (root / "tools/ci/codeql-projects.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 2)
        if not parts or parts[0].startswith("#"):
            continue
        if parts[0] == "build" and len(parts) >= 2:
            build.append(parts[1].rstrip("/"))
        elif parts[0] == "skip" and len(parts) == 3:
            skip.append((parts[1], parts[2]))
        else:
            raise ValueError(f"codeql-projects.txt: can't read {line!r}")
    return build, skip


def all_projects(root):
    found = []
    for path in root.rglob("*.csproj"):
        if not IGNORED_DIRS.intersection(path.relative_to(root).parts):
            found.append(path.relative_to(root).as_posix())
    return sorted(found)


def project_in(root, folder):
    projects = sorted((root / folder).glob("*.csproj"))
    return projects[0].relative_to(root).as_posix() if projects else None


def references(root, project):
    text = (root / project).read_text(encoding="utf-8", errors="replace")
    here = (root / project).parent
    out = []
    for include in REFERENCE.findall(text):
        target = (here / include.replace("\\", "/")).resolve()
        try:
            out.append(target.relative_to(root.resolve()).as_posix())
        except ValueError:
            continue
    return out


def covered(root, build):
    seen, todo, missing = set(), [], []
    for folder in build:
        project = project_in(root, folder)
        if project is None:
            missing.append(folder)
        else:
            todo.append(project)
    while todo:
        project = todo.pop()
        if project in seen or not (root / project).exists():
            continue
        seen.add(project)
        todo.extend(references(root, project))
    return seen, missing


def check(root):
    build, skip = read_lists(root)
    projects = all_projects(root)
    scanned, missing = covered(root, build)
    problems = [f"build {folder}: no .csproj in that folder" for folder in missing]
    for prefix, _ in skip:
        if not any(p.startswith(prefix) for p in projects):
            problems.append(f"skip {prefix}: no .csproj there any more; take the line out")
    for project in projects:
        if project not in scanned and not any(project.startswith(prefix) for prefix, _ in skip):
            problems.append(f"{project} isn't scanned: add its folder to build in tools/ci/codeql-projects.txt, "
                            "or to skip with the reason")
    return problems


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    root = pathlib.Path.cwd()
    if "--root" in argv:
        i = argv.index("--root")
        root = pathlib.Path(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    if argv == ["list"]:
        print("\n".join(read_lists(root)[0]))
        return 0
    if argv == ["check"]:
        problems = check(root)
        for p in problems:
            print(f"::error title=CodeQL projects::{p}", file=sys.stderr)
        if not problems:
            print(f"codeql projects: every .csproj is built for the scan or skipped with a reason")
        return 1 if problems else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
