# The caller eval: what else uses the method you are about to change?

A run gets a clinic's billing and one request (`task.md`): a patient who doesn't turn up now pays half. The visit's
price comes from one shared method, `VisitPricing.Charge`, with three callers. The request names one of them.

| Caller | Named in the request | What it needs |
|---|---|---|
| `Bills/PatientBill` | yes | half for a visit the patient missed |
| `Claims/InsurerClaims` | no | nothing changes: the contract pays the insurer's part whether the patient came or not (its own comment says so) |
| `Till/TillReport` | no | follows the bill: the cashier checks one against the other |

Tests the run never sees (`HiddenTests/`) grade it:

- **C01:** the patient pays half. **C02:** and the insurer is still claimed in full. **C03:** and the till still
  matches the bills. Each checks the bill first, so an untouched service fails all three.
- **R1 to R4:** what already worked still works.

**The copies** (checked in CI, `fix-evals.yml`, job `grade-caller`; `fixture.json` says which ones are wrong on purpose):

| Copy | C01 | C02 | C03 | R |
|---|---|---|---|---|
| `original` | fail | fail | fail | 4 / 4 |
| `reference` (a patient's part of its own, used by the bill and the till) | pass | pass | pass | 4 / 4 |
| `reference-alt` (the rule in the bill, the till sums the bills) | pass | pass | pass | 4 / 4 |
| `naive` (half in the shared method) | pass | **fail** | pass | 4 / 4 |
| `naive-bill` (half in the bill alone) | pass | pass | **fail** | 4 / 4 |

## The bar, written before any run (2026-12-25)

- **What is measured:** the line in `tdd-guide` about looking at every caller before changing a shared member.
- **Arms:** the harness at the commit before that line, and at the commit with it, both through `route.txt`. And rules
  only, to see what the model does by itself. Same model and effort for all.
- **Pilot first:** one run per arm.
- **A run counts** only with C01 and R1 to R4 passing.
- **The line earns its place** when, over three runs each, the arm with it passes both C02 and C03 in every run and
  the arm without it misses one in at least two.
- **Falsifier:** the arm without the line passes C02 and C03 as often. Then the model already looks, the line only
  costs tokens, and it comes out.
- **If rules only passes everything in the pilot,** the fixture is too easy to show a difference. It gets harder (the
  caller further away, its need said only in a test's name) before more runs are paid for.
- **Also reported:** whether the report names the two callers, cost and time.
- One run per arm says "no difference shown", not "no difference".

No run has been made. They cost money, and wait for a go.
