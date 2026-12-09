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

import personal_agent as agent


class CoreTests(unittest.TestCase):
    def test_pet_adoption_chat_and_private_context(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                self.assertIn("Miso", agent.adopt_pet("cat", "Miso"))
                with self.assertRaisesRegex(ValueError, "already have"):
                    agent.adopt_pet("fox", "Other")
                brief = agent.build_brief(dt.date(2026, 12, 4))
                overview = agent.render(brief)
                self.assertIn("name='message'", overview)
                self.assertIn("class='pet-play-button'", overview)
                self.assertIn(".pet-card{display:grid", agent.STYLE)
                self.assertIn("@keyframes pet-blink", agent.STYLE)
                self.assertIn("Tell a joke", overview)
                self.assertNotIn("讲个笑话", overview)
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", return_value="I'd love to hear about your day!") as api:
                    self.assertIn("replied", agent.talk_to_pet("你好，Miso <3"))
                payload = api.call_args.args[0]
                self.assertIn("你好，Miso <3", payload["input"])
                self.assertIn("Always reply in natural English", payload["instructions"])
                self.assertNotIn("calendar", payload["input"])
                self.assertNotIn("email", payload["input"])
                self.assertIn("你好，Miso &lt;3", agent.render(brief))
                self.assertIn("I&#x27;d love to hear about your day!", agent.render(brief))
                pet, messages = agent.get_pet()
                self.assertEqual((pet["name"], len(messages)), ("Miso", 2))

    def test_pet_retries_a_non_english_reply(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                agent.adopt_pet("fox", "Pip")
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", side_effect=["你好！", "Hello, friend!"]) as api:
                    agent.talk_to_pet("Hi")
                self.assertEqual(api.call_count, 2)
                self.assertEqual(agent.get_pet()[1][-1]["body"], "Hello, friend!")

    def test_failed_pet_reply_keeps_conversation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                agent.adopt_pet("bunny", "Pip")
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", side_effect=OSError("offline")):
                    with self.assertRaisesRegex(RuntimeError, "unavailable"):
                        agent.talk_to_pet("Hello")
                self.assertEqual(agent.get_pet()[1], [])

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

    def test_mail_deadline_requires_action_context(self):
        cases = [
            (
                "Assignment form",
                "The form was issued on 2026-12-09. Please submit it by Dec 11, 2026.",
                "action", [dt.date(2026, 12, 11)], False,
            ),
            ("Newsletter", "Published on 2026-12-09.", "ignore", [], False),
            ("Meeting", "Please confirm as soon as possible.", "reply", [], True),
            ("作业", "请于2026年12月11日前提交作业。", "action", [dt.date(2026, 12, 11)], False),
        ]
        for subject, body, category, dates, uncertain in cases:
            with self.subTest(subject=subject):
                self.assertEqual(
                    agent.mail_analysis({"subject": subject, "body": body}),
                    {"category": category, "dates": dates, "uncertain": uncertain},
                )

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
                con = agent.db()
                con.execute("insert into events values(?,?,?,?,?)", ("demo-event-0", "AI seminar", "2026-12-04T10:00:00+08:00", "2026-12-04T11:00:00+08:00", "demo"))
                con.commit(); con.close()
                self.assertIn("1 Apple Calendar events", agent.sync_apple_calendar())
                brief = agent.build_brief(dt.date(2026, 12, 4))
                self.assertEqual([e["title"] for e in brief["events"]], ["Midnight meeting"])

    def test_demo_seed_refuses_to_mix_with_real_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                con = agent.db()
                con.execute("insert into events values(?,?,?,?,?)", ("real", "Real event", "2026-12-04T10:00:00+08:00", "2026-12-04T11:00:00+08:00", "Apple Calendar: Personal"))
                con.commit(); con.close()
                with self.assertRaisesRegex(RuntimeError, "cannot be mixed"):
                    agent.seed_demo()

    def test_agent_priority_must_match_source_item(self):
        brief = {"day": "2026-12-04", "events": [{"id": "event-1", "title": "Project meeting", "start": "2026-12-04T10:00:00+08:00", "source": "Apple Calendar"}], "due": []}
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
                self.assertEqual(len(agent.PAGES), 6)
                self.assertNotIn("/schedule", agent.PAGES)
                self.assertNotIn("href='/schedule'", overview)
                self.assertNotIn("plan", brief)
                self.assertNotIn("data-greeting", overview)
                self.assertNotIn("Today's timeline", overview)
                for page, (label, _) in agent.PAGES.items():
                    with self.subTest(page=page):
                        markup = agent.render(brief, page=page)
                        self.assertIn(f"<title>{html.escape(label)} · Daybook</title>", markup)
                        self.assertIn("class='brand-name'>day<span class='brand-accent'>book</span>", markup)
                        self.assertEqual(markup.count("aria-current='page'"), 1)
                        self.assertIn(f"name='page' value='{page}'", markup)
                self.assertIn("class='month-card'", agent.render(brief, page="/calendar"))
                self.assertNotIn("id='overview-clock'", agent.render(brief, page="/calendar"))
                self.assertNotIn("News digest", agent.render(brief, page="/calendar"))
                calendar = agent.render(brief, page="/calendar")
                self.assertNotIn("href='/schedule'", calendar)
                self.assertIn("tarot-ghost-one", calendar)
                self.assertIn("正在洗牌", calendar)
                self.assertIn("section.replaceWith", calendar)
                self.assertNotIn("正在洗牌", overview)

    def test_month_calendar_highlights_today_and_shows_real_events(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                con = agent.db()
                con.execute("insert into events values(?,?,?,?,?)", ("apple-one", "Study group <notes>", "2026-12-04T10:00:00+08:00", "2026-12-04T11:00:00+08:00", "Apple Calendar: School"))
                con.execute("insert into events values(?,?,?,?,?)", ("demo-event-0", "AI seminar", "2026-12-04T13:00:00+08:00", "2026-12-04T14:00:00+08:00", "demo"))
                con.commit(); con.close()
                brief = agent.build_brief(dt.date(2026, 12, 4))
                markup = agent.render(brief, page="/calendar", calendar_month="2026-12", calendar_day="2026-12-04")
                self.assertIn("class='calendar-day is-today is-selected'", markup)
                self.assertIn("aria-current='date'", markup)
                self.assertIn("Study group &lt;notes&gt;", markup)
                self.assertNotIn("<notes>", markup)
                self.assertIn("href='/calendar?month=2027-01'", markup)
                self.assertIn("Select Update calendar to load this month", markup)
                month, selected, day, key, total, synced = agent.calendar_month_view(dt.date(2026, 12, 4), "2026-11")
                self.assertEqual((day, key, total, synced), (dt.date(2026, 11, 1), "2026-11", 0, False))
                self.assertEqual(selected, [])

    def test_calendar_sync_replaces_only_requested_month(self):
        event = {"id": "new", "title": "New December event", "calendar": "School",
                 "start": "2026-12-12T02:00:00.000Z", "end": "2026-12-12T03:00:00.000Z"}
        response = subprocess.CompletedProcess([], 0, json.dumps([event]), "")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent.subprocess, "run", return_value=response) as bridge:
                con = agent.db()
                con.execute("insert into events values(?,?,?,?,?)", ("old-dec", "Old December", "2026-12-10T10:00:00+08:00", "2026-12-10T11:00:00+08:00", "Apple Calendar: School"))
                con.execute("insert into events values(?,?,?,?,?)", ("jan", "January event", "2027-01-20T10:00:00+08:00", "2027-01-20T11:00:00+08:00", "Apple Calendar: School"))
                con.commit(); con.close()
                agent.sync_apple_calendar("2026-12")
                con = agent.db()
                titles = [row[0] for row in con.execute("select title from events order by title")]
                synced = con.execute("select month from calendar_syncs").fetchall()
                con.close()
                self.assertEqual(titles, ["January event", "New December event"])
                self.assertEqual([row[0] for row in synced], ["2026-12"])
                self.assertTrue(bridge.call_args.args[0][-2].startswith("2026-12-01"))

    def test_qq_mail_dialog_is_on_mail_pages_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "QQ_AUTH", root / "qq_mail.json"):
                brief = agent.build_brief(dt.date(2026, 12, 4))
                for page in ("/inbox", "/life-admin"):
                    markup = agent.render(brief, page=page)
                    self.assertIn("id='mail-dialog'", markup)
                    self.assertIn("action='/sync-qq-mail'", markup)
                    self.assertIn("name='email' type='email'", markup)
                    self.assertIn("name='authorization_code' type='password'", markup)
                    self.assertIn("Sync QQ Mail", markup)
                    self.assertNotIn("Sync Outlook", markup)
                self.assertNotIn("id='mail-dialog'", agent.render(brief))
                (root / "qq_mail.json").write_text(json.dumps({"email": "user@qq.com", "authorization_code": "a" * 16}))
                saved_markup = agent.render(brief, page="/inbox")
                self.assertIn("value='user@qq.com'", saved_markup)
                self.assertIn("Leave blank to use saved code", saved_markup)

    def test_qq_sync_reads_without_marking_mail_and_saves_code_locally(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            auth_file = root / "qq_mail.json"
            recent = agent.now().strftime("%a, %d %b %Y %H:%M:%S %z")
            old = (agent.now() - dt.timedelta(days=40)).strftime("%a, %d %b %Y %H:%M:%S %z")
            messages = {
                b"1": ("Project due", recent),
                b"2": ("Old notice", old),
            }
            client = unittest.mock.MagicMock()
            client.select.return_value = ("OK", [b"2"])
            def imap_uid(command, *args):
                if command == "search": return ("OK", [b"1 2"])
                uid, field = args
                if field == "(RFC822.SIZE)": return ("OK", [b"1 (RFC822.SIZE 180)"])
                subject, received = messages[uid]
                raw = f"From: sender@example.org\r\nSubject: {subject}\r\nDate: {received}\r\n\r\nSubmit by 2026-12-10".encode()
                return ("OK", [(b"1 (BODY[])", raw)])
            client.uid.side_effect = imap_uid
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "QQ_AUTH", auth_file), patch.object(agent.imaplib, "IMAP4_SSL", return_value=client) as connect:
                con = agent.db()
                con.execute("insert into mail values(?,?,?,?,?,?)", ("demo-mail-0", "demo@example.org", "Sample due", "Sample", recent, "demo"))
                con.commit(); con.close()
                self.assertIn("Synced 1 recent QQ emails", agent.sync_qq_mail("user@qq.com", "a" * 16))
                self.assertIn("Synced 1 recent QQ emails", agent.sync_qq_mail("user@qq.com"))
                con = agent.db()
                rows = con.execute("select subject,body,source from mail").fetchall()
                con.close()
                self.assertEqual([tuple(row) for row in rows], [("Project due", "Submit by 2026-12-10", "QQ Mail")])
                self.assertEqual(json.loads(auth_file.read_text())["email"], "user@qq.com")
                self.assertEqual(auth_file.stat().st_mode & 0o777, 0o600)
            client.select.assert_called_with("INBOX", readonly=True)
            self.assertTrue(all(call.args[2] != "(BODY[])" for call in client.uid.call_args_list if call.args[0] == "fetch"))
            self.assertTrue(any(call.args[2] == "(BODY.PEEK[])" for call in client.uid.call_args_list if call.args[0] == "fetch"))
            self.assertEqual(connect.call_args.args[:2], ("imap.qq.com", 993))

    def test_qq_sync_does_not_save_failed_authorization_code(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            client = unittest.mock.MagicMock()
            client.login.side_effect = agent.imaplib.IMAP4.error("bad credentials")
            auth_file = root / "qq_mail.json"
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "QQ_AUTH", auth_file), patch.object(agent.imaplib, "IMAP4_SSL", return_value=client):
                with self.assertRaisesRegex(RuntimeError, "authorization code"):
                    agent.sync_qq_mail("user@qq.com", "b" * 16)
            self.assertFalse(auth_file.exists())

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
