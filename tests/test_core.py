import datetime as dt
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import personal_agent as agent


class CoreTests(unittest.TestCase):
    def test_deadline_candidates_and_invalid_dates(self):
        row = {"subject": "Submit on Dec 10, 2026", "body": "Ignore 2026-02-31; payment due 2026-12-11"}
        result = agent.mail_analysis(row)
        self.assertEqual(result["category"], "action")
        self.assertEqual(result["dates"], [dt.date(2026, 12, 10), dt.date(2026, 12, 11)])

    def test_planner_respects_calendar_and_deep_work_cap(self):
        day = dt.date(2026, 12, 7)
        zone = ZoneInfo("Asia/Singapore")
        busy_start = dt.datetime(2026, 12, 7, 9, tzinfo=zone)
        event = {"start": busy_start.isoformat(), "end": (busy_start + dt.timedelta(hours=2)).isoformat()}
        with patch.object(agent, "config", return_value={"timezone": "Asia/Singapore", "deep_work_hours_per_day": 4, "exercise_days": [0]}):
            blocks = agent.plan_day([event], [], day)
        study = [b for b in blocks if b["kind"].startswith("Study")]
        self.assertLessEqual(len(study) * 2, 4)
        self.assertTrue(all(b["start"] >= event["end"] or b["end"] <= event["start"] for b in blocks))
        self.assertTrue(any(b["kind"] == "Exercise" for b in blocks))

    def test_ics_import_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ics = root / "one.ics"
            ics.write_text("BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:abc\nSUMMARY:Lecture\nDTSTART:20261207T090000\nDTEND:20261207T100000\nEND:VEVENT\nEND:VCALENDAR\n")
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                self.assertEqual(agent.import_ics(ics), 1)
                self.assertEqual(agent.import_ics(ics), 1)
                con = agent.db()
                self.assertEqual(con.execute("select count(*) from events").fetchone()[0], 1)
                con.close()

    def test_apple_calendar_utc_event_appears_on_local_day(self):
        event = {"id": "uid-1", "title": "Midnight meeting", "calendar": "Personal",
                 "start": "2026-12-03T16:30:00.000Z", "end": "2026-12-03T17:30:00.000Z"}
        response = subprocess.CompletedProcess([], 0, json.dumps([event]), "")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent.subprocess, "run", return_value=response):
                self.assertIn("1 Apple Calendar events", agent.sync_apple_calendar())
                brief = agent.build_brief(dt.date(2026, 12, 4))
                self.assertEqual([e["title"] for e in brief["events"]], ["Midnight meeting"])


if __name__ == "__main__":
    unittest.main()
