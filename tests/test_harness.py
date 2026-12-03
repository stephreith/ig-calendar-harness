"""Tests for the harness scripts. Run: python3 -m unittest discover -s tests -v"""
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import calendar_dates as cd  # noqa: E402
import validate_calendar as vc  # noqa: E402

BRIEFING = ROOT / "ig-calendar" / "briefing"


def example_rows():
    lines = (BRIEFING / "example-calendar.csv").read_text().splitlines()[1:]
    return list(csv.DictReader(lines))


def run_check(rows, month=(2027, 3), last_location="", last_type="", past=None, profile=None):
    return vc.check(rows, *month, [1, 3], past or [], vc.load_events(BRIEFING / "local-events.md"),
                    profile or {"never_publish": [], "competitors": []}, last_location, last_type)


def failures(report, q):
    return report["questions"][q].get("failures", [])


class Gate(unittest.TestCase):
    def test_second_to_last_days(self):
        for d in ["2027-02-27", "2028-02-28", "2026-12-30", "2027-04-29", "2027-01-30"]:
            self.assertTrue(cd.is_second_to_last_day(date.fromisoformat(d)), d)

    def test_other_days(self):
        for d in ["2027-02-28", "2026-12-29", "2026-12-31", "2027-04-30", "2027-01-29"]:
            self.assertFalse(cd.is_second_to_last_day(date.fromisoformat(d)), d)

    def test_cron_fires_exactly_once_a_month(self):
        # cron 0 18 27-30 * * plus the gate -> one run per month, every month of 2027-2028
        for year in (2027, 2028):
            for month in range(1, 13):
                hits = [d for d in range(27, 31)
                        if _valid(year, month, d) and cd.is_second_to_last_day(date(year, month, d))]
                self.assertEqual(len(hits), 1, (year, month, hits))

    def test_gate_exit_codes(self):
        ok = subprocess.run([sys.executable, "scripts/calendar_dates.py", "gate", "--today", "2027-02-27"], cwd=ROOT)
        no = subprocess.run([sys.executable, "scripts/calendar_dates.py", "gate", "--today", "2027-02-26"],
                            cwd=ROOT, capture_output=True)
        self.assertEqual((ok.returncode, no.returncode), (0, 3))


def _valid(y, m, d):
    try:
        date(y, m, d)
        return True
    except ValueError:
        return False


class NextMonth(unittest.TestCase):
    def test_march_2027(self):
        plan = cd.plan_month(2027, 3, [1, 3])
        self.assertEqual(plan["sheet_name"], "Sunny Day Stays Instagram Calendar – March 2027")
        self.assertEqual([p["day"] for p in plan["posts"]], [2, 4, 9, 11, 16, 18, 23, 25, 30])
        self.assertEqual(plan["posts"][0]["date"], "Tue, Mar 2, 2027")

    def test_rows_between_8_and_10_every_month(self):
        for y in (2027, 2028):
            for m in range(1, 13):
                self.assertTrue(8 <= cd.plan_month(y, m, [1, 3])["post_count"] <= 10, (y, m))

    def test_december_rolls_year(self):
        self.assertEqual(cd.next_month_of(date(2026, 12, 30)), (2027, 1))


class Validator(unittest.TestCase):
    def test_example_calendar_passes(self):
        r = run_check(example_rows())
        self.assertEqual(r["scripted_checks"], "pass", json.dumps(r, indent=1))
        self.assertEqual(r["final_location"], "Dayton")

    def test_example_passes_real_profile(self):
        profile = vc.load_profile_lists(BRIEFING / "business-profile.md")
        self.assertIn("Merrydale", profile["never_publish"])
        self.assertEqual(run_check(example_rows(), profile=profile)["scripted_checks"], "pass")

    def test_street_name_blocked(self):
        rows = example_rows()
        rows[0]["Topic"] = "Porch coffee on Merrydale at Dayton Bungalow"
        profile = vc.load_profile_lists(BRIEFING / "business-profile.md")
        self.assertTrue(failures(run_check(rows, profile=profile), "q9"))

    def test_long_hook_fails(self):
        rows = example_rows()
        rows[0]["Hook"] = "one two three four five six seven eight nine ten"
        self.assertTrue(failures(run_check(rows), "q7"))

    def test_dayton_across_months_fails(self):
        rows = example_rows()
        for i, loc in enumerate(["Dayton", "Myrtle Beach", "San Antonio"] * 3):
            rows[i]["Location"] = loc
        r = run_check(rows, last_location="Dayton")
        self.assertIn("last month's final post", failures(r, "q5")[0]["reason"])

    def test_rotation_continues_from_last_month(self):
        r = run_check(example_rows(), last_location="Myrtle Beach")
        self.assertTrue(failures(r, "q5"))  # should have started at San Antonio

    def test_price_and_rating_fail(self):
        rows = example_rows()
        rows[1]["Topic"] = "Unit 4B for $129 a night"
        rows[2]["Hook"] = "Rated 5-star by guests"
        reasons = [f["reason"] for f in failures(run_check(rows), "q9")]
        self.assertTrue(any("price" in x for x in reasons) and any("rating" in x for x in reasons))

    def test_estimated_event_needs_verify(self):
        rows = example_rows()
        rows[0]["Topic"] = "Spring break season plans from Turtle Landing"
        self.assertTrue(failures(run_check(rows), "q8"))
        rows[0]["Topic"] = "Spring break season plans from Turtle Landing (verify)"
        self.assertTrue(failures(run_check(rows), "q8"))  # owner rule: estimated events are skipped

    def test_confirmed_event_with_listed_date_passes(self):
        rows = example_rows()
        rows[0]["Topic"] = "Can-Am Days, Mar 15-21: 3 stops near Turtle Landing"
        self.assertFalse(failures(run_check(rows), "q8"))
        rows[0]["Topic"] = "Can-Am Days, Mar 12: 3 stops near Turtle Landing"
        self.assertTrue(failures(run_check(rows), "q8"))

    def test_event_from_other_month_fails(self):
        rows = example_rows()
        rows[1]["Topic"] = "Fiesta San Antonio parade spots near the rental (verify)"
        self.assertTrue(failures(run_check(rows), "q8"))

    def test_unlisted_date_fails(self):
        rows = example_rows()
        rows[0]["Topic"] = "The fireworks on Mar 12 from the balcony"
        self.assertTrue(failures(run_check(rows), "q8"))

    def test_past_topic_repeat_fails(self):
        rows = example_rows()
        r = run_check(rows, past=[rows[0]["Topic"].replace("-", " ")])
        self.assertTrue(failures(r, "q6"))

    def test_duplicate_within_month_fails(self):
        rows = example_rows()
        rows[3]["Topic"] = rows[0]["Topic"]
        self.assertTrue(failures(run_check(rows), "q6"))

    def test_event_used_in_earlier_month_fails(self):
        # Feb 2027 demo: January's pending topics already used the ice rink.
        rows = example_rows()
        rows[2]["Topic"] = "Can-Am Days, Mar 15-21: where to watch from Turtle Landing"
        jan = ["How to plan a skating night at the MetroParks Ice Rink at RiverScape from The Flyer",
               "Can-Am Days weekend from Turtle Landing"]
        r = vc.check(rows, 2027, 3, [1, 3], [], vc.load_events(BRIEFING / "local-events.md"),
                     {"never_publish": [], "competitors": []}, "", "", pending_topics=jan)
        self.assertTrue(any("earlier month" in f["reason"] for f in failures(r, "q6")))
        # the same event in past-topics.csv fails too
        self.assertTrue(failures(run_check(rows, past=jan[1:]), "q6"))
        # and with no earlier use it passes
        self.assertFalse(failures(run_check(rows), "q6"))

    def test_event_twice_in_month_fails(self):
        rows = example_rows()
        rows[0]["Topic"] = "Can-Am Days, Mar 15-21: where to watch from Turtle Landing"
        rows[3]["Topic"] = "Back from Can-Am Days at Sunny Beach Retreat: fireplace or balcony?"
        reasons = [f["reason"] for f in failures(run_check(rows), "q6")]
        self.assertTrue(any("already used in row 2" in x for x in reasons), reasons)

    def test_pending_topics_skip_the_month_being_planned(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "pending-topics.csv"
            f.write_text("month,topic,location,content_type\n2027-01,Jan topic,Dayton,Story\n"
                         "2027-02,Feb topic,Dayton,Story\n")
            self.assertEqual(vc.load_pending_topics(f, "2027-02"), ["Jan topic"])

    def test_wrong_weekday_and_missing_day_fail(self):
        rows = example_rows()
        rows[0]["Date"] = "Wed, Mar 2, 2027"
        del rows[-1]
        r = run_check(rows)
        self.assertTrue(failures(r, "q3") and failures(r, "q1"))

    def test_status_must_be_planned(self):
        rows = example_rows()
        rows[0]["Status"] = "Published"
        r = run_check(rows)
        self.assertTrue(failures(r, "q2") and failures(r, "q9"))

    def test_three_in_a_row_type_fails(self):
        rows = example_rows()
        for i in range(3):
            rows[i]["Content Type"] = "Story"
        self.assertTrue(failures(run_check(rows), "q4"))

    def test_address_and_competitor_fail(self):
        rows = example_rows()
        rows[0]["Topic"] = "Sunrise at 1205 Ocean Blvd"
        rows[1]["Hook"] = "Better than BeachCo Rentals"
        r = run_check(rows, profile={"never_publish": [], "competitors": ["BeachCo Rentals"]})
        self.assertEqual(len(failures(r, "q9")), 2)

    def test_cli_stdin(self):
        text = "\n".join((BRIEFING / "example-calendar.csv").read_text().splitlines()[1:])
        p = subprocess.run([sys.executable, "scripts/validate_calendar.py", "--month", "2027-03", "--calendar", "-"],
                           cwd=ROOT, input=text, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout)


class Memory(unittest.TestCase):
    def test_log_append_and_last_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "ig-calendar" / "memory").mkdir(parents=True)
            (Path(tmp) / "ig-calendar" / "briefing").mkdir()
            cal = Path(tmp) / "cal.csv"
            cal.write_text("\n".join((BRIEFING / "example-calendar.csv").read_text().splitlines()[1:]))
            env = dict(os.environ)
            tool = str(ROOT / "scripts" / "memory_tools.py")
            payload = json.dumps({"run_date": "2027-02-27", "month_planned": "March 2027",
                                  "sheet_link": "https://example/sheet", "calendar_csv": str(cal),
                                  "verdict": "Confirmed", "rounds": 1})
            for _ in range(2):
                subprocess.run([sys.executable, tool, "append-log"], cwd=tmp, input=payload, text=True,
                               check=True, capture_output=True, env=env)
            log = (Path(tmp) / "ig-calendar/memory/process-log.md").read_text()
            self.assertEqual(log.count("## Run 2027-02-27 — March 2027"), 2)
            out = subprocess.run([sys.executable, tool, "last-run"], cwd=tmp, capture_output=True, text=True)
            last = json.loads(out.stdout)
            self.assertEqual((last["final_location"], last["final_content_type"]), ("Dayton", "Engagement"))

            subprocess.run([sys.executable, tool, "add-pending", str(cal), "--month", "2027-03"], cwd=tmp, check=True,
                           capture_output=True)
            (Path(tmp) / "ig-calendar/briefing/past-topics.csv").write_text("month,topic,location,source\n")
            subprocess.run([sys.executable, tool, "promote-pending", "--month", "2027-03"], cwd=tmp, check=True,
                           capture_output=True)
            past = vc.load_past_topics(Path(tmp) / "ig-calendar/briefing/past-topics.csv")
            self.assertEqual(len(past), 9)

    def test_event_auto_confirm_rules(self):
        tool = str(ROOT / "scripts" / "events_tools.py")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "ig-calendar" / "briefing").mkdir(parents=True)
            (Path(tmp) / "ig-calendar" / "memory").mkdir()
            ev = Path(tmp) / "ig-calendar/briefing/local-events.md"
            ev.write_text((BRIEFING / "local-events.md").read_text())

            def run(*a):
                return subprocess.run([sys.executable, tool, *a], cwd=tmp, capture_output=True, text=True)

            base = ["confirm", "--month", "2027-07", "--event", "Dayton Celtic Festival"]
            self.assertIn("not the official site", run(*base, "--dates", "Jul 23-25, 2027",
                                                         "--url", "https://www.daytondailynews.com/x").stderr)
            self.assertIn("year", run(*base, "--dates", "Jul 23-25", "--url", "https://downtowndayton.org/x").stderr)
            ok = run(*base, "--dates", "Jul 23-25, 2027", "--url", "https://www.downtowndayton.org/signature-events/")
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertIn("already", run(*base, "--dates", "Jul 23-25, 2027", "--url", "https://downtowndayton.org/x").stderr)
            self.assertIn("no official site", run("confirm", "--month", "2027-09", "--event", "Fall shoulder season",
                                                   "--dates", "Sep 2027", "--url", "https://season.com").stderr)
            ev_rows = vc.load_events(ev)
            celtic = [e for e in ev_rows if e["event"] == "Dayton Celtic Festival"][0]
            self.assertEqual((celtic["status"], celtic["dates"]), ("confirmed", "Jul 23-25, 2027"))
            self.assertIn("Dayton Celtic Festival", (Path(tmp) / "ig-calendar/memory/event-confirmations.md").read_text())

    def test_diff_finds_owner_edits(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import memory_tools as mt
        with tempfile.TemporaryDirectory() as tmp:
            lines = (BRIEFING / "example-calendar.csv").read_text().splitlines()[1:]
            a, b = Path(tmp) / "a.csv", Path(tmp) / "b.csv"
            a.write_text("\n".join(lines))
            rows = list(csv.DictReader(lines))
            rows[0]["Hook"] = "Rainy day? Try Market Common."
            del rows[2]
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=list(rows[0]))
            w.writeheader(); w.writerows(rows)
            b.write_text(buf.getvalue())
            changes = mt.diff(str(a), str(b))
            self.assertEqual(len(changes), 2)


if __name__ == "__main__":
    unittest.main()
