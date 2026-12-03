# Instagram Content Calendar Agent: Harness

Built from *Content Calendar Design*. On the second-to-last day of each month it plans next month's
Instagram posts for Sunny Day Stays (Myrtle Beach, San Antonio, Dayton), writes them to a new Google
Sheet, has an independent checker verify the sheet, logs the run and sends the owner one message.

Drafting model: **Claude Sonnet 5.5**. Checker model: **Claude Haiku 5.5**.

## Layout, by design layer

| Layer | Files |
|---|---|
| 1. Context (briefing) | `ig-calendar/briefing/` standing-orders.md, business-profile.md, rubric.md, example-calendar.csv, local-events.md, past-topics.csv |
| 2. Tool access (track limits) | `.claude/settings.json` (allow/deny rules), `scripts/fetch_instagram_posts.py` (GET-only Graph API), `allowed-tools` in the skill and checker |
| 3. Output (pit stop) | `.claude/skills/ig-content-calendar/SKILL.md` (steps 0–11), `scripts/calendar_dates.py`, `scripts/validate_calendar.py` |
| 4. Verification (pit wall) | `.claude/agents/ig-calendar-checker.md` (Haiku, fresh context, writes only the Check tab) |
| 5. Memory (debrief) | `ig-calendar/memory/` process-log.md, calibration.md, pending-topics.csv; `scripts/memory_tools.py` |
| 6. Automation (lights out) | `automation/schedule.md` (cron `0 18 27-30 * *` Eastern + gate) |
| Run output | `ig-calendar/runs/<YYYY-MM>/` calendar.csv, drafted.csv, self-scores.md, proposed-rules.md, owner-message.md |

## How the design's rules are enforced

Rules are enforced in code where they can be, and left to the model only where they need judgement.

| Rule | Enforced by |
|---|---|
| Run once, on the true second-to-last day | `calendar_dates.py gate` (tested for every month of 2027–28) |
| Post days, 2 per week, dates and weekdays right | `validate_calendar.py` Q1, Q3 |
| All 8 columns, Status "Planned", valid Format | Q2 (+ Q9) |
| Content types rotate, never 3 in a row | Q4 (strict order reported as a warning) |
| Locations rotate MB → SA → Dayton from last month's final post | Q5, using `memory_tools.py last-run` |
| No repeated topic (in month, past-topics, pending-topics, near-duplicates) | Q6 (fuzzy match ≥ 0.88) |
| Each event used once, ever (not twice in a month, not again in a later month) | Q6 (event names from local-events.md, checked against past and pending topics) |
| Hooks under 10 words | Q7 |
| Event names and dates only from local-events.md, and only `confirmed` events (owner rule) | Q8 |
| No prices, discounts, availability, ratings, street addresses, competitor names | Q9 (scripted part); generic topics and house rules are judged by the model |
| Rubric 8+ with no 0 | drafting self-score (step 7) and the checker's own score (Q10) |
| Events auto-confirmed only from the official site in the Source column, with the year, and logged | `events_tools.py confirm` (domain check, one row, append-only log) |
| Briefing, calibration, past log entries never rewritten (except event status, above) | `settings.json` denies Edit/Write; the log is append-mode only |
| Never post to Instagram | the only Instagram code is a GET on `/media`; instagram.com and Graph API are denied for WebFetch |
| Sheets only in Content Calendars, never shared | skill instructions + share/trash/copy tools denied |

## Setup

1. Fill in the remaining `TODO`s in `ig-calendar/briefing/business-profile.md` (each property's
   sleeps, features and pet rule, house rules, competitors, booking link). The 20 properties and
   their street names are already in.
2. Confirm dates in `local-events.md` for the coming months and change `estimated` to `confirmed`.
3. Seed `past-topics.csv` with the topics already on @sunnydaystays (one row each, `source=instagram`).
4. Replace `example-calendar.csv` with one month you have approved, when you have one (keep its first line).
5. Create the **Content Calendars** folder in Google Drive and connect the Google Drive/Sheets connector.
6. Set `IG_USER_ID` and `IG_ACCESS_TOKEN` (read-only `instagram_basic` token).
7. Scheduling is already set up as a Claude scheduled task; see `automation/schedule.md`.

Try it without waiting for the end of the month: `/ig-content-calendar next-month --force`.

## Tests

```
python3 -m unittest discover -s tests -v
```

31 tests cover the gate, the month math, every scripted checker question, and the memory tools.

## Owner changes to the design

- 2026-12-01: only `confirmed` events are used; estimated events are skipped.
- 2026-12-02: the agent auto-confirms an estimated event when its official site posts the dates.
- 2026-12-03: an event is never repeated, within a month or across months.

## Defaults I chose where the design left a gap

- **Notification:** the run's final reply (and `runs/<YYYY-MM>/owner-message.md`) is the one message to
  the owner; a scheduled task delivers it as its notification. No email connector is used.
- **"2 posts every week":** weeks run Monday to Sunday. A partial week at the start or end of a month
  must contain every Tue/Thu that falls inside the month, so a month has 8 to 10 rows.
- **Content-type rotation across months:** continues from last month's final type, which the process
  log now records alongside the final location.
- **Calibration diff:** each run keeps `drafted.csv`; next month the agent re-reads the sheet,
  diffs it against that file, and proposes one rule per owner change.
- **Moving pending topics into past-topics.csv** is an owner step
  (`memory_tools.py promote-pending`), because the agent may not write to the briefing folder.
- **Example calendar and local events** are starters: the example uses real property nicknames but its
  features and the event dates are illustrative and all events are marked `estimated` until the owner confirms them.
