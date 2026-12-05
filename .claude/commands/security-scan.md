---
name: security-scan
description: "Security audit against the OWASP Top 10, optionally with healthcare compliance (HIPAA, PDPL)."
allowed-tools: Read, Grep, Glob, Agent, Write, Bash(dotnet list package *), Bash(python *config_scan.py *), Bash(python3 *config_scan.py *), Bash(python *scan_record.py *), Bash(python3 *scan_record.py *)
---

## Security Scan

A scan keeps a record in `.claude/security/<date>/` (add `.claude/security/` to `.git/info/exclude`):
what it found, what disproved the rest, and what it looked at, so "no findings" is only ever said of what
was checked, and the next scan starts where this one stopped. `owasp-aspnetcore`, §9, has the record's
shape; `scripts/scan_record.py` checks it.

0. **Start from the last scan.** If `.claude/security/` holds one, `python
   ~/.claude/skills/owasp-aspnetcore/scripts/scan_record.py carry <last> <new>`: untouched checked units and
   findings are carried, units on changed files become `recheck`, and findings on changed files or still
   open go to `to-verify.json`. Otherwise start a new folder.

1. **Map what will be looked at.** The surfaces in scope (the diff's, or the whole service's): each
   endpoint, consumer, job, the configuration and the packages, each with its files, crossed with the
   categories that apply to it. These are the units in `coverage.json`, `not-checked` until a reviewer
   checks them. A unit nobody gets to stays `not-checked`, with the reason.

Steps 2 to 4 don't depend on each other: start the agents in one message, so they run at once, and run the
package scan while they work.

2. **security-reviewer agent** (always), given the units:
   - OWASP Top 10:2025 checklist against all changed/new code
   - Authentication and authorization validation
   - PII exposure detection in logs, errors, and API responses
   - Cryptographic implementation review
   - Reference `skills/owasp-aspnetcore/`, `skills/auth-patterns/`, `skills/encryption-patterns/`
   - Returns each candidate in the finding gate's shape (who, input, guard, crossed, harm, where) and each
     unit as checked with its evidence or not checked with the reason.

3. **compliance-auditor agent** (only if healthcare module is active):
   - HIPAA Technical Safeguards (§164.312) compliance
   - Saudi PDPL/SDAIA data residency and consent verification
   - PHI audit trail completeness
   - Reference `skills/healthcare-compliance/`

4. **NuGet vulnerability scan** (here, not in an agent: the reviewers can't run commands):
   ```bash
   dotnet list package --vulnerable --include-transitive
   ```
   Each hit is a confirmed `packages` finding (zero-vulns).

5. **The repo's Claude config** (here too, always; `/security-scan config` runs only this step):
   ```bash
   python ~/.claude/skills/owasp-aspnetcore/scripts/config_scan.py --repo .
   ```
   Hooks that download or run encoded code, allow rules that let any command through, an MCP server
   unpinned or with a token in the file, hidden characters or orders to the model in `CLAUDE.md` and the
   `.claude/` files (`owasp-aspnetcore`, section 6). Each high one goes first in the report, with its file
   and line; the fix for an approval in `settings.local.json` is the developer's (remove the rule).

6. **Try to disprove each candidate.** One fresh security-reviewer per candidate (and per entry in
   `to-verify.json`), told only the claim and asked to break it: what in the code, the configuration or a
   test stops it. It returns `confirmed` with what it saw and a severity, `rejected` with what disproved it
   (file:line), or `needs-check` with the one fact the code can't show (a gateway rule, a production
   setting). A reviewer never verifies its own finding.

7. **Write and check the record,** then report from it:
   ```bash
   python ~/.claude/skills/owasp-aspnetcore/scripts/scan_record.py check .claude/security/<date> --repo .
   python ~/.claude/skills/owasp-aspnetcore/scripts/scan_record.py report .claude/security/<date>
   ```
   Fix what `check` names before reporting. The report leads with confirmed findings, worst first, each
   with its .NET remediation; then what needs checking and who can settle it; then what was rejected; then
   what wasn't checked.
