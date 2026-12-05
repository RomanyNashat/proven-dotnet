# While it's happening: one person keeps the incident

Read this when production is failing now: a severity is set, people are waiting for news, and several
people have ideas. The developer leads or helps; Claude keeps the record and the clock. Nothing is sent to
anyone: updates are drafts the developer reads and sends.

## The record

`scripts/incident.py` keeps one folder per incident, outside the repo (`~/incidents/2026-12-05-bookings/`):
`incident.json` for the state and `events.csv` (`time,what,source`) for the timeline. That file is what a
postmortem reads beside the log exports, so nothing has to be remembered afterwards.

```bash
python incident.py start  --dir ~/incidents/2026-12-05-bookings --severity 1 --summary "Bookings fail with 500" --tz +03:00
python incident.py note   --dir ... "Release 4.2 deployed" --source "deploy history" --at 2026-12-05T20:55:00+03:00
python incident.py try    --dir ... "Database pool exhausted" --predicts "pool at 100/100 on the APM chart"
python incident.py result --dir ... H1 ruled-out --evidence "pool at 12/100 on the APM chart, 21:00-21:20"
python incident.py status --dir ...
python incident.py update --dir ... --impact "about 40 bookings failed"
python incident.py close  --dir ... --fix "Port set back; pods restarted"
```

Times are stored in UTC and shown in the team's zone, given as a fixed offset (`--tz +03:00`), so it runs
on a machine without tzdata. Runs of nine or more digits and emails are masked before they are written:
the timeline gets shared. Still, paste only what §1 allows.

## The rules it keeps

- **Severity sets the update cadence:** 1 every 30 minutes, 2 every 60, 3 every 120, 4 none (`--every`
  overrides; a team's rules name who gets them). `status` says when the next one is due and when it's late.
- **Each hypothesis says what it predicts:** "if this is the cause, the pool shows 100/100". One that
  predicts nothing can't be ruled in or out; `try` refuses it.
- **One hypothesis at a time, boxed to 15 minutes.** `try` names it; `result` closes it as confirmed or
  ruled out, always with its evidence (a log line and its time, a chart, a commit). Past its box, `status`
  says so: rule it in or out with what you have, or write down why it gets more time. Two ideas chased at
  once usually means neither is ruled out.
- **What isn't in a log goes in as a note:** a deploy, an alert, a config change, what someone tried and
  when, who was asked for what (§6). Something learned late takes `--at` with when it happened; the file
  stays in time order. The postmortem's timeline has them only if they're here.
- **The update draft** says the severity, the impact, the cause if found, what is being checked, what was
  ruled out and when the next update comes. The developer sends it, in the team's channel.
- **Close needs the fix,** and every hypothesis with a result. Then the 5 whys (`problem-analysis`) and
  the postmortem start from `events.csv`.

Hand the folder to whoever takes over (a shift change, a second developer): `status` tells them where
things stand in ten lines.
