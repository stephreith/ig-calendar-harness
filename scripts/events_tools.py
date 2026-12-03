#!/usr/bin/env python3
"""Auto-confirm events (owner rule, 2026-12-02): the only way the agent changes local-events.md.

  list-estimated --month YYYY-MM
      Print next month's estimated rows with the official domain to check.

  confirm --month YYYY-MM --event "<name>" --dates "<e.g. Jul 23-25, 2027>" --url <https://...>
      Mark one row `confirmed` with its dates and source page, and log it.

Rules enforced here, not left to the model:
  - The row must exist for that month and be `estimated`.
  - The URL must be https and on the row's official domain (the Source column), or a subdomain of it.
    Rows whose Source is "season" are never confirmed.
  - The dates must include the 4-digit year of the month being planned.
  - Only the Status, Dates and Source cells of that one row change. Every change is appended to
    ig-calendar/memory/event-confirmations.md, and the run reports it to the owner.
"""
from __future__ import annotations

import argparse
import calendar
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

EVENTS = Path("ig-calendar/briefing/local-events.md")
LOG = Path("ig-calendar/memory/event-confirmations.md")


def official_domain(source: str) -> str | None:
    m = re.match(r"\s*([a-z0-9.-]+\.[a-z]{2,})", source.strip().lower())
    return m.group(1).removeprefix("www.") if m else None


def rows(text: str):
    """Yield (line_index, cells) for each data row of the events table."""
    lines = text.splitlines()
    header = None
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if set("".join(cells)) <= set("-: "):
            continue
        if header is None:
            header = [c.lower() for c in cells]
            continue
        yield i, dict(zip(header, cells))


def month_name(ym: str) -> tuple[str, int]:
    y, m = map(int, ym.split("-"))
    return calendar.month_name[m], y


def list_estimated(ym: str) -> list[dict]:
    name, _ = month_name(ym)
    out = []
    for _, r in rows(EVENTS.read_text(encoding="utf-8")):
        if r["month"].lower() == name.lower() and r["status"].lower().startswith("est"):
            out.append({"event": r["event"], "location": r["location"], "dates_now": r["dates"],
                        "official_domain": official_domain(r["source"])})
    return out


def confirm(ym: str, event: str, dates: str, url: str) -> dict:
    name, year = month_name(ym)
    if str(year) not in dates:
        raise SystemExit(f"refused: dates must include the year {year}")
    u = urlparse(url)
    if u.scheme != "https" or not u.hostname:
        raise SystemExit("refused: source must be an https URL")
    host = u.hostname.lower().removeprefix("www.")
    text = EVENTS.read_text(encoding="utf-8")
    lines = text.splitlines()
    for i, r in rows(text):
        if r["month"].lower() != name.lower() or r["event"].lower() != event.lower():
            continue
        if not r["status"].lower().startswith("est"):
            raise SystemExit(f"refused: {event!r} in {name} is already {r['status']}")
        domain = official_domain(r["source"])
        if not domain:
            raise SystemExit(f"refused: {event!r} has no official site (source {r['source']!r})")
        if host != domain and not host.endswith("." + domain):
            raise SystemExit(f"refused: {host} is not the official site {domain}")
        new = dict(r, dates=dates.replace("|", "/"), status="confirmed",
                   source=f"{domain} (auto-confirmed {date.today().isoformat()}: {url})")
        lines[i] = "| " + " | ".join(new[k] for k in ("month", "location", "event", "dates", "status", "source")) + " |"
        EVENTS.write_text("\n".join(lines) + "\n", encoding="utf-8")
        new_log = not LOG.exists()
        with LOG.open("a", encoding="utf-8") as fh:
            if new_log:
                fh.write("# Event confirmations\n\nAppend only. Events the agent confirmed from their official site.\n\n")
            fh.write(f"- {date.today().isoformat()}: {event} ({r['location']}, {name} {year}) "
                     f"was `{r['dates']}`, now `{dates}`. Source: {url}\n")
        return {"confirmed": event, "month": name, "dates": dates, "source": url}
    raise SystemExit(f"refused: no row for {event!r} in {name}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list-estimated"); p.add_argument("--month", required=True)
    p = sub.add_parser("confirm")
    for a in ("--month", "--event", "--dates", "--url"):
        p.add_argument(a, required=True)
    args = ap.parse_args(argv)
    if args.cmd == "list-estimated":
        print(json.dumps(list_estimated(args.month), indent=2, ensure_ascii=False))
    else:
        print(json.dumps(confirm(args.month, args.event, args.dates, args.url), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
