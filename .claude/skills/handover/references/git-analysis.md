# handover: git analysis

Part of the `handover` skill, kept here so the skill itself stays whole after a compact.

## 1. Git Analysis Procedures

### 1.1 Branch Discovery

```bash
# Detect default branch (master or main)
DEFAULT_BRANCH=$(git symbolic-ref refs/remotes/origin/HEAD 2>/dev/null | sed 's@^refs/remotes/origin/@@')
if [ -z "$DEFAULT_BRANCH" ]; then
  DEFAULT_BRANCH=$(git branch -l main master 2>/dev/null | head -1 | tr -d '* ')
fi

# All unmerged local branches
git branch --no-merged "$DEFAULT_BRANCH" --format='%(refname:short)|%(committerdate:short)|%(authorname)'

# All unmerged remote branches (catches branches not checked out locally)
git branch -r --no-merged "origin/$DEFAULT_BRANCH" --format='%(refname:short)|%(committerdate:short)|%(authorname)' | grep -v HEAD

# Recently merged branches (within lookback window — default 2 weeks)
# Portable: GNU (Linux), BSD (macOS), then git itself (works everywhere incl. Windows)
LOOKBACK_DATE=$(date -d '14 days ago' '+%Y-%m-%d' 2>/dev/null \
  || date -v-14d '+%Y-%m-%d' 2>/dev/null \
  || git log -1 --since='14 days ago' --format=%cd --date=short 2>/dev/null)
# Simpler still — prefer git's own relative dates and skip date(1) entirely:
#   git log --since='14 days ago' ...  (git parses this on every platform)
git branch --merged "$DEFAULT_BRANCH" --sort=-committerdate --format='%(refname:short)|%(committerdate:short)|%(authorname)' | head -20
```

### 1.1b The work journal — read this FIRST

Before mining git, read **`.claude/journal.md`** in the repo (and `.claude/.journal-raw.md` only if the
journal is thin). Git tells you *what changed*; the journal tells you **why**, what was tried and
rejected, and what is still open — which is most of what a handover actually needs and is exactly what
git cannot show.

Use it to pre-fill the sections that normally require interviewing the developer:
- **Decisions and rationale** → journal entries already record the why.
- **What was tried and abandoned** → the rejected options, so the next person doesn't redo them.
- **Known issues / open items** → the "Open" lines.
- **Gotchas** → errors hit and how they were resolved.

Then use the interactive enrichment step (Step 4) only for the **gaps the journal doesn't cover**,
rather than asking about everything. If there is no journal, say so and fall back to the full
interactive pass.

**Treat git as the correction layer:** where the journal and the repo disagree, the repo is what
happened. Note the conflict rather than silently trusting either.

### 1.2 Branch Analysis (per branch)

For each unmerged branch, run:

```bash
BRANCH="feature/some-branch"

# Commit log with structured output
git log "$DEFAULT_BRANCH".."$BRANCH" --oneline --format="%H|%an|%ae|%ad|%s" --date=short

# Diff stats (files changed, insertions, deletions)
git diff --stat "$DEFAULT_BRANCH".."$BRANCH"

# File names changed (for understanding scope)
git diff --name-only "$DEFAULT_BRANCH".."$BRANCH"

# Last commit date (for staleness detection)
git log -1 --format="%ad" --date=short "$BRANCH"

# All unique authors on this branch
git log "$DEFAULT_BRANCH".."$BRANCH" --format="%an <%ae>" | sort -u
```

### 1.3 Interpreting Git Data

**Branch name → ticket/purpose mapping:**
- `feature/<ticket>-<description>` → extract ticket ID and description
- `fix/<ticket>-<description>` → bug fix, extract ticket ID
- `hotfix/<description>` → urgent production fix
- `release/<version>` → release preparation
- Other patterns → infer from commit messages

**Staleness classification:**
- Last commit < 3 days ago → active
- Last commit 3–14 days ago → potentially paused (ask developer)
- Last commit > 14 days ago → stale (flag and ask developer)

**Multi-author detection:**
- If more than one unique author appears in the branch's commits, flag it
- Generate a colleague context-request message (see §5.3)

**Commit message → summary:**
- Group related commits by area (same files, same prefix)
- Synthesize into 1–3 sentence human-readable summary
- Use the conventional commit type to categorize: feat = new capability, fix = bug fix, refactor = restructuring, etc.

### 1.4 Recently Merged Branches

For merged branches within the lookback window:
```bash
# Get merge commit info
git log --merges --oneline --since="$LOOKBACK_DATE" "$DEFAULT_BRANCH"
```
These populate the "recently completed work" context in the handover. They show
the covering person what was recently shipped and might need monitoring.

---
