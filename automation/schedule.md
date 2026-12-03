# Layer six: the schedule

**When:** 6:00 pm Eastern on the second-to-last day of every month.
**Cron:** `0 18 27-30 * *`, time zone `America/New_York`.
**Prompt:** `/ig-content-calendar next-month`

The cron fires on the 27th to the 30th. Step 0 of the skill runs
`python3 scripts/calendar_dates.py gate`, which exits unless the day after tomorrow is the 1st,
so the skill does its work once a month, on the true second-to-last day, February included.
(`tests/test_harness.py` checks this for every month of 2027 and 2028.)

## Option A: Claude scheduled task (recommended)

1. Push this folder to a private GitHub repository.
2. In Claude Code on the web, create a scheduled task on that repository:
   - Schedule: `0 18 27-30 * *`, time zone America/New_York
   - Prompt: `/ig-content-calendar next-month`
   - Model: Claude Sonnet 5.5
3. Connect the Google Drive / Sheets connector to the task, limited to the **Content Calendars** folder.
4. Add the environment variables `IG_USER_ID` and `IG_ACCESS_TOKEN` (an `instagram_basic` token only;
   never `instagram_content_publish`).
5. The run's final reply is the owner message (sheet link, verdict, proposed rules). It arrives as
   the scheduled task's notification. Nothing else is sent.

## Option B: cron on your own computer

```cron
CRON_TZ=America/New_York
0 18 27-30 * * cd /path/to/ig-calendar-harness && claude -p "/ig-content-calendar next-month" --model claude-sonnet-5-5 >> ig-calendar/runs/cron.log 2>&1
```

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
