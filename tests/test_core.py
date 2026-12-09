import datetime as dt
import base64
import csv
import html
import io
import json
import os
import subprocess
import urllib.error
import tempfile
import unittest
from pathlib import Path
from email.message import EmailMessage
from unittest.mock import patch

import evaluate as evaluation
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

    def test_life_admin_rules_cover_body_only_categories_and_ambiguous_dates(self):
        row = {"subject": "Notice", "body": "Insurance renewal due 11/12/2026; appointment on 2026年12月20日"}
        analysis = agent.mail_analysis(row)
        self.assertEqual(agent.life_admin_category(row), "renewal")
        self.assertEqual(analysis["dates"], [dt.date(2026, 12, 11), dt.date(2026, 12, 20)])
        self.assertEqual(analysis["date_matches"][0]["alternate_date"], dt.date(2026, 11, 12))

    def test_optional_ai_extraction_requires_grounded_date_and_amount(self):
        row = {"subject": "Policy renewal", "body": "Renewal due Dec 10, 2026. Amount SGD 80."}
        analysis = agent.mail_analysis(row)
        good = {
            "category": "renewal", "title": "Insurance renewal", "due_date": "2026-12-10",
            "amount": "SGD 80", "confidence": 0.9,
            "evidence_quote": "Renewal due Dec 10, 2026. Amount SGD 80.",
        }
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", return_value=json.dumps(good)):
            self.assertEqual(agent.extract_admin_with_ai(row, analysis)["title"], "Insurance renewal")
        hallucinated = {**good, "amount": "SGD 800"}
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", return_value=json.dumps(hallucinated)):
            with self.assertRaisesRegex(ValueError, "Invalid life-admin extraction fields"):
                agent.extract_admin_with_ai(row, analysis)

    def test_ai_extraction_is_cached_grounded_and_respects_the_opt_out(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": True, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            today = agent.now().date()
            issue_date, due_date = today + dt.timedelta(days=2), today + dt.timedelta(days=5)
            body = f"Statement issued {issue_date.isoformat()}; renewal due {due_date.isoformat()}."
            row = {
                "category": "renewal", "title": "Policy renewal", "due_date": due_date.isoformat(),
                "amount": "", "confidence": 0.9, "evidence_quote": f"renewal due {due_date.isoformat()}",
            }
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                con = agent.db()
                con.execute("insert into mail values(?,?,?,?,?,?)", (
                    "policy", "insurer@example.org", "Insurance notice", body, agent.now().isoformat(), "EML"))
                con.commit()
                con.close()
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", return_value=json.dumps(row)) as api:
                    first = agent.build_brief(today, use_ai_extract=True)
                    second = agent.build_brief(today)
                self.assertEqual(api.call_count, 1)
                self.assertEqual([item["date"] for item in first["reminders"]], [due_date.isoformat()])
                self.assertEqual([item["date"] for item in second["reminders"]], [due_date.isoformat()])
                plan = agent.build_time_plan(today, use_ai=False)
                self.assertIn(f"reminder:{agent.reminder_id('policy', due_date)}", {
                    item["source_ref"] for item in plan["blocks"]})
                settings_path.write_text(json.dumps({"timezone": "Asia/Singapore", "life_admin_use_ai": False}))
                disabled = agent.build_brief(today)
                self.assertEqual({item["date"] for item in disabled["reminders"]}, {
                    issue_date.isoformat(), due_date.isoformat()})

    def test_planner_ai_payload_omits_email_subjects_and_source_identifiers(self):
        task = {
            "id": "auto-opaque-id", "title": "Private insurer account 12345",
            "category": "work", "duration_mins": 45, "deadline": "2026-12-10",
            "priority": 5, "source_ref": "reminder:private-message-id",
        }
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", return_value='{"blocks":[]}') as api:
            agent.plan_with_ai([task], [{"day": "2026-12-04", "start": "2026-12-04T09:00:00+08:00", "end": "2026-12-04T10:00:00+08:00"}], {})
        payload = json.loads(api.call_args.args[0]["input"])
        self.assertEqual(payload["tasks"][0]["title"], "Personal admin reminder")
        self.assertNotIn("Private insurer account", api.call_args.args[0]["input"])
        self.assertNotIn("private-message-id", api.call_args.args[0]["input"])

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
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent.subprocess, "run", return_value=response), patch.object(agent.sys, "platform", "darwin"):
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
                self.assertIn("plan_today", brief)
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
                life_admin = agent.render(brief, page="/life-admin")
                self.assertIn("Weekly time plan", life_admin)
                self.assertNotIn("Import PDF", life_admin)
                self.assertNotIn("type='file'", life_admin)
                self.assertIn("Planner limits & AI", life_admin)
                self.assertIn("data-reminder-filters", life_admin)
                self.assertIn("data-reminder-list", life_admin)
                self.assertIn("data-reminder-clear", life_admin)

    def test_life_admin_reminders_render_filter_data_and_scroll_container(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                today = dt.date(2026, 12, 4)
                brief = agent.build_brief(today)
                brief["reminders"] = [
                    {
                        "id": "overdue-bill", "category": "bill", "status": "open",
                        "days_until_due": -2, "priority": "overdue", "date": "2026-12-02",
                        "title": "Electricity bill", "amount": "", "date_ambiguous": False,
                        "alternate_dates": [], "sender": "utility@example.org", "source": "EML",
                        "extraction_warning": "", "body": "Payment due.", "evidence_quote": "",
                    },
                    {
                        "id": "soon-renewal", "category": "renewal", "status": "done",
                        "days_until_due": 4, "priority": "due_soon", "date": "2026-12-08",
                        "title": "Policy renewal", "amount": "", "date_ambiguous": False,
                        "alternate_dates": [], "sender": "insurer@example.org", "source": "EML",
                        "extraction_warning": "", "body": "Renewal due.", "evidence_quote": "",
                    },
                    {
                        "id": "prepare-appointment", "category": "appointment", "status": "snoozed",
                        "days_until_due": 10, "priority": "upcoming", "date": "2026-12-14",
                        "title": "Clinic visit", "amount": "", "date_ambiguous": False,
                        "alternate_dates": [], "sender": "clinic@example.org", "source": "EML",
                        "extraction_warning": "", "body": "Appointment date.", "evidence_quote": "",
                    },
                ]
                markup = agent.render(brief, page="/life-admin")

        self.assertIn("class='reminder-scroll' role='region'", markup)
        self.assertIn("max-height:560px;overflow-y:auto", agent.STYLE)
        self.assertIn("data-type='bill' data-time='overdue' data-status='open'", markup)
        self.assertIn("data-type='renewal' data-time='due_soon' data-status='done'", markup)
        self.assertIn("data-type='appointment' data-time='prepare' data-status='snoozed'", markup)
        self.assertIn("Overdue", markup)
        self.assertIn("Due soon (0–7 days)", markup)
        self.assertIn("Prepare (8+ days)", markup)
        self.assertIn("No reminders match these filters.", markup)
        self.assertIn("filters.addEventListener('change', update)", markup)
        self.assertIn("data-reminder-clear", markup)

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
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent.subprocess, "run", return_value=response) as bridge, patch.object(agent.sys, "platform", "darwin"):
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
                if os.name != "nt":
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

    def test_reminder_states_persist_and_snoozed_items_leave_planner_pool(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "exercise_sessions_per_week": 0, "planner_use_ai": False,
                "life_admin_use_ai": False,
            }))
            today = agent.now().date()
            due_date = today + dt.timedelta(days=5)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                con = agent.db()
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("invoice-1", "billing@example.org", "Invoice", f"Payment due {due_date.isoformat()}", agent.now().isoformat(), "EML"))
                con.commit()
                con.close()
                reminder_id = agent.reminder_id("invoice-1", due_date)
                agent.set_reminder_state(reminder_id, "snooze_3d", today)
                brief = agent.build_brief(today)
                reminder = next(item for item in brief["reminders"] if item["id"] == reminder_id)
                self.assertEqual(reminder["status"], "snoozed")
                plan = agent.build_time_plan(today, use_ai=False)
                self.assertNotIn(f"reminder:{reminder_id}", {item["source_ref"] for item in plan["blocks"]})
                agent.set_reminder_state(reminder_id, "reopen", today)
                self.assertEqual(next(item for item in agent.build_brief(today)["reminders"] if item["id"] == reminder_id)["status"], "open")
                agent.set_reminder_state(reminder_id, "done", today)
                self.assertEqual(next(item for item in agent.build_brief(today)["reminders"] if item["id"] == reminder_id)["status"], "done")

    def test_eml_import_uses_message_body_without_reading_attachments(self):
        message = EmailMessage()
        message["From"] = "sender@example.org"
        message["To"] = "user@example.org"
        message["Subject"] = "Policy update"
        message["Date"] = agent.now().strftime("%a, %d %b %Y %H:%M:%S %z")
        message.set_content("Please review the policy update.")
        message.add_attachment(
            "Payment due 2099-12-31", subtype="plain", filename="notice.txt")
        message.add_attachment(
            b"Payment due 2099-12-31", maintype="application", subtype="pdf",
            filename="policy.pdf")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            eml_path = root / "policy.eml"
            eml_path.write_bytes(message.as_bytes())
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), \
                    patch.object(agent, "CONFIG", root / "config.json"):
                self.assertEqual(agent.import_eml(eml_path), 1)
                con = agent.db()
                imported = con.execute("select subject,body,source from mail").fetchone()
                self.assertEqual(imported["subject"], "Policy update")
                self.assertIn("Please review the policy update.", imported["body"])
                self.assertNotIn("2099-12-31", imported["body"])
                self.assertEqual(imported["source"], "EML")
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("legacy-pdf", "sender@example.org", "Invoice due",
                     f"Payment due {(agent.now().date() + dt.timedelta(days=2)).isoformat()}",
                     agent.now().isoformat(), "PDF"))
                tables = {row["name"] for row in con.execute(
                    "select name from sqlite_master where type='table'")}
                self.assertNotIn("pdf_imports", tables)
                con.close()
                brief = agent.build_brief(agent.now().date())
                self.assertEqual(brief["counts"]["mail"], 1)
                self.assertFalse(any(item["mail_id"] == "legacy-pdf" for item in brief["reminders"]))

    def test_gmail_sync_reads_body_text_without_downloading_attachments(self):
        body_text = "Payment due 2099-12-31"
        encoded_body = base64.urlsafe_b64encode(body_text.encode()).decode().rstrip("=")
        encoded_attachment = base64.urlsafe_b64encode(
            b"Payment due 2099-12-31").decode().rstrip("=")
        payload = {
            "mimeType": "multipart/mixed",
            "parts": [
                {"mimeType": "text/plain", "body": {"data": encoded_body}},
                {"mimeType": "text/plain", "filename": "notice.txt",
                 "body": {"data": encoded_attachment}},
                {"mimeType": "application/pdf", "filename": "policy.pdf",
                 "body": {"attachmentId": "attachment-1"}},
            ],
        }
        calls = []

        def fake_google_get(path, query=None):
            calls.append((path, query))
            if path.endswith("/messages"):
                return {"messages": [{"id": "message-1"}]}
            return {
                "payload": {
                    "headers": [
                        {"name": "From", "value": "sender@example.org"},
                        {"name": "Subject", "value": "Policy update"},
                    ],
                    **payload,
                },
                "internalDate": str(int(agent.now().timestamp() * 1000)),
            }

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), \
                    patch.object(agent, "google_get", side_effect=fake_google_get):
                agent.sync_gmail()
                con = agent.db()
                imported = con.execute("select subject,body,source from mail").fetchone()
                self.assertEqual(imported["subject"], "Policy update")
                self.assertEqual(imported["body"], body_text)
                self.assertEqual(imported["source"], "Gmail")
                con.close()
        self.assertFalse(any("/attachments/" in path for path, _ in calls))

    def test_time_plan_respects_calendar_deep_work_deadline_and_exercise_constraints(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "sleep_start": "23:30", "sleep_end": "07:30",
                "max_deep_work_hours_per_day": 4.0, "exercise_sessions_per_week": 3,
                "exercise_duration_mins": 45, "deadline_buffer_hours": 12,
                "life_admin_horizon_days": 30, "planner_use_ai": False,
            }))
            start_day = agent.now().date() + dt.timedelta(days=2)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                con = agent.db()
                con.execute("insert into events values(?,?,?,?,?)", (
                    "meeting", "Project meeting", f"{start_day + dt.timedelta(days=1)}T10:00:00+08:00",
                    f"{start_day + dt.timedelta(days=1)}T11:00:00+08:00", "ICS"))
                con.commit()
                con.close()
                agent.add_task("Report draft", "study", 180, (start_day + dt.timedelta(days=5)).isoformat(), 5)
                agent.add_task("Research notes", "work", 180, (start_day + dt.timedelta(days=5)).isoformat(), 4)
                result = agent.build_time_plan(start_day, use_ai=False)
                self.assertFalse(result["unplanned"])
                blocks = agent.plan_blocks_for(start_day)
                self.assertEqual(len([item for item in blocks if item["category"] == "exercise"]), 3)
                self.assertEqual(len({item["day"] for item in blocks if item["category"] == "exercise"}), 3)
                deep_work = {}
                for block in blocks:
                    start, end = agent.iso(block["start"]), agent.iso(block["end"])
                    if block["category"] in ("study", "work"):
                        deep_work[block["day"]] = deep_work.get(block["day"], 0) + int((end-start).total_seconds() // 60)
                        task = next(item for item in agent.planner_tasks() if item["id"] == block["source_ref"])
                        cutoff = dt.datetime.combine(
                            dt.date.fromisoformat(task["deadline"]), dt.time.min, end.tzinfo
                        ) - dt.timedelta(hours=12)
                        self.assertLessEqual(end, cutoff)
                    self.assertFalse(
                        start < dt.datetime.fromisoformat(f"{start_day + dt.timedelta(days=1)}T11:00:00+08:00")
                        and end > dt.datetime.fromisoformat(f"{start_day + dt.timedelta(days=1)}T10:00:00+08:00"))
                self.assertTrue(all(minutes <= 240 for minutes in deep_work.values()))
                health = agent.planner_health(
                    blocks, agent.planner_tasks(), agent.events_for_period(start_day), json.loads(settings_path.read_text()))
                self.assertEqual(health["exercise_sessions"], 3)
                self.assertEqual(health["exercise_target"], 3)
                self.assertEqual(health["deadline_buffer_violations"], 0)
                self.assertEqual(health["calendar_conflicts"], 0)

    def test_slipped_block_is_preserved_and_replanned_into_a_different_slot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "sleep_start": "23:30", "sleep_end": "07:30",
                "max_deep_work_hours_per_day": 4.0, "exercise_sessions_per_week": 0,
                "exercise_duration_mins": 45, "deadline_buffer_hours": 12,
                "life_admin_horizon_days": 30, "planner_use_ai": False,
            }))
            start_day = agent.now().date() + dt.timedelta(days=1)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                agent.add_task("Finish report", "study", 60, (start_day + dt.timedelta(days=2)).isoformat())
                agent.build_time_plan(start_day, use_ai=False)
                original = next(item for item in agent.plan_blocks_for(start_day) if item["category"] == "study")
                agent.update_plan_block(original["id"], "accept")
                agent.update_plan_block(original["id"], "slipped")
                replanned = agent.build_time_plan(start_day, use_ai=False)
                current = agent.plan_blocks_for(start_day)
                self.assertEqual(next(item for item in current if item["id"] == original["id"])["status"], "slipped")
                self.assertTrue(any(item["source_ref"] == original["source_ref"] and item["start"] != original["start"] for item in replanned["blocks"]))

    def test_calendar_conflicts_mark_accepted_blocks_slipped_and_replan(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "sleep_start": "23:30", "sleep_end": "07:30",
                "max_deep_work_hours_per_day": 4.0, "exercise_sessions_per_week": 0,
                "exercise_duration_mins": 45, "deadline_buffer_hours": 12,
                "life_admin_horizon_days": 30, "planner_use_ai": False,
            }))
            start_day = agent.now().date() + dt.timedelta(days=1)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                agent.add_task("Prepare slides", "work", 60, (start_day + dt.timedelta(days=3)).isoformat())
                agent.build_time_plan(start_day, use_ai=False)
                original = next(item for item in agent.plan_blocks_for(start_day) if item["category"] == "work")
                agent.update_plan_block(original["id"], "accept")
                con = agent.db()
                con.execute("insert into events values(?,?,?,?,?)", (
                    "new-event", "New meeting", original["start"], original["end"], "ICS"))
                con.commit()
                con.close()
                result = agent.replan_calendar_conflicts(start_day)
                self.assertEqual(result["slipped"], 1)
                stored = agent.plan_blocks_for(start_day)
                self.assertEqual(next(item for item in stored if item["id"] == original["id"])["status"], "slipped")
                self.assertTrue(any(item["source_ref"] == original["source_ref"] and item["start"] != original["start"] for item in result["blocks"]))

    def test_evaluation_templates_report_no_results_until_labeled(self):
        root = Path(agent.ROOT) / "evaluation"
        self.assertEqual(evaluation.evaluate_life_admin(root / "life_admin_labels.csv")["count"], 0)
        self.assertEqual(evaluation.evaluate_planner(root / "planner_cases.csv")["cases"], 0)

    def test_evaluation_reports_reminder_accuracy_and_planner_constraint_violations(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            life_path = root / "life.csv"
            with life_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "id", "subject", "body", "expected_reminders", "baseline_reminders", "agent_reminders"])
                writer.writeheader()
                writer.writerow({
                    "id": "sample-1", "subject": "Insurance renewal",
                    "body": "Renewal due 2026-12-10.", "expected_reminders": "renewal|2026-12-10",
                    "baseline_reminders": "renewal|2026-12-10", "agent_reminders": "",
                })
            metrics = evaluation.evaluate_life_admin(life_path)
            self.assertEqual(metrics["rule_only"]["true_reminders"], 1)
            self.assertEqual(metrics["baseline"]["precision"], 1.0)

            planner_path = root / "planner.csv"
            task = {"id": "task-1", "title": "Write report", "category": "study", "duration_mins": 60,
                    "deadline": "2026-12-05", "priority": 3}
            valid = {"task_id": "task-1", "day": "2026-12-01", "start": "2026-12-01T07:30:00+08:00",
                     "end": "2026-12-01T08:30:00+08:00", "category": "study"}
            conflicted = {**valid, "start": "2026-12-01T10:00:00+08:00", "end": "2026-12-01T11:00:00+08:00"}
            with planner_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "id", "day", "tasks_json", "events_json", "sleep_start", "sleep_end",
                    "max_deep_work_hours", "deadline_buffer_hours", "exercise_sessions_per_week",
                    "exercise_duration_mins", "timezone", "agent_blocks_json", "baseline_blocks_json"])
                writer.writeheader()
                writer.writerow({
                    "id": "case-1", "day": "2026-12-01", "tasks_json": json.dumps([task]),
                    "events_json": json.dumps([{"start": "2026-12-01T10:00:00+08:00", "end": "2026-12-01T11:00:00+08:00"}]),
                    "sleep_start": "23:30", "sleep_end": "07:30", "max_deep_work_hours": 4,
                    "deadline_buffer_hours": 12, "exercise_sessions_per_week": 1,
                    "exercise_duration_mins": 45, "timezone": "Asia/Singapore",
                    "agent_blocks_json": json.dumps([valid]), "baseline_blocks_json": json.dumps([conflicted]),
                })
            plan_metrics = evaluation.evaluate_planner(planner_path)
            self.assertEqual(plan_metrics["agent"]["slot_violations"], 0)
            self.assertEqual(plan_metrics["baseline"]["slot_violations"], 1)
            self.assertEqual(plan_metrics["agent"]["skipped_exercise_sessions"], 1)


if __name__ == "__main__":
    unittest.main()
