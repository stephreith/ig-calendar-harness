#!/usr/bin/env python3
"""Deterministic checks for a month's calendar (checker questions 1-9).

The drafting agent runs this on its own CSV before creating the sheet, and the
checker runs it on the rows it reads back from the sheet. Question 10 (rubric
score) and the judgement parts of question 9 stay with the model; this script
reports them as "model".

Usage:
  python3 scripts/validate_calendar.py --month 2027-03 --calendar ig-calendar/runs/2027-03/calendar.csv
  ... | python3 scripts/validate_calendar.py --month 2027-03 --calendar -     (CSV on stdin)

Options:
  --last-location   Location of last month's final post (from the process log)
  --last-type       Content type of last month's final post (from the process log)
  --briefing        Briefing folder (default ig-calendar/briefing)
  --memory          Memory folder (default ig-calendar/memory); its pending-topics.csv counts as used
  --post-days       Post days (default Tue,Thu)

Exit code 0 when every scripted check passes, 1 otherwise. Output is JSON.
Row numbers are sheet row numbers: the header is row 1, the first post row 2.
"""
from __future__ import annotations

import argparse
import calendar
import csv
import io
import json
import re
import sys
from datetime import date, datetime
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from calendar_dates import format_date, parse_post_days, plan_month  # noqa: E402

COLUMNS = ["Day", "Date", "Content Type", "Location", "Topic", "Hook", "Format", "Status"]
CONTENT_TYPES = ["Educational", "Story", "Proof", "Engagement", "Behind-the-scenes"]
LOCATIONS = ["Myrtle Beach", "San Antonio", "Dayton"]
FORMATS = ["Reel", "Carousel", "Single image", "Story"]
DUPLICATE_RATIO = 0.88  # topics this similar count as a repeat

MONTH_WORDS = ("jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|"
               "june|july|august|september|october|november|december")
DATE_IN_TEXT = re.compile(rf"\b({MONTH_WORDS})\.?\s+(\d{{1,2}})(?:\s*[-–]\s*(\d{{1,2}}))?\b", re.I)
NUMERIC_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})\b")
INVENTED_FACTS = [
    (re.compile(r"\$\s?\d"), "states a price"),
    (re.compile(r"\b\d+\s?%\s?off\b|\bdiscount|\bpromo code|\bcoupon|\bsale\b", re.I), "offers a discount"),
    (re.compile(r"\b(only \d+|last|few) (nights?|dates?|units?|spots?) (left|available)\b|\bsold out\b|\bvacanc", re.I),
     "states availability"),
    (re.compile(r"\b\d(\.\d)?[- ]?star|\brated\b|\b\d+ reviews?\b|\bsuperhost\b", re.I), "states a rating or review"),
]
STREET_ADDRESS = re.compile(
    r"\b\d{2,6}\s+(?:[NSEW]\.?\s+)?[A-Z][\w.]*(?:\s+[A-Z][\w.]*)*\s+"
    r"(st|street|ave|avenue|blvd|boulevard|rd|road|dr|drive|ln|lane|ct|court|way|hwy|highway|pkwy|parkway)\b",
    re.I)
POSTING_WORDS = re.compile(r"\b(auto-?post|schedule(d)? to instagram|publish(ed)? to instagram)\b", re.I)


# ---------------------------------------------------------------- briefing parsing

def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", text.lower())).strip()


def hook_words(hook: str) -> int:
    return len([w for w in hook.split() if re.search(r"[A-Za-z0-9]", w)])


def load_past_topics(path: Path) -> list[str]:
    if not path.exists():
        return []
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    rows = list(csv.DictReader(lines))
    return [r.get("topic", "").strip() for r in rows if r.get("topic", "").strip()]


def load_pending_topics(path: Path, exclude_month: str = "") -> list[str]:
    """Topics from memory/pending-topics.csv: planned in earlier runs but not yet promoted to
    past-topics.csv. They count as used. Rows for the month being planned are left out, so a
    rerun of the same month is not checked against itself."""
    if not path.exists():
        return []
    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    return [r.get("topic", "").strip() for r in rows
            if r.get("topic", "").strip() and r.get("month", "").strip() != exclude_month]


def load_events(path: Path) -> list[dict]:
    """Rows of the markdown table in local-events.md."""
    events = []
    if not path.exists():
        return events
    header = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            header = None if not line.strip() else header
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if set("".join(cells)) <= set("-: "):
            continue
        if header is None:
            header = [c.lower() for c in cells]
            continue
        row = dict(zip(header, cells))
        if row.get("event"):
            events.append(row)
    return events


def load_profile_lists(path: Path) -> dict[str, list[str]]:
    """Bullet lists under '## Never publish' and '## Competitors' in business-profile.md."""
    out = {"never_publish": [], "competitors": []}
    if not path.exists():
        return out
    section = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            title = line.lstrip("#").strip().lower()
            section = ("never_publish" if title.startswith("never publish")
                       else "competitors" if title.startswith("competitors") else None)
            continue
        m = re.match(r"\s*[-*]\s+(.+)", line)
        if section and m:
            value = m.group(1).strip().strip("`")
            if value and not value.lower().startswith("todo"):
                out[section].append(value)
    return out


def parse_sheet_date(text: str) -> date | None:
    for fmt in ("%a, %b %d, %Y", "%Y-%m-%d", "%b %d, %Y", "%a, %B %d, %Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def read_rows(source: str) -> list[dict]:
    text = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for r in reader:
        clean = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        if any(clean.values()):
            rows.append(clean)
    return rows


# ---------------------------------------------------------------- the checks

def check(rows, year, month, post_days, past_topics, events, profile, last_location, last_type,
          pending_topics=None):
    q = {f"q{i}": [] for i in range(1, 11)}
    warnings = []
    plan = plan_month(year, month, post_days)
    expected_iso = [p["iso"] for p in plan["posts"]]

    def fail(key, idx, reason):
        q[key].append({"row": None if idx is None else idx + 2, "reason": reason})

    # Q2: every column filled, Status Planned, Format/type/location from the allowed lists
    for i, r in enumerate(rows):
        missing = [c for c in COLUMNS if not r.get(c)]
        if missing:
            fail("q2", i, f"empty column(s): {', '.join(missing)}")
        if r.get("Status") != "Planned":
            fail("q2", i, f"Status is {r.get('Status')!r}, must be 'Planned'")
            fail("q9", i, "never list: Status set to something other than 'Planned'")
        if r.get("Format") and r["Format"] not in FORMATS:
            fail("q2", i, f"Format {r['Format']!r} is not one of {FORMATS}")

    # Q3: dates in month, weekday right, Day matches, in order
    parsed = []
    for i, r in enumerate(rows):
        d = parse_sheet_date(r.get("Date", ""))
        parsed.append(d)
        if d is None:
            fail("q3", i, f"cannot read Date {r.get('Date')!r} (expected like 'Tue, Mar 2, 2027')")
            continue
        if (d.year, d.month) != (year, month):
            fail("q3", i, f"{d.isoformat()} is not in {calendar.month_name[month]} {year}")
        if r.get("Date") != format_date(d) and r.get("Date", "")[:3].lower() != d.strftime("%a").lower():
            fail("q3", i, f"weekday in {r.get('Date')!r} is wrong; {d.isoformat()} is a {d.strftime('%A')}")
        if r.get("Day") and r["Day"] != str(d.day):
            fail("q3", i, f"Day {r['Day']!r} does not match date {d.day}")
    known = [d for d in parsed if d]
    for i in range(1, len(parsed)):
        if parsed[i] and parsed[i - 1] and parsed[i] <= parsed[i - 1]:
            fail("q3", i, "date is not after the previous row's date")

    # Q1: exactly the set post days, 2 per full week
    got_iso = [d.isoformat() for d in known]
    for i, d in enumerate(parsed):
        if d and d.weekday() not in post_days:
            fail("q1", i, f"{d.strftime('%A')} is not a set post day")
    for iso in expected_iso:
        n = got_iso.count(iso)
        if n == 0:
            fail("q1", None, f"no post on {iso}")
        elif n > 1:
            fail("q1", None, f"{n} posts on {iso}")
    for wk in plan["weeks"]:
        have = [iso for iso in got_iso if iso in wk["posts"]]
        if len(have) != len(wk["posts"]):
            fail("q1", None, f"week of {wk['week_of']} has {len(have)} posts, expected {len(wk['posts'])}")

    # Q4: content types valid, rotating, never more than twice in a row
    types = [r.get("Content Type", "") for r in rows]
    for i, t in enumerate(types):
        if t not in CONTENT_TYPES:
            fail("q4", i, f"content type {t!r} is not one of {CONTENT_TYPES}")
    for i in range(2, len(types)):
        if types[i] == types[i - 1] == types[i - 2]:
            fail("q4", i, f"{types[i]} used 3 times in a row")
    start = (CONTENT_TYPES.index(last_type) + 1) % 5 if last_type in CONTENT_TYPES else None
    if start is None and types and types[0] in CONTENT_TYPES:
        start = CONTENT_TYPES.index(types[0])
    if start is not None:
        for i, t in enumerate(types):
            want = CONTENT_TYPES[(start + i) % 5]
            if t in CONTENT_TYPES and t != want:
                warnings.append({"question": "q4", "row": i + 2,
                                 "reason": f"rotation order expects {want}, found {t}"})

    # Q5: locations valid and rotating, across the month boundary too
    locs = [r.get("Location", "") for r in rows]
    for i, loc in enumerate(locs):
        if loc not in LOCATIONS:
            fail("q5", i, f"location {loc!r} is not one of {LOCATIONS}")
    chain = ([last_location] if last_location else []) + locs
    offset = 1 if last_location else 0
    for j in range(1, len(chain)):
        if chain[j] == chain[j - 1]:
            where = "last month's final post" if j == 1 and last_location else "the previous post"
            fail("q5", j - offset, f"{chain[j]} right after {where}")
    lstart = (LOCATIONS.index(last_location) + 1) % 3 if last_location in LOCATIONS else 0
    for i, loc in enumerate(locs):
        want = LOCATIONS[(lstart + i) % 3]
        if loc in LOCATIONS and loc != want:
            fail("q5", i, f"rotation expects {want}, found {loc}")

    # Q6: topics new within the sheet and against past-topics.csv and pending-topics.csv
    used_topics = list(past_topics) + list(pending_topics or [])
    past = [(t, norm(t)) for t in used_topics]
    seen: list[tuple[int, str]] = []
    for i, r in enumerate(rows):
        topic = norm(r.get("Topic", ""))
        if not topic:
            continue
        for t, pn in past:
            if topic == pn or SequenceMatcher(None, topic, pn).ratio() >= DUPLICATE_RATIO:
                fail("q6", i, f"repeats past topic: {t!r}")
                break
        for j, other in seen:
            if topic == other or SequenceMatcher(None, topic, other).ratio() >= DUPLICATE_RATIO:
                fail("q6", i, f"repeats the topic in row {j + 2}")
                break
        seen.append((i, topic))

    # Q6 (events): an event from local-events.md is used once, ever. Not twice in this month, and
    # not if an earlier month's topic (past-topics.csv or pending-topics.csv) already used it.
    event_names = sorted({e["event"] for e in events})
    used_before = {name: t for t in used_topics for name in event_names if event_mentioned(name, t)}
    first_row: dict[str, int] = {}
    for i, r in enumerate(rows):
        text = f"{r.get('Topic', '')} {r.get('Hook', '')}"
        for name in event_names:
            if not event_mentioned(name, text):
                continue
            if name in used_before:
                fail("q6", i, f"event {name!r} was already used in an earlier month: {used_before[name]!r}")
            if name in first_row:
                fail("q6", i, f"event {name!r} is already used in row {first_row[name] + 2}")
            else:
                first_row[name] = i

    # Q7: hooks under 10 words
    for i, r in enumerate(rows):
        n = hook_words(r.get("Hook", ""))
        if n >= 10:
            fail("q7", i, f"hook has {n} words; it must be under 10")

    # Q8: events and dates match local-events.md, or carry (verify)
    month_events = [e for e in events if month_matches(e.get("month", ""), year, month)]
    for i, r in enumerate(rows):
        text = f"{r.get('Topic', '')} {r.get('Hook', '')}"
        has_verify = "(verify)" in r.get("Topic", "").lower()
        for name in sorted({e["event"] for e in events if event_mentioned(e["event"], text)}):
            this_month = [e for e in month_events if e["event"] == name]
            if not this_month:
                fail("q8", i, f"mentions {name!r}, which local-events.md does not list for this month")
            elif not any(e.get("status", "").lower().startswith("conf") for e in this_month):
                fail("q8", i, f"{name!r} is not confirmed in local-events.md; only confirmed events may be used")
        for m in list(DATE_IN_TEXT.finditer(text)) + list(NUMERIC_DATE.finditer(text)):
            confirmed = [e for e in month_events if e.get("status", "").lower().startswith("conf")]
            if not date_listed(m.group(0), confirmed):
                fail("q8", i, f"date {m.group(0)!r} is not in local-events.md for this month")

    # Q9: the scripted part of the never list
    banned = [s for s in profile["never_publish"]]
    for i, r in enumerate(rows):
        public = " ".join(r.get(c, "") for c in ("Topic", "Hook"))
        for pattern, label in INVENTED_FACTS:
            if pattern.search(public):
                fail("q9", i, f"never list: {label}")
        if STREET_ADDRESS.search(public):
            fail("q9", i, "never list: looks like a street address")
        for s in banned:
            if s.lower() in public.lower():
                fail("q9", i, f"never list: contains {s!r} (listed under 'Never publish')")
        for c in profile["competitors"]:
            if re.search(rf"\b{re.escape(c)}\b", public, re.I):
                fail("q9", i, f"never list: names competitor {c!r}")
        if POSTING_WORDS.search(public):
            fail("q9", i, "never list: talks about posting or scheduling to Instagram")

    results = {}
    for key, fails in q.items():
        if key == "q10":
            results[key] = {"status": "model", "note": "rubric scoring is done by the model, not this script"}
        elif key == "q9":
            results[key] = {"status": "fail" if fails else "pass-scripted", "failures": fails,
                            "note": "the model still checks generic topics, house rules and competitor criticism"}
        else:
            results[key] = {"status": "fail" if fails else "pass", "failures": fails}
    ok = all(v["status"] != "fail" for v in results.values())
    return {"month": f"{year}-{month:02d}", "rows": len(rows), "expected_rows": len(expected_iso),
            "scripted_checks": "pass" if ok else "fail", "questions": results, "warnings": warnings,
            "final_location": locs[-1] if locs else None, "final_content_type": types[-1] if types else None}


def month_matches(cell: str, year: int, month: int) -> bool:
    cell = cell.strip().lower()
    name = calendar.month_name[month].lower()
    return cell in (name, name[:3], f"{year}-{month:02d}", f"{name} {year}")


def event_mentioned(event: str, text: str) -> bool:
    core = re.sub(r"\(.*?\)", "", event).strip()
    return bool(core) and norm(core) in norm(text)


def date_listed(found: str, month_events: list[dict]) -> bool:
    nums = re.findall(r"\d{1,2}", found)
    for e in month_events:
        listed = re.findall(r"\d{1,2}", e.get("dates", ""))
        if nums and all(n in listed for n in nums):
            return True
    return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--month", required=True, help="month planned, YYYY-MM")
    ap.add_argument("--calendar", required=True, help="CSV path, or - for stdin")
    ap.add_argument("--briefing", default="ig-calendar/briefing")
    ap.add_argument("--memory", default="ig-calendar/memory")
    ap.add_argument("--last-location", default="")
    ap.add_argument("--last-type", default="")
    ap.add_argument("--post-days", default="Tue,Thu")
    args = ap.parse_args(argv)

    year, month = map(int, args.month.split("-"))
    b = Path(args.briefing)
    rows = read_rows(args.calendar)
    if rows and set(COLUMNS) - set(rows[0]):
        print(json.dumps({"error": f"missing columns: {sorted(set(COLUMNS) - set(rows[0]))}",
                          "expected": COLUMNS}))
        return 2
    report = check(rows, year, month, parse_post_days(args.post_days),
                   load_past_topics(b / "past-topics.csv"), load_events(b / "local-events.md"),
                   load_profile_lists(b / "business-profile.md"),
                   args.last_location.strip(), args.last_type.strip(),
                   pending_topics=load_pending_topics(Path(args.memory) / "pending-topics.csv", args.month))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["scripted_checks"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
