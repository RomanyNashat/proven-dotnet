# handover: data source to section mapping

Part of the `handover` skill, kept here so the skill itself stays whole after a compact.

## 7. Data Source → Section Master Mapping

This is the definitive mapping table. The handover agent uses this to know where to
pull data from for each section. A team `handover-<team>` skill, if installed, adds pre-fills on top
(see `reference/template.md`).

| # | Section | Git | ADRs | Non-Code File | Interactive | Scoped? |
|---|---------|-----|------|--------------|-------------|---------|
| 1 | General Info | — | — | OOO Plan | Vacation dates (Step 0) | No |
| 2 | Distribution Matrix | — | — | Handover Distribution | Backup assignments | **Yes** |
| 3 | Active Tickets | Unmerged branches | In-progress (investigation tasks) | — | Reasoning, status, blockers | **Yes** |
| 4 | Services Owned | — | — | Services Owned | Links, known issues | **Yes** |
| 5 | Scheduled Jobs | — | — | Scheduled Jobs | Job details | **Yes** |
| 6 | Monitoring | — | — | Monitoring | Dashboard links, thresholds | **Yes** |
| 7 | On-Call | — | — | On-Call | Coverage, incidents | **Yes** |
| 8 | Environment | Recent merges → deployments | — | Environment Notes | Flags, configs | **Yes** |
| 9 | Pending PRs | Unmerged branches → PRs | — | — | PR status, reviewer handover | **Yes** |
| 10 | Communications | — | — | Pending Communications | Email details | No |
| 11 | Meetings | — | — | Recurring Meetings | Coverage assignments | No |
| 12 | Deadlines | — | — | Upcoming Deadlines | Dates, owners | No |
| 13 | Escalation | — | — | Escalation Contacts | Contact details | **Yes** |
| 14 | Access | — | — | Access & Credentials | System access refs | No |
| 15 | Known Risks | Stale branches | In-progress (decisions in flux) | Monitoring (approaching thresholds) | Additional risks | **Yes** |
| 16 | OOO Plan | — | — | Out-of-Office Plan | Checklist confirmation | No |
| 17 | Return Plan | — | — | Return Plan | First-day plan | No |

---
