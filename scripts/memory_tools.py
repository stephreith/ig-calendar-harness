#!/usr/bin/env python3
"""Layer five tools: the only way the agent writes to ig-calendar/memory/.

  last-run         Print last month's final location and content type from the process log.
  append-log       Append one run entry to process-log.md (JSON on stdin). Never rewrites.
  add-pending      Append this month's topics to pending-topics.csv (calendar CSV path).
  diff             Compare the drafted CSV with the sheet as the owner left it (two CSV paths).
  promote-pending  OWNER STEP: move a month's pending topics into briefing/past-topics.csv.

Opening files in append mode is deliberate: past log entries cannot be edited
through this script, and the settings file denies Edit/Write on memory/.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path("ig-calendar")
LOG = ROOT / "memory" / "process-log.md"
PENDING = ROOT / "memory" / "pending-topics.csv"
PAST = ROOT / "briefing" / "past-topics.csv"


def last_run() -> dict:
    if not LOG.exists():
        return {"final_location": None, "final_content_type": None, "note": "no process log yet"}
    text = LOG.read_text(encoding="utf-8")
    entries = re.split(r"(?m)^## Run ", text)
    for entry in reversed(entries[1:]):
        loc = re.search(r"(?m)^- Final location: (.+)$", entry)
        typ = re.search(r"(?m)^- Final content type: (.+)$", entry)
        month = re.search(r"^[^\n]*? — (.+)$", entry, re.M)
        if loc:
            return {"month_planned": month.group(1).strip() if month else None,
                    "final_location": loc.group(1).strip(),
                    "final_content_type": typ.group(1).strip() if typ else None}
    return {"final_location": None, "final_content_type": None, "note": "no completed run in the log"}


def read_csv(path: str) -> list[dict]:
    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    return [{k.strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]


def append_log(data: dict) -> str:
    rows = data.get("rows") or (read_csv(data["calendar_csv"]) if data.get("calendar_csv") else [])
    types = Counter(r["Content Type"] for r in rows)
    locs = Counter(r["Location"] for r in rows)
    verify = [r["Topic"] for r in rows if "(verify)" in r.get("Topic", "").lower()]
    failed = data.get("failed_questions") or []
    lines = [
        f"## Run {data.get('run_date', date.today().isoformat())} — {data['month_planned']}",
        "",
        f"- Sheet: {data.get('sheet_link', 'not created')}",
        f"- Posts: {len(rows)} ({', '.join(f'{k} {v}' for k, v in types.items()) or 'none'})",
        f"- Locations: {', '.join(f'{k} {v}' for k, v in locs.items()) or 'none'}",
        f"- Final location: {rows[-1]['Location'] if rows else 'none'}",
        f"- Final content type: {rows[-1]['Content Type'] if rows else 'none'}",
        f"- Events used: {', '.join(data.get('events_used') or []) or 'none'}",
        f"- Marked (verify): {'; '.join(verify) or 'none'}",
        f"- Checker verdict: {data.get('verdict', 'not run')} after {data.get('rounds', 0)} round(s)",
        f"- Failed questions: {'; '.join(failed) or 'none'}",
        f"- Could not do: {'; '.join(data.get('could_not_do') or []) or 'nothing'}",
        f"- Proposed calibration rules: {len(data.get('proposed_rules') or [])}",
        "",
    ]
    for rule in data.get("proposed_rules") or []:
        lines.insert(-1, f"  - {rule}")
    entry = "\n".join(lines) + "\n"
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(entry)
    return entry


def add_pending(calendar_csv: str, month: str) -> int:
    rows = read_csv(calendar_csv)
    new_file = not PENDING.exists() or not PENDING.read_text(encoding="utf-8").strip()
    with PENDING.open("a", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        if new_file:
            w.writerow(["month", "topic", "location", "content_type"])
        for r in rows:
            w.writerow([month, r["Topic"], r["Location"], r["Content Type"]])
    return len(rows)


def diff(drafted: str, current: str) -> list[dict]:
    """What the owner changed: rows matched by Date."""
    a = {r["Date"]: r for r in read_csv(drafted)}
    b = {r["Date"]: r for r in read_csv(current)}
    changes = []
    for d, old in a.items():
        new = b.get(d)
        if new is None:
            changes.append({"date": d, "change": "row deleted", "was": old})
            continue
        for col, val in old.items():
            if new.get(col, "") != val:
                changes.append({"date": d, "column": col, "was": val, "now": new.get(col, "")})
    for d, new in b.items():
        if d not in a:
            changes.append({"date": d, "change": "row added by owner", "now": new})
    return changes


def promote_pending(month: str) -> int:
    rows = list(csv.DictReader(PENDING.open(encoding="utf-8"))) if PENDING.exists() else []
    move = [r for r in rows if r["month"] == month]
    keep = [r for r in rows if r["month"] != month]
    with PAST.open("a", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        for r in move:
            w.writerow([r["month"], r["topic"], r["location"], "pending-list"])
    with PENDING.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["month", "topic", "location", "content_type"])
        w.writeheader()
        w.writerows(keep)
    return len(move)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("last-run")
    sub.add_parser("append-log")
    p = sub.add_parser("add-pending"); p.add_argument("calendar_csv"); p.add_argument("--month", required=True)
    p = sub.add_parser("diff"); p.add_argument("drafted_csv"); p.add_argument("current_csv")
    p = sub.add_parser("promote-pending"); p.add_argument("--month", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "last-run":
        print(json.dumps(last_run(), indent=2))
    elif args.cmd == "append-log":
        print(append_log(json.load(sys.stdin)))
    elif args.cmd == "add-pending":
        print(json.dumps({"added": add_pending(args.calendar_csv, args.month)}))
    elif args.cmd == "diff":
        print(json.dumps(diff(args.drafted_csv, args.current_csv), indent=2, ensure_ascii=False))
    elif args.cmd == "promote-pending":
        print(json.dumps({"moved": promote_pending(args.month)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
