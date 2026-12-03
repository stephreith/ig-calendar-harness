#!/usr/bin/env python3
"""Date math for the IG content calendar (skill step 1 and the layer-six gate).

Usage:
  python3 scripts/calendar_dates.py gate      [--today YYYY-MM-DD]
  python3 scripts/calendar_dates.py next-month [--today YYYY-MM-DD] [--post-days Tue,Thu]

`gate` exits 0 only on the true second-to-last day of the month (the day after
tomorrow is the 1st), in US Eastern time. Any other day it exits 3, so the
scheduled task (cron 0 18 27-30 * *) runs exactly once a month.

`next-month` prints JSON: the month to plan, its first and last date, the post
days in it, and the Mon-Sun weeks with their post dates.
"""
from __future__ import annotations

import argparse
import calendar
import json
import sys
from datetime import date, datetime, timedelta

try:
    from zoneinfo import ZoneInfo
    EASTERN = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover - zoneinfo missing
    EASTERN = None

WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
DEFAULT_POST_DAYS = "Tue,Thu"


def today_eastern() -> date:
    if EASTERN is None:
        return date.today()
    return datetime.now(EASTERN).date()


def parse_post_days(spec: str) -> list[int]:
    days = []
    for part in spec.split(","):
        key = part.strip().lower()[:3]
        if key not in WEEKDAYS:
            raise ValueError(f"unknown weekday {part!r}")
        days.append(WEEKDAYS[key])
    return sorted(set(days))


def is_second_to_last_day(d: date) -> bool:
    return (d + timedelta(days=2)).day == 1


def next_month_of(d: date) -> tuple[int, int]:
    return (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)


def format_date(d: date) -> str:
    """The sheet's Date format, e.g. 'Tue, Mar 2, 2027'."""
    return f"{d.strftime('%a')}, {d.strftime('%b')} {d.day}, {d.year}"


def plan_month(year: int, month: int, post_days: list[int]) -> dict:
    last_day = calendar.monthrange(year, month)[1]
    first, last = date(year, month, 1), date(year, month, last_day)
    posts = [first + timedelta(days=i) for i in range(last_day)
             if (first + timedelta(days=i)).weekday() in post_days]
    weeks: dict[str, list[str]] = {}
    for p in posts:
        monday = p - timedelta(days=p.weekday())
        weeks.setdefault(monday.isoformat(), []).append(p.isoformat())
    return {
        "month_name": f"{calendar.month_name[month]} {year}",
        "sheet_name": f"Sunny Day Stays Instagram Calendar – {calendar.month_name[month]} {year}",
        "first_date": first.isoformat(),
        "last_date": last.isoformat(),
        "post_days": [calendar.day_abbr[d] for d in post_days],
        "post_count": len(posts),
        "posts": [{"day": p.day, "date": format_date(p), "iso": p.isoformat()} for p in posts],
        "weeks": [{"week_of": k, "posts": v} for k, v in weeks.items()],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["gate", "next-month"])
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD), for testing or a manual rerun")
    ap.add_argument("--post-days", default=DEFAULT_POST_DAYS)
    ap.add_argument("--force", action="store_true", help="gate: pass even if today is not the second-to-last day")
    args = ap.parse_args(argv)

    today = date.fromisoformat(args.today) if args.today else today_eastern()

    if args.command == "gate":
        if args.force or is_second_to_last_day(today):
            print(json.dumps({"run": True, "today": today.isoformat()}))
            return 0
        print(json.dumps({"run": False, "today": today.isoformat(),
                          "reason": "not the second-to-last day of the month"}))
        return 3

    year, month = next_month_of(today)
    print(json.dumps(plan_month(year, month, parse_post_days(args.post_days)), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
