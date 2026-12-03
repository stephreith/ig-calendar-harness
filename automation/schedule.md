# Layer six: the schedule

**When:** 6:00 pm Eastern on the second-to-last day of every month.
**Cron:** `0 18 27-30 * *`, time zone `America/New_York`.
**Prompt:** `/ig-content-calendar next-month`

The cron fires on the 27th to the 30th. Step 0 of the skill runs
`python3 scripts/calendar_dates.py gate`, which exits unless the day after tomorrow is the 1st,
so the skill does its work once a month, on the true second-to-last day, February included.
(`tests/test_harness.py` checks this for every month of 2027 and 2028.)

## How it is set up: a Claude scheduled task

This is the live setup (created 2026-12-02).

- **Scheduled task:** "Sunny Day Stays Instagram calendar (monthly)" in the Claude project
  "Final Project Harness - Automate Blog Posts".
- **Schedule:** `0 18 27-30 * *`, time zone America/New_York.
- **Each run:** starts a new thread in the project. It attaches and clones this repository
  (stephreith/ig-calendar-harness), runs the gate, then follows `/ig-content-calendar next-month`.
  Drafting uses Claude Sonnet 5.5 and the checker uses Claude Haiku 5.5.
- **Google Drive:** the run uses the project's Google Drive connector. It uploads the calendar as a two-tab
  workbook ("Calendar" and "Check") into the **Content Calendars** folder, where Drive converts it to a
  Google Sheet. Keep Google Drive connected to the project.
- **Instagram (optional):** to check published posts for repeats, add `IG_USER_ID` and `IG_ACCESS_TOKEN`
  (an `instagram_basic` token only, never `instagram_content_publish`) to the project's environment.
  Without them the run skips that check and says so.
- **Memory:** the run commits `ig-calendar/runs/`, `ig-calendar/memory/` and any auto-confirmed events
  back to `main`.
- **Owner message:** the run's final reply is the one message to the owner. It includes the sheet link, the
  verdict, auto-confirmed events and proposed rules. It arrives as a push notification.

To pause or change it, open the scheduled task in Claude, or ask in the project.

## Manual runs

- Plan next month now, whatever the date: `/ig-content-calendar next-month --force`
- Rehearse a past or future date: `/ig-content-calendar next-month --today 2027-02-27`

## What the owner still does, every time

- [ ] Read the calendar and change any topic or hook that doesn't feel right
- [ ] Glance at the events the agent auto-confirmed (listed in its message)
- [ ] Approve, edit or reject the proposed calibration rules (approved ones go in memory/calibration.md, dated)
- [ ] Run `python3 scripts/memory_tools.py promote-pending --month YYYY-MM` to move the month's topics into past-topics.csv
- [ ] Choose or take the photos and videos for each post
- [ ] Write the full caption and publish on Instagram; the agent never posts
