import datetime as dt
import html
import io
import json
import os
import subprocess
import urllib.error
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import personal_agent as agent


class CoreTests(unittest.TestCase):
    def test_api_txt_loads_full_key_and_overrides_stale_environment(self):
        key = "sk-" + "x" * 161
        with tempfile.TemporaryDirectory() as temp:
            key_file = Path(temp) / "API.txt"
            key_file.write_text(key + "\n")
            with patch.object(agent, "KEY_FILE", key_file), patch.dict(os.environ, {"OPENAI_API_KEY": "stale-key"}):
                self.assertTrue(agent.load_openai_key())
                self.assertEqual(os.environ["OPENAI_API_KEY"], key)

    def test_api_txt_rejects_extra_text(self):
        with tempfile.TemporaryDirectory() as temp:
            key_file = Path(temp) / "API.txt"
            key_file.write_text("sk-test-key\nextra text\n")
            with patch.object(agent, "KEY_FILE", key_file):
                with self.assertRaisesRegex(ValueError, "API.txt"):
                    agent.load_openai_key()

    def test_server_loads_saved_key_before_starting(self):
        with patch.object(agent.sys, "argv", ["personal_agent.py", "serve", "--port", "8766"]):
            with patch.object(agent, "load_openai_key") as load, patch.object(agent, "serve") as serve:
                agent.main()
        load.assert_called_once_with()
        serve.assert_called_once_with(8766)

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

    def test_agent_priority_must_match_source_item(self):
        brief = {"day": "2026-12-04", "events": [{"id": "event-1", "title": "Project meeting", "start": "2026-12-04T10:00:00+08:00", "source": "Apple Calendar"}], "due": [], "plan": []}
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
            with patch.object(agent, "openai_text", return_value='{"priority_id":"event:event-1","reason":"It is today","next_step":"Review the agenda"}'):
                result = agent.agent_recommendation(brief)
            self.assertEqual(result["priority_title"], "Project meeting")
            with patch.object(agent, "openai_text", return_value='{"priority_id":"invented-event","reason":"Unknown","next_step":"Act"}'):
                with self.assertRaises(ValueError):
                    agent.agent_recommendation(brief)

    def test_agent_result_is_cached_for_unchanged_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                con = agent.db()
                con.execute("insert into events values(?,?,?,?,?)", ("event-1", "Project meeting", "2026-12-04T10:00:00+08:00", "2026-12-04T11:00:00+08:00", "Apple Calendar"))
                con.commit(); con.close()
                recommendation = {"status": "ready", "priority_title": "Project meeting", "source": "Apple Calendar", "reason": "Today", "next_step": "Review the agenda"}
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "agent_recommendation", return_value=recommendation) as model:
                    first = agent.build_brief(dt.date(2026, 12, 4), use_ai=True)
                    second = agent.build_brief(dt.date(2026, 12, 4))
                self.assertEqual(model.call_count, 1)
                self.assertEqual(second["agent"], first["agent"])
                self.assertIn("Today's focus:", agent.render(second))

    def test_workspace_pages_have_separate_content_and_actions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                brief = agent.build_brief(dt.date(2026, 12, 4))
                overview = agent.render(brief)
                self.assertIn("Notebook index", overview)
                self.assertIn("BOOKMARKS", overview)
                self.assertIn("aria-label='Notebook pages'", overview)
                self.assertEqual(overview.count("class='bookmark-no'"), len(agent.PAGES))
                self.assertIn("id='overview-clock'", overview)
                self.assertIn("data-timezone='Asia/Singapore'", overview)
                self.assertIn("Friday, 4 December", overview)
                self.assertNotIn("data-greeting", overview)
                self.assertNotIn("Today's timeline", overview)
                for page, (label, _) in agent.PAGES.items():
                    with self.subTest(page=page):
                        markup = agent.render(brief, page=page)
                        self.assertIn(f"<title>{html.escape(label)} · Daybook</title>", markup)
                        self.assertIn("class='brand-name'>day<span class='brand-accent'>book</span>", markup)
                        self.assertEqual(markup.count("aria-current='page'"), 1)
                        self.assertIn(f"name='page' value='{page}'", markup)
                self.assertIn("Today's timeline", agent.render(brief, page="/calendar"))
                self.assertNotIn("id='overview-clock'", agent.render(brief, page="/calendar"))
                self.assertNotIn("News digest", agent.render(brief, page="/calendar"))
                calendar = agent.render(brief, page="/calendar")
                self.assertIn("tarot-ghost-one", calendar)
                self.assertIn("正在洗牌", calendar)
                self.assertIn("section.replaceWith", calendar)
                self.assertNotIn("正在洗牌", overview)

    def test_outlook_dialog_is_on_mail_pages_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "OUTLOOK_TOKEN", root / "microsoft_token.json"), patch.dict(os.environ, {"MICROSOFT_CLIENT_ID": ""}):
                brief = agent.build_brief(dt.date(2026, 12, 4))
                for page in ("/inbox", "/life-admin"):
                    markup = agent.render(brief, page=page)
                    self.assertIn("id='mail-dialog'", markup)
                    self.assertIn("action='/connect-outlook'", markup)
                    self.assertIn("name='email' type='email'", markup)
                    self.assertIn("Sync Outlook", markup)
                    self.assertNotIn("Sync Gmail", markup)
                    self.assertNotIn("name='client_id'", markup)
                    self.assertIn("Ask the app owner to finish setup", markup)
                    self.assertIn("type='submit' disabled", markup)
                self.assertNotIn("id='mail-dialog'", agent.render(brief))
                with patch.dict(os.environ, {"MICROSOFT_CLIENT_ID": "11111111-1111-1111-1111-111111111111"}):
                    connected = agent.render(brief, page="/inbox")
                self.assertNotIn("type='submit' disabled", connected)
                self.assertNotIn("Ask the app owner to finish setup", connected)

    def test_outlook_sync_imports_recent_mail_as_plain_text(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            token_file = root / "microsoft_token.json"
            token_file.write_text(json.dumps({"access_token": "mock-token", "expires_at": 9999999999, "email": "user@outlook.com"}))
            recent = agent.now().astimezone(dt.timezone.utc).isoformat()
            old = (agent.now() - dt.timedelta(days=40)).astimezone(dt.timezone.utc).isoformat()
            response = {"value": [
                {"id": "one", "subject": "Project due", "from": {"emailAddress": {"address": "a@example.com"}}, "body": {"content": "Submit 2026-12-10"}, "receivedDateTime": recent},
                {"id": "old", "subject": "Old", "from": {"emailAddress": {"address": "b@example.com"}}, "body": {"content": "Old"}, "receivedDateTime": old}]}
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "OUTLOOK_TOKEN", token_file), patch.object(agent, "request_json", return_value=response) as get:
                self.assertIn("Synced 1 recent Outlook emails", agent.sync_outlook())
                self.assertEqual(get.call_args.kwargs["extra_headers"]["Prefer"], 'outlook.body-content-type="text"')
                con = agent.db()
                rows = con.execute("select id,subject,body,source from mail").fetchall()
                con.close()
            self.assertEqual([tuple(row) for row in rows], [("outlook:one", "Project due", "Submit 2026-12-10", "Outlook")])

    def test_outlook_oauth_matches_entered_account_before_saving_token(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            token_file = root / "microsoft_token.json"
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "OUTLOOK_TOKEN", token_file), patch.dict(os.environ, {"MICROSOFT_CLIENT_ID": "11111111-1111-1111-1111-111111111111"}):
                url = agent.outlook_auth_url("user@outlook.com", "http://localhost:8765/outlook/callback")
                state = agent.urllib.parse.parse_qs(agent.urllib.parse.urlsplit(url).query)["state"][0]
                self.assertIn("code_challenge=", url)
                with patch.object(agent, "request_json", side_effect=[{"access_token": "mock", "refresh_token": "refresh", "expires_in": 3600}, {"mail": "other@outlook.com"}]):
                    with self.assertRaisesRegex(RuntimeError, "differs"):
                        agent.finish_outlook_auth({"state": [state], "code": ["code"]})
                self.assertFalse(token_file.exists())
                url = agent.outlook_auth_url("user@outlook.com", "http://localhost:8765/outlook/callback")
                state = agent.urllib.parse.parse_qs(agent.urllib.parse.urlsplit(url).query)["state"][0]
                with patch.object(agent, "request_json", side_effect=[{"access_token": "mock", "refresh_token": "refresh", "expires_in": 3600}, {"mail": "user@outlook.com"}]), patch.object(agent, "sync_outlook", return_value="Synced 1 recent Outlook emails (read-only)."):
                    agent.finish_outlook_auth({"state": [state], "code": ["code"]})
                self.assertEqual(json.loads(token_file.read_text())["email"], "user@outlook.com")

    def test_daily_tarot_redraws_and_keeps_calendar_private(self):
        day = dt.date(2026, 12, 7)
        reading = {"energy": "<script>alert(1)</script> 今天适合慢下来观察。",
                   "study": "学习时可先整理已有的线索，再迈出一小步。",
                   "connection": "交流中可以留一点空间，听听对方的想法。",
                   "reflection": "今天有哪些事情值得你重新看一眼？"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                con = agent.db()
                con.execute("insert into events values(?,?,?,?,?)", ("secret", "PRIVATE CALENDAR EVENT", "2026-12-07T10:00:00+08:00", "2026-12-07T11:00:00+08:00", "Apple Calendar"))
                con.commit(); con.close()
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", return_value=json.dumps(reading)) as model, patch.object(agent.secrets, "choice", side_effect=lambda cards: cards[0]):
                    first = agent.draw_daily_tarot(day)
                    second = agent.draw_daily_tarot(day)
                self.assertEqual(model.call_count, 2)
                self.assertNotEqual(first["card"], second["card"])
                self.assertEqual(agent.get_daily_tarot(day), second)
                self.assertNotIn("PRIVATE CALENDAR EVENT", model.call_args.args[0]["input"])
                markup = agent.render(agent.build_brief(day), page="/calendar")
                self.assertIn("今日运势", markup)
                self.assertIn("重新抽取今日塔罗牌", markup)
                self.assertIn("&lt;script&gt;", markup)
                self.assertNotIn("<script>alert(1)</script>", markup)
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", side_effect=OSError("offline")):
                    with self.assertRaisesRegex(RuntimeError, "AI interpretation"):
                        agent.draw_daily_tarot(day)
                self.assertEqual(agent.get_daily_tarot(day), second)

    def test_daily_tarot_requires_key_before_saving_card(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
                day = dt.date(2026, 12, 7)
                with self.assertRaisesRegex(RuntimeError, "API.txt"):
                    agent.draw_daily_tarot(day)
                self.assertIsNone(agent.get_daily_tarot(day))
                self.assertIn("API.txt", agent.tarot_panel(day))

    def test_invalid_api_key_error_is_actionable_and_redacted(self):
        body = json.dumps({"error": {"code": "invalid_api_key", "message": "Incorrect API key: sk-secret-value"}}).encode()
        error = urllib.error.HTTPError("https://api.openai.com/v1/responses", 401, "Unauthorized", {}, io.BytesIO(body))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", side_effect=error):
                    with self.assertRaisesRegex(RuntimeError, "API key 无效") as caught:
                        agent.draw_daily_tarot(dt.date(2026, 12, 8))
                self.assertNotIn("sk-secret-value", str(caught.exception))
                self.assertIsNone(agent.get_daily_tarot(dt.date(2026, 12, 8)))


if __name__ == "__main__":
    unittest.main()
