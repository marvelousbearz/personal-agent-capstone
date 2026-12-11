import datetime as dt
import base64
import csv
import html
import hashlib
import http.client
import io
import json
import os
import socket
import sqlite3
import subprocess
import threading
import urllib.parse
import urllib.error
import tempfile
import unittest
from pathlib import Path
from email.message import EmailMessage
from unittest.mock import patch

import evaluate as evaluation
import export_life_admin_comparison as life_admin_export
import personal_agent as agent
import run_life_admin_ai_comparison as ai_life_admin_export


def ai_json(*items):
    return json.dumps({"items": list(items)})


class CoreTests(unittest.TestCase):
    def setUp(self):
        agent.reset_companion_session()

    def test_openai_connection_prefers_ipv4_and_keeps_fallback(self):
        host = ("api.openai.com", 443)
        ipv4 = ("203.0.113.7", 443)
        resolved = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ipv4)]
        with patch.object(agent.socket, "getaddrinfo", return_value=resolved), patch.object(
                agent.socket, "create_connection", return_value=object()) as connect:
            agent._openai_connect(host, 25)
            self.assertEqual(connect.call_args.args[0], ipv4)

        def failing_ipv4(address, *args, **kwargs):
            if address == ipv4:
                raise OSError("IPv4 unavailable")
            return object()

        with patch.object(agent.socket, "getaddrinfo", return_value=resolved), patch.object(
                agent.socket, "create_connection", side_effect=failing_ipv4) as connect:
            agent._openai_connect(host, 25)
            self.assertEqual(connect.call_args.args[0], host)

    def test_companion_session_resets_and_removes_legacy_records(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                con = agent.db()
                con.executescript("""
                    create table tarot_readings(day text primary key, card_id text, reading text, created text);
                    create table pet(id integer primary key, species text, name text, adopted_at text);
                    create table pet_messages(id integer primary key, role text, body text, created_at text);
                    insert into tarot_readings values('2026-12-10', '01', '{}', 'now');
                    insert into pet values(1, 'cat', 'Old pet', 'now');
                    insert into pet_messages values(1, 'user', 'Old chat', 'now');
                """)
                con.close()
                agent.adopt_pet("fox", "New pet")
                agent.TAROT_SESSION["2026-12-10"] = {"card": agent.TAROT_CARDS[0], "reading": {}, "day": "2026-12-10"}
                self.assertIsNotNone(agent.get_pet()[0])
                self.assertIsNotNone(agent.get_daily_tarot("2026-12-10"))

                agent.reset_companion_session(clear_legacy=True)

                self.assertEqual(agent.get_pet(), (None, []))
                self.assertIsNone(agent.get_daily_tarot("2026-12-10"))
                con = agent.db()
                tables = {row[0] for row in con.execute("select name from sqlite_master where type='table'")}
                con.close()
                self.assertFalse({"tarot_readings", "pet", "pet_messages"} & tables)
                self.assertIn("events", tables)

    def test_planner_health_counts_generated_reminder_unplanned_tasks(self):
        unplanned = [
            {"id": "reminder-1", "title": "Pay rent", "category": "work",
             "duration_mins": 30, "deadline": "2026-12-12", "status": "open",
             "scheduled_minutes": 0, "reason": "No valid slot was available."},
            {"id": "reminder-2", "title": "Submit form", "category": "work",
             "duration_mins": 45, "deadline": "2026-12-13", "status": "open",
             "scheduled_minutes": 15, "reason": "Only part of this task fits."},
        ]
        health = agent.planner_health(
            [], [], [], {"max_deep_work_hours_per_day": 4,
                         "exercise_sessions_per_week": 0,
                         "deadline_buffer_hours": 12},
            unplanned)
        self.assertEqual(health["unscheduled_tasks"], 2)

    def test_planner_health_reports_constraint_statistics(self):
        tasks = [{
            "id": "work-1", "title": "Late report", "category": "work",
            "duration_mins": 300, "deadline": "2026-12-10",
            "priority": 5, "status": "open", "scheduling_mode": "beforehand",
            "min_lead_days": 1,
        }]
        blocks = [{
            "id": "block-1", "day": "2026-12-11",
            "start": "2026-12-11T09:00:00+08:00",
            "end": "2026-12-11T14:00:00+08:00",
            "reserved_start": "2026-12-11T09:00:00+08:00",
            "reserved_end": "2026-12-11T14:00:00+08:00",
            "category": "work", "title": "Late report",
            "task_id": "work-1", "block_type": "main", "status": "proposed",
        }]
        settings = {
            "max_deep_work_hours_per_day": 4,
            "exercise_sessions_per_week": 2,
            "deadline_buffer_hours": 12,
        }
        health = agent.planner_health(blocks, tasks, [], settings)
        self.assertEqual(health["overloaded_days"], ["2026-12-11"])
        self.assertEqual(health["work_after_deadline"], 1)
        self.assertEqual(health["skipped_exercise_blocks"], 2)

    def test_reminder_duration_fallbacks_and_ai_duration_validation(self):
        self.assertEqual(agent.reminder_duration_mins(0, "bill"), 30)
        self.assertEqual(agent.reminder_duration_mins(None, "appointment"), 45)
        self.assertEqual(agent.reminder_duration_mins(120, "appointment"), 120)

    def test_fullwidth_cjk_notice_is_grounded_and_resolved(self):
        row = {
            "subject": "账单提醒：金额 １２８．５０ 元，截止日期 ２０２６－１２－１５",
            "body": "您好！本期账单金额为１２８．５０元，请于２０２６－１２－１５前完成支付。",
            "received": "Thu, 10 Dec 2026 06:45:00 +0800",
        }
        analysis = agent.mail_analysis(row)
        self.assertIn(dt.date(2026, 12, 15), analysis["possible_dates"])

        extracted = {
            "email_type": "bill",
            "classification": "clear",
            "title": "Utility bill",
            "due_date": "2026-12-15",
            "amount": "１２８．５０",
            "duration_mins": 30,
            "confidence": 0.95,
            "evidence_quote": "２０２６－１２－１５",
            "reason": "",
        }
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                agent, "openai_text", return_value=json.dumps({"items": [extracted]})):
            items = agent.extract_admin_with_ai(row, analysis)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["due_date"], dt.date(2026, 12, 15))
        self.assertEqual(items[0]["amount"], "１２８．５０")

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

    def test_uncategorized_actionable_email_uses_others_and_urgency_tags(self):
        row = {
            "subject": "Please confirm your registration",
            "body": "Please respond by 2026-12-10.",
        }
        self.assertEqual(agent.life_admin_category(row), "others")
        self.assertEqual(
            agent.life_admin_category({"subject": "Lunch order", "body": "Delivered."}),
            "ignored",
        )
        analysis = agent.mail_analysis(row)
        ai_result = {
            "email_type": "others", "classification": "clear",
            "title": "Registration confirmation", "due_date": "2026-12-10",
            "amount": "", "confidence": 0.9,
            "evidence_quote": "Please respond by 2026-12-10.", "reason": "",
        }
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                agent, "openai_text", return_value=ai_json(ai_result)):
            self.assertEqual(agent.extract_admin_with_ai(row, analysis)[0]["email_type"], "others")
        today = dt.date(2026, 12, 4)
        self.assertEqual(agent.urgency_time_tag(today, today), "today")
        self.assertEqual(agent.urgency_time_tag(today - dt.timedelta(days=1), today), "overdue")
        self.assertEqual(agent.urgency_time_tag(today + dt.timedelta(days=1), today), "due_soon")
        self.assertEqual(agent.urgency_time_tag(today + dt.timedelta(days=8), today), "prepare")
        self.assertEqual(agent.urgency_time_tag(None, today), "prepare")
        self.assertEqual(agent.urgency_time_tag(today - dt.timedelta(days=1), today, "done"), "completed")

    def test_optional_ai_extraction_requires_grounded_date_and_amount(self):
        row = {
            "subject": "Policy renewal",
            "received": "2026-12-01T10:30:00+08:00",
            "body": "Renewal due Dec 10, 2026. Amount SGD 80.",
        }
        analysis = agent.mail_analysis(row)
        good = {
            "email_type": "renewal", "classification": "clear",
            "title": "Insurance renewal", "due_date": "2026-12-10",
            "amount": "SGD 80", "confidence": 0.9,
            "evidence_quote": "Renewal due Dec 10, 2026. Amount SGD 80.", "reason": "",
        }
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                agent, "openai_text", return_value=ai_json(good)) as api:
            self.assertEqual(agent.extract_admin_with_ai(row, analysis)[0]["title"], "Insurance renewal")
            sent_source = json.loads(api.call_args.args[0]["input"])["source"]
            self.assertIn("Date: 2026-12-01T10:30:00+08:00", sent_source)
            instructions = api.call_args.args[0]["instructions"]
            self.assertIn("one exact currency amount string", instructions)
            self.assertIn("leave amount empty", instructions)
        hallucinated = {**good, "amount": "SGD 800"}
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", return_value=ai_json(hallucinated)):
            with self.assertRaisesRegex(ValueError, "Invalid life-admin extraction fields"):
                agent.extract_admin_with_ai(row, analysis)

    def test_ai_extraction_stores_multiple_items_and_preserves_item_edits(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": False, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            today = agent.now().date()
            bill_date = today + dt.timedelta(days=3)
            response_date = today + dt.timedelta(days=6)
            bill_quote = f"Electricity bill of SGD 24.00 due {bill_date.isoformat()}."
            response_quote = f"Submit registration proof by {response_date.isoformat()}."
            body = f"{bill_quote} {response_quote}"
            bill = {
                "email_type": "bill", "classification": "clear",
                "title": "Electricity bill", "due_date": bill_date.isoformat(),
                "amount": "SGD 24.00", "confidence": 0.95,
                "evidence_quote": bill_quote, "reason": "",
            }
            other = {
                "email_type": "others", "classification": "clear",
                "title": "Submit registration proof", "due_date": response_date.isoformat(),
                "amount": "", "confidence": 0.9,
                "evidence_quote": response_quote, "reason": "",
            }
            with patch.object(agent, "DATA", root), patch.object(
                    agent, "DB", root / "test.sqlite3"), patch.object(
                    agent, "CONFIG", settings_path):
                con = agent.db()
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("multi", "sender@example.org", "Two actions", body,
                     agent.now().isoformat(), "EML"))
                con.commit()
                con.close()

                with patch.object(agent, "KEY_FILE", root / "API.txt"), patch.dict(
                        os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", return_value=ai_json(bill, other, bill)) as api:
                    summary = agent.recheck_admin_mail_with_ai("all")
                    first = agent.build_brief(today)
                self.assertEqual(api.call_count, 1)
                schema = api.call_args.args[0]["text"]["format"]["schema"]
                self.assertEqual(schema["properties"]["items"]["type"], "array")
                self.assertEqual(schema["required"], ["items"])
                self.assertIn("2 clear, 0 ambiguous, 0 ignored", summary)
                multi_entries = [
                    entry for entry in first["admin_entries"] if entry["mail_id"] == "multi"]
                self.assertEqual(len(multi_entries), 2)
                self.assertEqual(
                    {entry["date"] for entry in multi_entries},
                    {bill_date.isoformat(), response_date.isoformat()})
                self.assertEqual(
                    {entry["verification_status"] for entry in multi_entries},
                    {"clear checked by ai"})
                item_ids = {entry["item_id"] for entry in multi_entries}
                self.assertEqual(len(item_ids), 2)
                con = agent.db()
                self.assertEqual(con.execute(
                    "select count(*) from reminder_extraction_items where mail_id='multi'").fetchone()[0], 2)
                con.close()

                bill_entry = next(
                    entry for entry in multi_entries if entry["date"] == bill_date.isoformat())
                agent.save_admin_manual_edit(
                    "multi", "Human verified electricity bill", "bill",
                    bill_date.isoformat(), "SGD 24.00", "Confirmed with the provider.",
                    "open", item_id=bill_entry["item_id"])
                with patch.object(agent, "KEY_FILE", root / "API.txt"), patch.dict(
                        os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", return_value=ai_json(bill, other)):
                    agent.recheck_admin_mail_with_ai("all")
                edited = [
                    entry for entry in agent.build_brief(today)["admin_entries"]
                    if entry["mail_id"] == "multi"]
                edited_bill = next(entry for entry in edited if entry["item_id"] == bill_entry["item_id"])
                self.assertEqual(edited_bill["verification_status"], "human edited")
                self.assertEqual(edited_bill["title"], "Human verified electricity bill")
                self.assertEqual(edited_bill["manual_notes"], "Confirmed with the provider.")

                markup = agent.render(agent.build_brief(today), page="/life-admin")
                self.assertIn("name='item_id'", markup)
                self.assertIn("Human verified electricity bill", markup)
                self.assertIn("Submit registration proof", markup)

                plan = agent.build_time_plan(today, use_ai=False)
                planned_refs = {item["source_ref"] for item in plan["blocks"]}
                other_item_id = next(
                    entry["item_id"] for entry in edited
                    if entry["date"] == response_date.isoformat())
                self.assertIn(
                    f"reminder:{agent.reminder_id('multi', bill_date, item_id=bill_entry['item_id'])}",
                    planned_refs)
                self.assertIn(
                    f"reminder:{agent.reminder_id('multi', response_date, item_id=other_item_id)}",
                    planned_refs)

    def test_ai_empty_items_are_valid_and_can_be_manually_promoted(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": False, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            today = agent.now().date()
            deadline = today + dt.timedelta(days=4)
            with patch.object(agent, "DATA", root), patch.object(
                    agent, "DB", root / "test.sqlite3"), patch.object(
                    agent, "CONFIG", settings_path):
                con = agent.db()
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("empty", "sender@example.org", "Account update",
                     "Your profile was updated.", agent.now().isoformat(), "EML"))
                con.commit()
                con.close()
                with patch.object(agent, "KEY_FILE", root / "API.txt"), patch.dict(
                        os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", return_value=ai_json()):
                    summary = agent.recheck_admin_mail_with_ai("all")
                self.assertIn("0 clear, 0 ambiguous, 0 ignored", summary)
                brief = agent.build_brief(today)
                self.assertEqual(brief["reminders"], [])
                entry = next(item for item in brief["admin_entries"] if item["mail_id"] == "empty")
                self.assertEqual(entry["classification"], "ignored")
                self.assertEqual(entry["verification_status"], "ignored checked by ai")
                self.assertTrue(entry["item_id"])
                agent.save_admin_manual_edit(
                    "empty", "Manually added deadline", "others", deadline.isoformat(),
                    "", "Added after reviewing the source.", "open", item_id=entry["item_id"])
                edited = agent.build_brief(today)
                entry = next(item for item in edited["admin_entries"] if item["mail_id"] == "empty")
                self.assertEqual(entry["verification_status"], "human edited")
                self.assertEqual(entry["date"], deadline.isoformat())
                self.assertEqual(len(edited["reminders"]), 1)

    def test_auto_ai_extraction_can_split_same_deadline_actions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": True, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            today = agent.now().date()
            deadline = today + dt.timedelta(days=5)
            bill_quote = f"Electricity bill due {deadline.isoformat()}."
            form_quote = f"Submit the registration form by {deadline.isoformat()}."
            body = f"{bill_quote} {form_quote}"
            items = [
                {
                    "email_type": "bill", "classification": "clear",
                    "title": "Electricity bill", "due_date": deadline.isoformat(),
                    "amount": "", "confidence": 0.9,
                    "evidence_quote": bill_quote, "reason": "",
                },
                {
                    "email_type": "others", "classification": "clear",
                    "title": "Submit registration form", "due_date": deadline.isoformat(),
                    "amount": "", "confidence": 0.9,
                    "evidence_quote": form_quote, "reason": "",
                },
            ]
            with patch.object(agent, "DATA", root), patch.object(
                    agent, "DB", root / "test.sqlite3"), patch.object(
                    agent, "CONFIG", settings_path):
                con = agent.db()
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("same-day", "sender@example.org", "Electricity bill and form",
                     body, agent.now().isoformat(), "EML"))
                con.commit()
                con.close()
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", return_value=ai_json(*items)) as api:
                    brief = agent.build_brief(today, use_ai_extract=True)
                self.assertEqual(api.call_count, 1)
                entries = [item for item in brief["admin_entries"] if item["mail_id"] == "same-day"]
                self.assertEqual(len(entries), 2)
                self.assertEqual({item["date"] for item in entries}, {deadline.isoformat()})
                self.assertEqual(len({item["item_id"] for item in entries}), 2)

    def test_auto_ai_extraction_falls_back_to_code_with_clear_notice(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": True, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            today = agent.now().date()
            deadline = today + dt.timedelta(days=4)
            with patch.object(agent, "DATA", root), patch.object(
                    agent, "DB", root / "test.sqlite3"), patch.object(
                    agent, "CONFIG", settings_path), patch.object(
                    agent, "KEY_FILE", root / "missing_API.txt"):
                con = agent.db()
                con.executemany("insert into mail values(?,?,?,?,?,?)", [
                    ("missing-key", "sender@example.org", "Electricity bill",
                     f"Payment due {deadline.isoformat()}", agent.now().isoformat(), "EML"),
                    ("invalid-schema", "sender@example.org", "Internet bill",
                     f"Payment due {deadline.isoformat()}", agent.now().isoformat(), "EML"),
                ])
                con.commit()
                con.close()
                with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
                    missing_key = agent.build_brief(today, use_ai_extract=True)
                missing = next(item for item in missing_key["reminders"] if item["mail_id"] == "missing-key")
                self.assertIn("configure OPENAI_API_KEY", missing["extraction_warning"])
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", return_value=json.dumps({"email_type": "bill"})):
                    invalid = agent.build_brief(today, use_ai_extract=True)
                fallback = next(item for item in invalid["reminders"] if item["mail_id"] == "invalid-schema")
                self.assertIn("AI extraction unavailable", fallback["extraction_warning"])
                self.assertEqual(fallback["verification_status"], "clear checked by code")

    def test_relative_dates_are_resolved_from_email_date_and_accepted_by_ai_format(self):
        row = {
            "subject": "Confirm appointment",
            "received": "2026-12-09T09:30:00+08:00",
            "body": "Please confirm next Friday.",
        }
        analysis = agent.mail_analysis(row)
        self.assertEqual(analysis["dates"], [dt.date(2026, 12, 11)])
        self.assertIn(dt.date(2026, 12, 11), analysis["possible_dates"])
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        sqlite_row = con.execute(
            "select ? as subject, ? as body, ? as received",
            (row["subject"], row["body"], row["received"]),
        ).fetchone()
        self.assertEqual(
            agent.mail_analysis(sqlite_row)["dates"], [dt.date(2026, 12, 11)])
        con.close()
        ai_result = {
            "email_type": "appointment", "classification": "clear",
            "title": "Confirm appointment", "due_date": "2026-12-11",
            "amount": "", "confidence": 0.9,
            "evidence_quote": "Please confirm next Friday.", "reason":
            "Resolved next Friday from the 2026-12-09 email Date.",
        }
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                agent, "openai_text", return_value=ai_json(ai_result)):
            result = agent.extract_admin_with_ai(row, analysis)
        self.assertEqual(result[0]["due_date"], dt.date(2026, 12, 11))

    def test_yearless_month_dates_are_resolved_from_email_date(self):
        row = {
            "subject": "Gym renewal",
            "received": "2026-12-09T09:30:00+08:00",
            "body": "Your fee will be billed on 17 Dec unless you freeze by next week.",
        }
        analysis = agent.mail_analysis(row)
        self.assertIn(dt.date(2026, 12, 17), analysis["possible_dates"])

        chinese_row = {
            "subject": "里程到期",
            "received": "2026-12-08T09:30:00+08:00",
            "body": "奖励里程将于 12月31日 到期失效。",
        }
        chinese_analysis = agent.mail_analysis(chinese_row)
        self.assertIn(dt.date(2026, 12, 31), chinese_analysis["possible_dates"])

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
                "email_type": "renewal", "classification": "clear",
                "title": "Policy renewal", "due_date": due_date.isoformat(),
                "amount": "", "confidence": 0.9, "evidence_quote": f"renewal due {due_date.isoformat()}",
                "reason": "",
            }
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                con = agent.db()
                con.execute("insert into mail values(?,?,?,?,?,?)", (
                    "policy", "insurer@example.org", "Insurance notice", body, agent.now().isoformat(), "EML"))
                con.commit()
                con.close()
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", return_value=ai_json(row)) as api:
                    first = agent.build_brief(today, use_ai_extract=True)
                    second = agent.build_brief(today)
                self.assertEqual(api.call_count, 1)
                self.assertEqual([item["date"] for item in first["reminders"]], [due_date.isoformat()])
                self.assertEqual([item["date"] for item in second["reminders"]], [due_date.isoformat()])
                self.assertEqual(first["review_needed"], [])
                self.assertEqual(second["review_needed"], [])
                plan = agent.build_time_plan(today, use_ai=False)
                self.assertIn(f"reminder:{first['reminders'][0]['id']}", {
                    item["source_ref"] for item in plan["blocks"]})
                settings_path.write_text(json.dumps({"timezone": "Asia/Singapore", "life_admin_use_ai": False}))
                disabled = agent.build_brief(today)
                self.assertEqual(disabled["reminders"], [])
                self.assertEqual(
                    next(item for item in disabled["admin_entries"] if item["mail_id"] == "policy")["classification"],
                    "ambiguous",
                )

    def test_ai_review_resolution_and_ambiguity_reason_persist(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": True, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            today = agent.now().date()
            ambiguous = {
                "email_type": "others", "classification": "ambiguous",
                "title": "", "due_date": "", "amount": "",
                "confidence": 0.0, "evidence_quote": "",
                "reason": "The date could mean November 12 or December 11.",
            }
            not_actionable = {
                "email_type": "ignored", "classification": "ignored",
                "title": "", "due_date": "", "amount": "",
                "confidence": 0.0, "evidence_quote": "", "reason": "No actionable notice found.",
            }
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                con = agent.db()
                con.executemany("insert into mail values(?,?,?,?,?,?)", [
                    ("ambiguous", "insurer@example.org", "Insurance renewal", "Renewal due 11/12/2026", agent.now().isoformat(), "EML"),
                    ("irrelevant", "updates@example.org", "Renewal update", "Renewal notice; please review your account. No due date is provided.", agent.now().isoformat(), "EML"),
                ])
                con.commit()
                con.close()
                def classify_notice(payload):
                    source = json.loads(payload["input"])["source"]
                    return ai_json(ambiguous if "11/12/2026" in source else not_actionable)
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", side_effect=classify_notice) as api:
                    first = agent.build_brief(today, use_ai_extract=True)
                    second = agent.build_brief(today)

            self.assertEqual(api.call_count, 2)
            self.assertEqual([item["mail_id"] for item in first["review_needed"]], ["ambiguous"])
            self.assertEqual(
                first["review_needed"][0]["reason"],
                "AI also found this notice ambiguous: The date could mean November 12 or December 11.")
            self.assertEqual(second["review_needed"], first["review_needed"])
            self.assertEqual(first["reminders"], [])

    def test_admin_reminder_verification_persists_and_ai_overrides_code(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": False, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            today = agent.now().date()
            due_date = today + dt.timedelta(days=5)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                con = agent.db()
                con.executemany("insert into mail values(?,?,?,?,?,?)", [
                    ("clear", "utility@example.org", "Electricity bill", f"Payment due {due_date.isoformat()}", agent.now().isoformat(), "EML"),
                    ("ambiguous", "insurer@example.org", "Insurance renewal", "Renewal due 11/12/2026", agent.now().isoformat(), "EML"),
                    ("ignored", "updates@example.org", "Lunch order delivered", "Your food order was delivered.", agent.now().isoformat(), "EML"),
                ])
                con.commit()
                con.close()

                brief = agent.build_brief(today)
                initial = {item["mail_id"]: item for item in brief["admin_entries"]}
                self.assertEqual(initial["clear"]["verification_status"], "clear checked by code")
                self.assertEqual(initial["ambiguous"]["verification_status"], "ambiguous checked by code")
                self.assertEqual(initial["ignored"]["verification_status"], "ignored checked by code")
                self.assertEqual(len(initial), 3)

                markup = agent.render(brief, page="/life-admin")
                self.assertIn("Admin reminders", markup)
                self.assertNotIn(">Review needed</h2>", markup)
                self.assertIn("class='ambiguous-warning' role='alert'", markup)
                self.assertIn("Recheck ambiguous by AI", markup)
                self.assertIn("Recheck code-checked by AI", markup)
                self.assertIn("Recheck all by AI", markup)
                self.assertIn("clear checked by code", markup)
                self.assertIn("ambiguous checked by code", markup)
                self.assertIn("ignored checked by code", markup)
                self.assertIn("name='csrf' value='" + agent.CSRF + "'", markup)
                self.assertIn("name='page' value='/life-admin'", markup)
                self.assertEqual(agent.verification_label("", ""), "not verified")

                ai_clear = {
                    "email_type": "renewal", "classification": "clear",
                    "title": "Insurance renewal",
                    "due_date": "2026-12-11", "amount": "", "confidence": 0.9,
                    "evidence_quote": "Renewal due 11/12/2026", "reason": "",
                }
                with patch.object(agent, "KEY_FILE", root / "API.txt"), patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", return_value=ai_json(ai_clear)) as api:
                    note = agent.recheck_admin_mail_with_ai("ambiguous")
                self.assertEqual(api.call_count, 1)
                self.assertIn("1 clear, 0 ambiguous, 0 ignored", note)

                after_ambiguous = {item["mail_id"]: item for item in agent.build_brief(today)["admin_entries"]}
                self.assertEqual(after_ambiguous["ambiguous"]["verification_status"], "clear checked by ai")
                self.assertEqual(after_ambiguous["clear"]["verification_status"], "clear checked by code")
                self.assertEqual(after_ambiguous["ignored"]["verification_status"], "ignored checked by code")
                markup = agent.render(agent.build_brief(today), page="/life-admin")
                self.assertNotIn("class='ambiguous-warning' role='alert'", markup)
                self.assertNotIn("Recheck ambiguous by AI", markup)
                self.assertIn("Recheck code-checked by AI", markup)

                ai_ignored = {
                    "email_type": "ignored", "classification": "ignored",
                    "title": "", "due_date": "", "amount": "",
                    "confidence": 0.95, "evidence_quote": "", "reason": "No actionable notice.",
                }
                def all_result(payload):
                    source = payload["input"]
                    if "Lunch order delivered" in source:
                        return ai_json(ai_ignored)
                    if "Electricity bill" in source:
                        return ai_json({
                            **ai_clear, "email_type": "bill", "title": "Electricity bill",
                            "due_date": due_date.isoformat(),
                            "evidence_quote": f"Payment due {due_date.isoformat()}",
                        })
                    return ai_json(ai_clear)
                with patch.object(agent, "KEY_FILE", root / "API.txt"), patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", side_effect=all_result) as api:
                    note = agent.recheck_admin_mail_with_ai("code")
                self.assertEqual(api.call_count, 2)
                self.assertIn("1 clear, 0 ambiguous, 1 ignored", note)
                code_rechecked = {item["mail_id"]: item for item in agent.build_brief(today)["admin_entries"]}
                self.assertEqual(code_rechecked["ambiguous"]["verification_status"], "clear checked by ai")
                self.assertEqual(code_rechecked["clear"]["verification_status"], "clear checked by ai")
                self.assertEqual(code_rechecked["ignored"]["verification_status"], "ignored checked by ai")

                with patch.object(agent, "KEY_FILE", root / "API.txt"), patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", side_effect=all_result) as api:
                    note = agent.recheck_admin_mail_with_ai("all")
                self.assertEqual(api.call_count, 3)
                self.assertIn("2 clear, 0 ambiguous, 1 ignored", note)

                final = {item["mail_id"]: item for item in agent.build_brief(today)["admin_entries"]}
                self.assertEqual(final["clear"]["verification_status"], "clear checked by ai")
                self.assertEqual(final["ambiguous"]["verification_status"], "clear checked by ai")
                self.assertEqual(final["ignored"]["verification_status"], "ignored checked by ai")
                markup = agent.render(agent.build_brief(today), page="/life-admin")
                self.assertNotIn("Recheck code-checked by AI", markup)
                self.assertIn("Recheck all by AI", markup)
                con = agent.db()
                con.execute(
                    "update mail set body=? where id='ignored'",
                    (f"Insurance renewal due {due_date.isoformat()}",))
                con.commit()
                con.close()
                changed = {item["mail_id"]: item for item in agent.build_brief(today)["admin_entries"]}
                self.assertEqual(changed["ignored"]["verification_status"], "clear checked by code")

    def test_manual_admin_edit_persists_and_overrides_automated_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": False, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            today = agent.now().date()
            deadline = today + dt.timedelta(days=4)
            with patch.object(agent, "DATA", root), patch.object(
                    agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                con = agent.db()
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("manual", "sender@example.org", "Policy renewal",
                     "Renewal date 11/12/2026.", agent.now().isoformat(), "EML"))
                con.commit()
                con.close()

                initial = agent.build_brief(today)
                self.assertEqual(
                    initial["admin_entries"][0]["verification_status"],
                    "ambiguous checked by code",
                )
                agent.save_admin_manual_edit(
                    "manual", "Manual renewal reminder", "others", deadline.isoformat(),
                    "SGD 42", "Confirmed with the provider.", "open")
                edited = agent.build_brief(today)
                entry = edited["admin_entries"][0]
                self.assertEqual(entry["verification_status"], "human edited")
                self.assertEqual(entry["email_type"], "others")
                self.assertEqual(entry["date"], deadline.isoformat())
                self.assertEqual(entry["amount"], "SGD 42")
                self.assertEqual(entry["manual_notes"], "Confirmed with the provider.")
                self.assertEqual(entry["title"], "Manual renewal reminder")
                self.assertEqual(edited["reminders"][0]["verification_status"], "human edited")

                markup = agent.render(edited, page="/life-admin")
                self.assertIn("admin-edit-toggle", markup)
                self.assertIn("✎", markup)
                self.assertIn("reminder-card-header", markup)
                self.assertIn("reminder-card-content", markup)
                self.assertIn(".reminder-card-header>.admin-edit", agent.STYLE)
                self.assertIn("flex-shrink", agent.STYLE)
                self.assertIn("human edited", markup)
                self.assertIn("name='email_type'", markup)
                self.assertIn("name='notes'", markup)

                con = agent.db()
                con.execute(
                    "update mail set body='Renewal due 2026-12-30' where id='manual'")
                con.commit()
                check_before_recheck = con.execute(
                    "select method,classification from mail_checks where mail_id='manual'").fetchone()
                con.close()
                changed_source = agent.build_brief(today)
                self.assertEqual(changed_source["admin_entries"][0]["verification_status"], "human edited")
                self.assertEqual(changed_source["admin_entries"][0]["date"], deadline.isoformat())
                self.assertEqual(tuple(check_before_recheck), ("code", "ambiguous"))

                with patch.object(agent, "KEY_FILE", root / "API.txt"), patch.dict(
                        os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text") as api:
                    self.assertIn(
                        "No email entries match",
                        agent.recheck_admin_mail_with_ai("all"))
                api.assert_not_called()
                agent.set_reminder_state(
                    agent.reminder_id("manual", deadline), "done", today)
                completed = agent.build_brief(today)
                self.assertEqual(completed["admin_entries"][0]["status"], "done")
                self.assertEqual(completed["admin_entries"][0]["verification_status"], "human edited")

    def test_manual_admin_edit_route_enforces_csrf_and_prg_redirect(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": False, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            server_box = {}
            ready = threading.Event()

            class CaptureServer(agent.ThreadingHTTPServer):
                def __init__(self, *args, **kwargs):
                    super().__init__(*args, **kwargs)
                    server_box["server"] = self
                    ready.set()

            with patch.object(agent, "DATA", root), patch.object(
                    agent, "DB", root / "test.sqlite3"), patch.object(
                    agent, "CONFIG", settings_path), patch.object(
                    agent, "ThreadingHTTPServer", CaptureServer):
                con = agent.db()
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("edit-route", "sender@example.org", "Notice", "Please review.",
                     agent.now().isoformat(), "EML"))
                item_deadline = agent.now().date() + dt.timedelta(days=3)
                item_body = f"Submit the form by {item_deadline.isoformat()}."
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("item-route", "sender@example.org", "Form deadline", item_body,
                     agent.now().isoformat(), "EML"))
                source_hash = hashlib.sha256(
                    ("Form deadline" + "\0" + item_body).encode()).hexdigest()
                con.execute(
                    "insert into reminder_extraction_items "
                    "(item_id,mail_id,source_hash,item_index,category,email_type,classification,"
                    "title,due_date,amount,confidence,evidence_quote,reason,updated_at) "
                    "values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("route-item", "item-route", source_hash, 0, "others", "others",
                     "clear", "Submit the form", item_deadline.isoformat(), "", 0.9,
                     f"Submit the form by {item_deadline.isoformat()}.", "", agent.now().isoformat()))
                agent.save_mail_check(
                    con, "item-route", source_hash, "ai", "clear", user_requested=True)
                con.commit()
                con.close()
                server_thread = threading.Thread(target=agent.serve, args=(0,), daemon=True)
                server_thread.start()
                self.assertTrue(ready.wait(3))
                server = server_box["server"]
                try:
                    values = {
                        "page": "/life-admin", "mail_id": "edit-route",
                        "title": "Manually entered bill", "email_type": "bill",
                        "due_date": (agent.now().date() + dt.timedelta(days=2)).isoformat(),
                        "amount": "USD 18", "notes": "Verified by phone.",
                        "status": "done", "snoozed_until": "",
                    }

                    def post_edit(form_values, csrf):
                        connection = http.client.HTTPConnection(
                            "127.0.0.1", server.server_port, timeout=3)
                        connection.request(
                            "POST", "/edit-admin-reminder",
                            body=urllib.parse.urlencode({**form_values, "csrf": csrf}),
                            headers={"Content-Type": "application/x-www-form-urlencoded"})
                        response = connection.getresponse()
                        result = (response.status, response.getheader("Location"))
                        response.read()
                        connection.close()
                        return result

                    self.assertEqual(post_edit(values, "invalid")[0], 403)
                    status, location = post_edit(values, agent.CSRF)
                    self.assertEqual(status, 303)
                    self.assertTrue(location.startswith("/life-admin?notice="))
                    connection = http.client.HTTPConnection(
                        "127.0.0.1", server.server_port, timeout=3)
                    connection.request("GET", location)
                    response = connection.getresponse()
                    page = response.read().decode("utf-8")
                    connection.close()
                    self.assertEqual(response.status, 200)
                    self.assertIn("Manually entered bill", page)
                    self.assertIn("human edited", page)
                    self.assertIn("Verified by phone.", page)
                    self.assertIn("data-status='done'", page)
                    con = agent.db()
                    saved = con.execute(
                        "select title,email_type,due_date,amount,notes,status "
                        "from reminder_manual_edits where mail_id='edit-route'").fetchone()
                    con.close()
                    self.assertEqual(tuple(saved), (
                        "Manually entered bill", "bill", values["due_date"],
                        "USD 18", "Verified by phone.", "done"))
                    item_values = {
                        "page": "/life-admin", "mail_id": "item-route", "item_id": "route-item",
                        "title": "Manually verified form task", "email_type": "others",
                        "due_date": item_deadline.isoformat(), "amount": "",
                        "notes": "Checked by hand.", "status": "open", "snoozed_until": "",
                    }
                    status, item_location = post_edit(item_values, agent.CSRF)
                    self.assertEqual(status, 303)
                    self.assertTrue(item_location.startswith("/life-admin?notice="))
                    con = agent.db()
                    item_edit = con.execute(
                        "select title,email_type,due_date,notes from reminder_item_manual_edits "
                        "where item_id='route-item'").fetchone()
                    con.close()
                    self.assertEqual(tuple(item_edit), (
                        "Manually verified form task", "others",
                        item_deadline.isoformat(), "Checked by hand."))
                finally:
                    server.shutdown()
                    server.server_close()
                    server_thread.join(3)

    def test_admin_ai_recheck_errors_do_not_change_check_state(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": False, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                con = agent.db()
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("notice", "sender@example.org", "Policy renewal", "Renewal due 2026-12-20", agent.now().isoformat(), "EML"))
                con.commit()
                con.close()
                agent.build_brief()
                with patch.object(agent, "KEY_FILE", root / "missing_API.txt"), patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
                    with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"):
                        agent.recheck_admin_mail_with_ai("all")

                error = urllib.error.HTTPError(
                    "https://api.openai.com/v1/responses", 503, "Unavailable", {},
                    io.BytesIO(b'{"error":{"message":"unavailable"}}'))
                with patch.object(agent, "KEY_FILE", root / "missing_API.txt"), patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", side_effect=error):
                    with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
                        agent.recheck_admin_mail_with_ai("all")

                con = agent.db()
                check = con.execute("select method,classification from mail_checks where mail_id='notice'").fetchone()
                messages = con.execute("select count(*) from mail").fetchone()[0]
                events = con.execute("select count(*) from events").fetchone()[0]
                con.close()
                self.assertEqual(tuple(check), ("code", "clear"))
                self.assertEqual(messages, 1)
                self.assertEqual(events, 0)

    def test_ai_recheck_code_scope_keeps_successes_when_one_message_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": False, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            today = agent.now().date()
            due_date = today + dt.timedelta(days=5)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                con = agent.db()
                con.executemany("insert into mail values(?,?,?,?,?,?)", [
                    ("success", "billing@example.org", "Electricity bill", f"Payment due {due_date.isoformat()}", agent.now().isoformat(), "EML"),
                    ("failure", "insurer@example.org", "Insurance renewal", f"Renewal due {due_date.isoformat()}", agent.now().isoformat(), "EML"),
                ])
                con.commit()
                con.close()
                agent.build_brief(today)

                api_error = urllib.error.HTTPError(
                    "https://api.openai.com/v1/responses", 503, "Unavailable", {},
                    io.BytesIO(b'{"error":{"message":"unavailable"}}'))
                ai_clear = {
                    "email_type": "bill", "classification": "clear",
                    "title": "Electricity bill",
                    "due_date": due_date.isoformat(), "amount": "", "confidence": 0.9,
                    "evidence_quote": f"Payment due {due_date.isoformat()}", "reason": "",
                }
                def check_one(payload):
                    if "Insurance renewal" in payload["input"]:
                        raise api_error
                    return ai_json(ai_clear)

                with patch.object(agent, "KEY_FILE", root / "API.txt"), patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", side_effect=check_one) as api:
                    with self.assertRaisesRegex(RuntimeError, "1 email\\(s\\) failed.*HTTP 503"):
                        agent.recheck_admin_mail_with_ai("code")

                self.assertEqual(api.call_count, 2)
                con = agent.db()
                checks = {
                    row["mail_id"]: (row["method"], row["classification"])
                    for row in con.execute("select mail_id,method,classification from mail_checks")
                }
                con.close()
                self.assertEqual(checks["success"], ("ai", "clear"))
                self.assertEqual(checks["failure"], ("code", "clear"))

    def test_explicit_ai_ignored_result_overrides_email_planner_task(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": False, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            today = agent.now().date()
            due_date = today + dt.timedelta(days=5)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(agent, "CONFIG", settings_path):
                con = agent.db()
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("promo", "marketing@example.org", "Voucher expiry", f"Payment discount expires {due_date.isoformat()}", agent.now().isoformat(), "EML"))
                con.commit()
                con.close()

                brief = agent.build_brief(today)
                self.assertEqual(brief["admin_entries"][0]["verification_status"], "clear checked by code")
                source_ref = f"reminder:{agent.reminder_id('promo', due_date)}"
                before = agent.build_time_plan(today, use_ai=False)
                self.assertIn(source_ref, {item["source_ref"] for item in before["blocks"]})

                ignored = {
                    "email_type": "ignored", "classification": "ignored",
                    "title": "", "due_date": "", "amount": "",
                    "confidence": 0.9, "evidence_quote": "", "reason": "Marketing offer, not an actual bill.",
                }
                with patch.object(agent, "KEY_FILE", root / "API.txt"), patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", return_value=ai_json(ignored)):
                    agent.recheck_admin_mail_with_ai("all")

                after = agent.build_brief(today)
                self.assertEqual(after["admin_entries"][0]["verification_status"], "ignored checked by ai")
                self.assertEqual(after["reminders"], [])
                replanned = agent.build_time_plan(today, use_ai=False)
                self.assertNotIn(source_ref, {item["source_ref"] for item in replanned["blocks"]})

    def test_admin_ai_recheck_route_enforces_csrf_and_redirects_to_life_admin(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": False, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            server_box = {}
            ready = threading.Event()

            class CaptureServer(agent.ThreadingHTTPServer):
                def __init__(self, *args, **kwargs):
                    super().__init__(*args, **kwargs)
                    server_box["server"] = self
                    ready.set()

            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), patch.object(
                    agent, "CONFIG", settings_path), patch.object(agent, "KEY_FILE", root / "missing_API.txt"), patch.object(
                    agent, "ThreadingHTTPServer", CaptureServer):
                con = agent.db()
                con.execute(
                    "insert into mail values(?,?,?,?,?,?)",
                    ("ignored", "sender@example.org", "Lunch order", "Order delivered.", agent.now().isoformat(), "EML"))
                con.commit()
                con.close()

                server_thread = threading.Thread(target=agent.serve, args=(0,), daemon=True)
                server_thread.start()
                self.assertTrue(ready.wait(3))
                server = server_box["server"]
                try:
                    def post_form(values):
                        connection = http.client.HTTPConnection(
                            "127.0.0.1", server.server_port, timeout=3)
                        connection.request(
                            "POST", "/recheck-mail-ai",
                            body=urllib.parse.urlencode(values),
                            headers={"Content-Type": "application/x-www-form-urlencoded"})
                        response = connection.getresponse()
                        result = (response.status, response.getheader("Location"), response.read())
                        connection.close()
                        return result

                    base_form = {"page": "/life-admin", "scope": "all"}
                    status, _, _ = post_form({**base_form, "csrf": "invalid"})
                    self.assertEqual(status, 403)

                    with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
                        status, no_key_location, _ = post_form({**base_form, "csrf": agent.CSRF})
                    self.assertEqual(status, 303)
                    self.assertTrue(no_key_location.startswith("/life-admin?notice="))
                    connection = http.client.HTTPConnection(
                        "127.0.0.1", server.server_port, timeout=3)
                    connection.request("GET", no_key_location)
                    response = connection.getresponse()
                    no_key_page = response.read().decode("utf-8")
                    connection.close()
                    self.assertEqual(response.status, 200)
                    self.assertIn("Configure OPENAI_API_KEY", no_key_page)
                    self.assertIn("class='notice error'", no_key_page)

                    ignored = {
                        "email_type": "ignored", "classification": "ignored",
                        "title": "", "due_date": "", "amount": "",
                        "confidence": 0.9, "evidence_quote": "", "reason": "No actionable notice.",
                    }
                    with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                            agent, "openai_text", return_value=ai_json(ignored)) as api:
                        status, location, _ = post_form({**base_form, "csrf": agent.CSRF})
                    self.assertEqual(api.call_count, 1)
                    self.assertEqual(status, 303)
                    self.assertTrue(location.startswith("/life-admin?notice="))

                    error = urllib.error.HTTPError(
                        "https://api.openai.com/v1/responses", 503, "Unavailable", {},
                        io.BytesIO(b'{"error":{"message":"unavailable"}}'))
                    with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                            agent, "openai_text", side_effect=error):
                        status, error_location, _ = post_form({**base_form, "csrf": agent.CSRF})
                    self.assertEqual(status, 303)
                    self.assertTrue(error_location.startswith("/life-admin?notice="))

                    connection = http.client.HTTPConnection(
                        "127.0.0.1", server.server_port, timeout=3)
                    connection.request("GET", error_location)
                    response = connection.getresponse()
                    page = response.read().decode("utf-8")
                    connection.close()
                    self.assertEqual(response.status, 200)
                    self.assertIn("HTTP 503", page)
                    self.assertIn("class='notice error'", page)
                finally:
                    server.shutdown()
                    server.server_close()
                    server_thread.join(3)

    def test_existing_reminder_extraction_table_migrates_reason_and_email_type(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            database = root / "test.sqlite3"
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", database):
                legacy = sqlite3.connect(database)
                legacy.execute(
                    "create table reminder_extractions(mail_id text primary key,source_hash text not null,"
                    "category text not null,title text not null,due_date text,amount text,confidence real,"
                    "evidence_quote text,updated_at text not null)")
                legacy.execute(
                    "create table mail_checks(mail_id text primary key,source_hash text not null,"
                    "method text not null,classification text not null,checked_at text not null,"
                    "reason text not null default '')")
                legacy.executemany(
                    "insert into reminder_extractions values(?,?,?,?,?,?,?,?,?)",
                    [
                        ("legacy-other", "hash-a", "other", "Old actionable item", None, "", None, "", "2026-01-01"),
                        ("legacy-none", "hash-b", "none", "", None, "", None, "", "2026-01-01"),
                    ],
                )
                legacy.commit()
                legacy.close()
                con = agent.db()
                columns = {row["name"] for row in con.execute("pragma table_info(reminder_extractions)")}
                check_columns = {row["name"] for row in con.execute("pragma table_info(mail_checks)")}
                migrated = {
                    row["mail_id"]: (row["category"], row["email_type"])
                    for row in con.execute(
                        "select mail_id,category,email_type from reminder_extractions")
                }
                migrated_items = {
                    row["mail_id"]: (row["email_type"], row["classification"])
                    for row in con.execute(
                        "select mail_id,email_type,classification from reminder_extraction_items")
                }
                con.close()
            self.assertIn("reason", columns)
            self.assertIn("email_type", columns)
            self.assertIn("user_requested", check_columns)
            self.assertEqual(migrated["legacy-other"], ("others", "others"))
            self.assertEqual(migrated["legacy-none"], ("ignored", "ignored"))
            self.assertEqual(migrated_items["legacy-other"], ("others", "ambiguous"))
            self.assertEqual(migrated_items["legacy-none"], ("ignored", "ignored"))

    def test_existing_tasks_are_preserved_while_schedule_columns_are_migrated(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            database = root / "legacy.sqlite3"
            legacy = sqlite3.connect(database)
            legacy.execute(
                "create table tasks(id text primary key,title text not null,category text not null,"
                "duration_mins integer not null,deadline text,priority integer not null default 3,"
                "status text not null default 'open')")
            legacy.execute(
                "insert into tasks(id,title,category,duration_mins,deadline,priority,status) "
                "values('legacy','Old task','study',60,null,3,'open')")
            legacy.commit()
            legacy.close()
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", database):
                con = agent.db()
                columns = {row["name"] for row in con.execute("pragma table_info(tasks)")}
                con.close()
                task = agent.planner_tasks()[0]
            self.assertTrue({
                "scheduling_mode", "fixed_start", "buffer_before_minutes", "max_chunk_minutes",
                "preferred_time_of_day", "allowed_days", "depends_on",
            }.issubset(columns))
            self.assertEqual(task["title"], "Old task")
            self.assertEqual(task["scheduling_mode"], "beforehand")
            self.assertEqual(task["depends_on"], [])

    def test_planner_ai_payload_omits_email_subjects_and_source_identifiers(self):
        task = {
            "id": "auto-opaque-id", "title": "Private insurer account 12345",
            "category": "work", "duration_mins": 45, "deadline": "2026-12-10",
            "priority": 5, "source_ref": "reminder:private-message-id",
        }
        response = json.dumps({
            "priority_order": ["auto-opaque-id"],
            "preferred_slots": [{"task_id": "auto-opaque-id", "slot_ids": ["slot-1"]}],
            "rationale": "Prioritize the upcoming reminder.",
        })
        constraints = {
            "existing_dependency_end": {
                "previous-task": dt.datetime(2026, 12, 3, 10, tzinfo=dt.timezone(dt.timedelta(hours=8))),
            },
            "calendar_events": [{
                "title": "Project meeting", "start": "2026-12-04T10:00:00+08:00",
                "end": "2026-12-04T11:00:00+08:00",
            }],
        }
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", return_value=response) as api:
            agent.plan_with_ai(
                [task], [{"day": "2026-12-04", "start": "2026-12-04T09:00:00+08:00",
                          "end": "2026-12-04T10:00:00+08:00"}], constraints)
        payload = json.loads(api.call_args.args[0]["input"])
        self.assertEqual(payload["tasks"][0]["title"], "Personal admin reminder")
        self.assertNotIn("Private insurer account", api.call_args.args[0]["input"])
        self.assertNotIn("private-message-id", api.call_args.args[0]["input"])
        self.assertIn("remaining_free_slots", payload)
        self.assertEqual(payload["existing_calendar_events"][0]["title"], "Project meeting")
        self.assertEqual(
            payload["constraints"]["existing_dependency_end"]["previous-task"],
            "2026-12-03T10:00:00+08:00")
        self.assertIn("priority_order", api.call_args.args[0]["text"]["format"]["schema"]["properties"])
        self.assertNotIn("blocks", api.call_args.args[0]["text"]["format"]["schema"]["properties"])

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
                brief["admin_entries"] = []
                for reminder in brief["reminders"]:
                    reminder["verification_status"] = "clear checked by code"
                    reminder["verification_reason"] = ""
                    brief["admin_entries"].append({
                        "mail_id": reminder["id"], "title": reminder["title"],
                        "sender": reminder["sender"], "source": reminder["source"],
                        "body": reminder["body"], "category": reminder["category"],
                        "classification": "clear", "method": "code",
                        "verification_status": "clear checked by code", "reason": "",
                        "date": reminder["date"], "reminders": [reminder],
                    })
                markup = agent.render(brief, page="/life-admin")

        self.assertIn("class='reminder-scroll' role='region'", markup)
        self.assertIn("Admin reminders", markup)
        self.assertIn("max-height:560px;overflow-y:auto", agent.STYLE)
        self.assertIn("data-type='bill' data-time='overdue' data-status='open'", markup)
        self.assertIn("data-type='renewal' data-time='completed' data-status='done'", markup)
        self.assertIn("data-type='appointment' data-time='prepare' data-status='snoozed'", markup)
        self.assertIn("Overdue", markup)
        self.assertIn("Due soon (1–7 days)", markup)
        self.assertIn("Prepare (8+ days or no fixed date)", markup)
        self.assertIn("<option value='today'>Today</option>", markup)
        self.assertIn("Other actionable</option><option value='ignored'>Ignored</option>", markup)
        self.assertIn(".admin-badge.time-tag.today", agent.STYLE)
        self.assertIn("No reminders match these filters.", markup)
        self.assertIn("filters.addEventListener('change', update)", markup)
        self.assertIn("data-reminder-clear", markup)
        self.assertIn("window.localStorage.getItem(storageKey)", markup)
        self.assertIn("window.localStorage.setItem(storageKey, JSON.stringify(selected))", markup)
        self.assertIn("select.value = savedValue", markup)

    def test_quick_add_groups_advanced_fields_and_disables_them_until_open(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_horizon_days": 30,
                "life_admin_use_ai": False, "exercise_sessions_per_week": 0,
                "planner_use_ai": False,
            }))
            with patch.object(agent, "DATA", root), patch.object(
                    agent, "DB", root / "test.sqlite3"), patch.object(
                    agent, "CONFIG", settings_path):
                markup = agent.render(
                    agent.build_brief(agent.now().date()), page="/life-admin")

        self.assertIn("quick-add-form", markup)
        self.assertIn("Task title<input name='title'", markup)
        self.assertIn("name='category'", markup)
        self.assertIn("name='duration_mins'", markup)
        self.assertIn("name='deadline'", markup)
        self.assertIn("name='priority'", markup)
        self.assertIn("name='scheduling_mode'", markup)
        self.assertIn("<summary>Advanced</summary>", markup)
        self.assertRegex(markup, r"name='earliest_start'[^>]* disabled")
        self.assertRegex(markup, r"name='allowed_days'[^>]* disabled")
        self.assertRegex(markup, r"name='depends_on'[^>]* disabled")
        self.assertIn("control.disabled = !advanced.open", markup)
        self.assertIn(".quick-add-form .field-row{", agent.STYLE)
        self.assertIn(".quick-add-advanced[open]>summary:before", agent.STYLE)

    def test_admin_reminders_sort_dates_first_and_render_today_others_and_ignored(self):
        today = dt.date(2026, 12, 4)
        brief = {
            "day": today.isoformat(),
            "admin_entries": [
                {
                    "mail_id": "undated", "title": "Unresolved renewal", "sender": "a",
                    "source": "EML", "body": "Renewal date unclear.", "category": "renewal",
                    "email_type": "renewal", "classification": "ambiguous",
                    "verification_status": "ambiguous checked by code", "date": "", "reminders": [],
                    "reason": "",
                },
                {
                    "mail_id": "ignored", "title": "Newsletter", "sender": "b",
                    "source": "EML", "body": "Monthly newsletter.", "category": "ignored",
                    "email_type": "ignored", "classification": "ignored",
                    "verification_status": "ignored checked by code", "date": "", "reminders": [],
                    "reason": "",
                },
                {
                    "mail_id": "today", "title": "Registration deadline", "sender": "c",
                    "source": "EML", "body": "Confirm today.", "category": "others",
                    "email_type": "others", "classification": "clear",
                    "verification_status": "clear checked by code", "date": today.isoformat(),
                    "reminders": [],
                    "reason": "",
                },
            ],
            "reminders": [], "events": [], "due": [], "news": [], "learning": [],
            "clashes": [], "plan_today": [], "counts": {"mail": 3, "calendar": 0},
        }
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                agent.db().close()
                markup = agent.render(brief, page="/life-admin")
        dated_position = markup.index("data-type='others' data-time='today'")
        ignored_position = markup.index("data-type='ignored' data-time='not_applicable'")
        ambiguous_position = markup.index("Unresolved renewal")
        self.assertLess(dated_position, ignored_position)
        self.assertLess(ignored_position, ambiguous_position)
        self.assertIn("data-type='others' data-time='today' data-status='open'", markup)
        self.assertIn("class='admin-badge time-tag today'>Today</span>", markup)
        self.assertIn("data-type='ignored' data-time='not_applicable' data-status='open'", markup)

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
        reading = {"energy": "<script>alert(1)</script> A quiet moment may help you see the day anew.",
                   "study": "Start with what you already know, then take one small step.",
                   "connection": "Leave room to listen before deciding what to say next.",
                   "reflection": "What deserves a second look today?"}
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
                self.assertNotIn("card_zh", model.call_args.args[0]["input"])
                self.assertIn("natural, warm English", model.call_args.args[0]["instructions"])
                markup = agent.render(agent.build_brief(day), page="/calendar")
                self.assertIn("Daily Tarot", markup)
                self.assertIn("Draw another tarot card", markup)
                self.assertIn("A QUESTION FOR TODAY", markup)
                self.assertIn("&lt;script&gt;", markup)
                self.assertNotIn("<script>alert(1)</script>", markup)
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(agent, "openai_text", side_effect=OSError("offline")):
                    with self.assertRaisesRegex(RuntimeError, "AI interpretation"):
                        agent.draw_daily_tarot(day)
                self.assertEqual(agent.get_daily_tarot(day), second)

    def test_daily_tarot_retries_transient_failures_within_one_draw(self):
        day = dt.date(2026, 12, 7)
        reading = {"energy": "A quiet moment may bring a clearer perspective.",
                   "study": "Take one small step with what you already know.",
                   "connection": "Listen first and leave room for another view.",
                   "reflection": "What deserves your attention today?"}
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                agent, "openai_text", side_effect=[OSError("temporary timeout"), "not JSON", json.dumps(reading)]) as model, patch.object(
                agent.time, "sleep") as delay:
            result = agent.draw_daily_tarot(day)
        self.assertEqual(result["reading"], reading)
        self.assertEqual(model.call_count, 3)
        self.assertTrue(all(call.kwargs["timeout"] == 40 for call in model.call_args_list))
        self.assertEqual(delay.call_count, 2)

    def test_ask_card_uses_current_card_without_calendar_data_or_disk_history(self):
        day = dt.date(2026, 12, 7)
        reading = {"energy": "A quiet beginning can bring a new perspective.",
                   "study": "Try one small step with what you already know.",
                   "connection": "Listen carefully and leave room for another view.",
                   "reflection": "What would you like to notice today?"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                with self.assertRaisesRegex(ValueError, "Draw a tarot card first"):
                    agent.ask_current_card("What matters today?", day)
                self.assertIn("Draw today's card above", agent.ask_card_panel(day))
                con = agent.db()
                con.execute("insert into events values(?,?,?,?,?)", (
                    "secret", "PRIVATE CALENDAR EVENT", "2026-12-07T10:00:00+08:00",
                    "2026-12-07T11:00:00+08:00", "Apple Calendar"))
                con.commit(); con.close()
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", return_value=json.dumps(reading)), patch.object(
                        agent.secrets, "choice", side_effect=lambda cards: cards[0]):
                    first = agent.draw_daily_tarot(day)
                answer = "<script>alert(1)</script> Take one gentle step and notice what changes."
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", return_value=answer) as model:
                    agent.ask_current_card("What should I focus on?", day)
                sent = json.loads(model.call_args.args[0]["input"])
                self.assertEqual(sent, {"card": first["card"][1], "themes": first["card"][3],
                                        "question": "What should I focus on?"})
                self.assertNotIn("PRIVATE CALENDAR EVENT", model.call_args.args[0]["input"])
                panel = agent.ask_card_panel(day)
                self.assertIn("What should I focus on?", panel)
                self.assertIn("&lt;script&gt;", panel)
                self.assertNotIn("<script>alert(1)</script>", panel)
                with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch.object(
                        agent, "openai_text", return_value=json.dumps(reading)), patch.object(
                        agent.secrets, "choice", side_effect=lambda cards: cards[0]):
                    agent.draw_daily_tarot(day)
                self.assertIsNone(agent.get_daily_tarot(day)["answer"])
                agent.reset_companion_session()
                self.assertIsNone(agent.get_daily_tarot(day))
                con = agent.db()
                self.assertFalse(con.execute("select name from sqlite_master where name='card_questions'").fetchone())
                con.close()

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
                    with self.assertRaisesRegex(RuntimeError, "API key is invalid") as caught:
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

    def test_asap_and_beforehand_modes_use_distinct_deadline_windows(self):
        base_constraints = {
            "deadline_buffer_hours": 0, "max_deep_work_minutes": 480,
            "existing_deep_work_minutes": {}, "existing_exercise_days": [],
        }
        slots = [
            {"day": f"2026-12-{day:02d}", "start": f"2026-12-{day:02d}T09:00:00+08:00",
             "end": f"2026-12-{day:02d}T11:00:00+08:00"}
            for day in (7, 8, 9)
        ]
        tasks = [
            {"id": "asap", "title": "Urgent work", "category": "work", "duration_mins": 60,
             "deadline": "2026-12-10", "priority": 3, "scheduling_mode": "asap"},
            {"id": "ahead", "title": "Prepare report", "category": "study", "duration_mins": 60,
             "deadline": "2026-12-10", "priority": 3, "scheduling_mode": "beforehand",
             "min_lead_days": 2},
        ]
        with patch.object(agent, "config", return_value={"timezone": "Asia/Singapore"}):
            asap, asap_unplanned = agent._schedule_tasks([tasks[0]], slots, base_constraints)
            beforehand, ahead_unplanned = agent._schedule_tasks([tasks[1]], slots, base_constraints)
        self.assertFalse(asap_unplanned)
        self.assertFalse(ahead_unplanned)
        self.assertEqual(asap[0]["day"], "2026-12-07")
        self.assertEqual(beforehand[0]["day"], "2026-12-08")

    def test_beforehand_falls_back_to_available_predeadline_slot_but_not_after_deadline(self):
        task = {
            "id": "due-today", "title": "Upload slides", "category": "work",
            "duration_mins": 45, "deadline": "2026-12-10", "priority": 5,
            "scheduling_mode": "beforehand", "min_lead_days": 1,
            "allowed_days": [], "blocked_days": [], "depends_on": [],
        }
        due_day_slot = [{
            "day": "2026-12-10", "start": "2026-12-10T09:00:00+08:00",
            "end": "2026-12-10T11:00:00+08:00",
        }]
        constraints = {
            "deadline_buffer_hours": 12, "max_deep_work_minutes": 240,
            "existing_deep_work_minutes": {}, "existing_exercise_days": [],
            "calendar_events": [],
        }
        with patch.object(agent, "config", return_value={"timezone": "Asia/Singapore"}):
            blocks, unplanned = agent._schedule_tasks([task], due_day_slot, constraints)
            validated = agent.validate_plan(blocks, [task], due_day_slot, constraints)
            overdue_task = {**task, "id": "overdue", "deadline": "2026-12-09"}
            overdue_blocks, overdue = agent._schedule_tasks(
                [overdue_task], due_day_slot, constraints)

        self.assertFalse(unplanned)
        self.assertEqual(len(validated), 1)
        self.assertEqual(validated[0]["day"], "2026-12-10")
        self.assertFalse(overdue_blocks)
        self.assertIn("post-deadline scheduling is not permitted", overdue[0]["reason"])

    def test_fixed_mode_reserves_buffers_and_reports_conflict_without_shifting(self):
        task = {
            "id": "fixed", "title": "Appointment", "category": "work", "duration_mins": 60,
            "scheduling_mode": "on_the_dot", "fixed_start": "2026-12-08T10:00:00+08:00",
            "buffer_before_minutes": 30, "buffer_after_minutes": 30,
            "allowed_days": [], "blocked_days": [], "depends_on": [],
        }
        constraints = {
            "deadline_buffer_hours": 0, "max_deep_work_minutes": 240,
            "existing_deep_work_minutes": {}, "existing_exercise_days": [],
            "calendar_events": [],
        }
        fitting = [{
            "day": "2026-12-08", "start": "2026-12-08T09:00:00+08:00",
            "end": "2026-12-08T12:00:00+08:00",
        }]
        conflicting = [{
            "day": "2026-12-08", "start": "2026-12-08T09:15:00+08:00",
            "end": "2026-12-08T11:00:00+08:00",
        }]
        with patch.object(agent, "config", return_value={"timezone": "Asia/Singapore"}):
            blocks, unplanned = agent._schedule_tasks([task], fitting, constraints)
            rejected, rejected_tasks = agent._schedule_tasks([task], conflicting, constraints)
            validated = agent.validate_plan(blocks, [task], fitting, constraints)
            deadline_limited = {
                **task, "id": "buffer-deadline", "duration_mins": 30,
                "fixed_start": "2026-12-08T11:00:00+08:00", "deadline": "2026-12-08",
                "buffer_before_minutes": 0, "buffer_after_minutes": 45,
            }
            deadline_blocks, deadline_unplanned = agent._schedule_tasks(
                [deadline_limited],
                [{"day": "2026-12-08", "start": "2026-12-08T10:30:00+08:00",
                  "end": "2026-12-08T12:30:00+08:00"}],
                {**constraints, "deadline_buffer_hours": 12})
        self.assertFalse(unplanned)
        self.assertEqual(blocks[0]["start"], task["fixed_start"])
        self.assertEqual(blocks[0]["reserved_start"], "2026-12-08T09:30:00+08:00")
        self.assertEqual(blocks[0]["reserved_end"], "2026-12-08T11:30:00+08:00")
        self.assertEqual(len(validated), 1)
        self.assertFalse(rejected)
        self.assertIn("fixed time", rejected_tasks[0]["reason"])
        self.assertFalse(deadline_blocks)
        self.assertTrue(deadline_unplanned)

    def test_prep_and_fixed_places_both_blocks_and_chunking_respects_dependencies(self):
        prep_task = {
            "id": "prep", "title": "Presentation", "category": "work", "duration_mins": 60,
            "scheduling_mode": "prep_and_fixed", "fixed_start": "2026-12-08T10:00:00+08:00",
            "prep_minutes": 30, "prep_days_before": 1, "buffer_before_minutes": 0,
            "buffer_after_minutes": 0, "allowed_days": [], "blocked_days": [], "depends_on": [],
        }
        prep_slots = [
            {"day": "2026-12-07", "start": "2026-12-07T09:00:00+08:00",
             "end": "2026-12-07T10:00:00+08:00"},
            {"day": "2026-12-08", "start": "2026-12-08T10:00:00+08:00",
             "end": "2026-12-08T11:00:00+08:00"},
        ]
        constraints = {
            "deadline_buffer_hours": 0, "max_deep_work_minutes": 240,
            "existing_deep_work_minutes": {}, "existing_exercise_days": [],
            "calendar_events": [],
        }
        parent = {
            "id": "parent", "title": "Long assignment", "category": "study",
            "duration_mins": 180, "max_chunk_minutes": 90, "min_chunk_minutes": 60,
            "priority": 3, "scheduling_mode": "asap", "allowed_days": [],
            "blocked_days": [], "depends_on": [],
        }
        dependent = {
            "id": "child", "title": "Review assignment", "category": "exercise",
            "duration_mins": 30, "priority": 2, "scheduling_mode": "asap",
            "allowed_days": [], "blocked_days": [], "depends_on": ["parent"],
        }
        dependency_slots = [{
            "day": "2026-12-08", "start": "2026-12-08T09:00:00+08:00",
            "end": "2026-12-08T13:00:00+08:00",
        }]
        with patch.object(agent, "config", return_value={"timezone": "Asia/Singapore"}):
            prep_blocks, prep_unplanned = agent._schedule_tasks([prep_task], prep_slots, constraints)
            prep_validated = agent.validate_plan(prep_blocks, [prep_task], prep_slots, constraints)
            dependency_blocks, dependency_unplanned = agent._schedule_tasks(
                [dependent, parent], dependency_slots, constraints)
            dependency_validated = agent.validate_plan(
                dependency_blocks, [dependent, parent], dependency_slots, constraints)
        self.assertFalse(prep_unplanned)
        self.assertEqual({block["block_type"] for block in prep_validated}, {"prep", "main"})
        self.assertEqual(next(block for block in prep_validated if block["block_type"] == "main")["start"],
                         prep_task["fixed_start"])
        self.assertFalse(dependency_unplanned)
        parent_blocks = [block for block in dependency_validated if block["task_id"] == "parent"]
        child_block = next(block for block in dependency_validated if block["task_id"] == "child")
        self.assertEqual([int((agent.iso(block["end"]) - agent.iso(block["start"])).total_seconds() // 60)
                          for block in parent_blocks], [90, 90])
        self.assertGreaterEqual(agent.iso(child_block["start"]), max(agent.iso(block["end"]) for block in parent_blocks))

    def test_task_schedule_constraints_persist_and_dependency_cycles_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), \
                    patch.object(agent, "config", return_value={"timezone": "Asia/Singapore"}):
                first = agent.add_task(
                    "Write report", "study", 180, scheduling_mode="buffered",
                    buffer_before_minutes=15, buffer_after_minutes=20,
                    max_chunk_minutes=90, min_chunk_minutes=60, allowed_days=["0", "2"])
                second = agent.add_task(
                    "Review report", "work", 60, scheduling_mode="asap", depends_on=[first])
                persisted = next(task for task in agent.planner_tasks() if task["id"] == first)
                self.assertEqual(persisted["scheduling_mode"], "buffered")
                self.assertEqual(persisted["buffer_before_minutes"], 15)
                self.assertEqual(persisted["allowed_days"], ["0", "2"])
                self.assertEqual(next(task for task in agent.planner_tasks() if task["id"] == second)["depends_on"], [first])
                with self.assertRaisesRegex(ValueError, "cycle"):
                    agent.edit_task(
                        first, "Write report", "study", 180, scheduling_mode="buffered",
                        buffer_before_minutes=15, buffer_after_minutes=20,
                        max_chunk_minutes=90, min_chunk_minutes=60, depends_on=[second])

    def test_planner_ai_failure_falls_back_to_valid_deterministic_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "sleep_start": "23:30", "sleep_end": "07:30",
                "max_deep_work_hours_per_day": 4, "exercise_sessions_per_week": 0,
                "exercise_duration_mins": 45, "deadline_buffer_hours": 0,
                "life_admin_horizon_days": 30, "planner_use_ai": True,
            }))
            start_day = agent.now().date() + dt.timedelta(days=2)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), \
                    patch.object(agent, "CONFIG", settings_path), \
                    patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
                agent.add_task("Finish analysis", "study", 60, scheduling_mode="asap")
                with patch.object(agent, "openai_text", side_effect=OSError("network unavailable")):
                    result = agent.build_time_plan(start_day, use_ai=True)
                self.assertEqual(len(result["blocks"]), 1)
                self.assertIn("used deterministic scheduling", result["warning"])
                self.assertEqual(result["requested_mode"], "ai")
                self.assertEqual(result["effective_mode"], "code")
                self.assertEqual(result["blocks"][0]["day"], start_day.isoformat())
                self.assertFalse(result["unplanned"])

    def test_code_plan_prioritizes_high_tasks_and_reports_low_skips(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "sleep_start": "23:30", "sleep_end": "07:30",
                "max_deep_work_hours_per_day": 0.5, "exercise_sessions_per_week": 0,
                "exercise_duration_mins": 45, "deadline_buffer_hours": 0,
                "life_admin_horizon_days": 30, "planner_use_ai": True,
                "life_admin_use_ai": False,
            }))
            start_day = agent.now().date() + dt.timedelta(days=2)
            with patch.object(agent, "DATA", root), patch.object(
                    agent, "DB", root / "test.sqlite3"), patch.object(
                    agent, "CONFIG", settings_path), patch.object(
                    agent, "openai_text", side_effect=AssertionError("code mode called AI")):
                fits = agent.add_task("High priority brief", "work", 30, priority=5)
                cannot_fit = agent.add_task("High priority report", "study", 60, priority=4)
                low = agent.add_task("Low priority reading", "study", 60, priority=1)
                result = agent.build_time_plan(start_day, mode="code")
                scheduled_ids = {block["task_id"] for block in result["blocks"]}

                self.assertIn(fits, scheduled_ids)
                self.assertNotIn(cannot_fit, scheduled_ids)
                self.assertNotIn(low, scheduled_ids)
                self.assertEqual([item["id"] for item in result["skipped"]], [low])
                self.assertIn("High-priority tasks need attention", result["warning"])
                self.assertIn("High priority report", result["warning"])

                run = agent.planner_run_for(start_day)
                self.assertEqual(run["requested_mode"], "code")
                self.assertEqual(run["effective_mode"], "code")
                self.assertEqual(
                    next(item for item in run["unplanned"] if item["id"] == low)["priority_level"],
                    "low")
                markup = agent.render(agent.build_brief(start_day), page="/life-admin")
                self.assertIn("Skipped / Unscheduled", markup)
                self.assertIn("High-priority tasks need attention", markup)
                self.assertIn("name='mode' value='ai'", markup)
                self.assertIn("name='mode' value='code'", markup)
                self.assertIn("Plan with AI", markup)
                self.assertIn("Plan with Code", markup)
                self.assertIn("class='button button-compact'", markup)

    def test_new_planner_mode_supersedes_proposals_and_retains_mode_history(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "sleep_start": "23:30", "sleep_end": "07:30",
                "max_deep_work_hours_per_day": 4, "exercise_sessions_per_week": 0,
                "exercise_duration_mins": 45, "deadline_buffer_hours": 0,
                "life_admin_horizon_days": 30, "planner_use_ai": True,
                "life_admin_use_ai": False,
            }))
            start_day = agent.now().date() + dt.timedelta(days=2)
            with patch.object(agent, "DATA", root), patch.object(
                    agent, "DB", root / "test.sqlite3"), patch.object(
                    agent, "CONFIG", settings_path), patch.dict(
                    os.environ, {"OPENAI_API_KEY": "test-key"}):
                task_id = agent.add_task("Write report", "study", 60, priority=4)
                code_result = agent.build_time_plan(start_day, mode="code")
                old_blocks = agent.plan_blocks_for(start_day)
                self.assertEqual(old_blocks[0]["planner_mode"], "code")

                response = json.dumps({
                    "priority_order": [task_id], "preferred_slots": [],
                    "rationale": "Prioritize the high-priority report.",
                })
                with patch.object(agent, "openai_text", return_value=response) as api:
                    ai_result = agent.build_time_plan(start_day)

                self.assertEqual(ai_result["effective_mode"], "ai")
                api.assert_called_once()
                current_blocks = agent.plan_blocks_for(start_day)
                self.assertEqual(len(current_blocks), len(ai_result["blocks"]))
                self.assertTrue(all(item["planner_mode"] == "ai" for item in current_blocks))
                self.assertTrue(set(item["id"] for item in old_blocks).isdisjoint(
                    item["id"] for item in current_blocks))
                con = agent.db()
                old_statuses = con.execute(
                    "select status from plan_blocks where id in (%s)" %
                    ",".join("?" for _ in old_blocks),
                    [item["id"] for item in old_blocks]).fetchall()
                runs = con.execute(
                    "select requested_mode,effective_mode,active from planner_runs order by id").fetchall()
                con.close()
                self.assertTrue(all(row["status"] == "superseded" for row in old_statuses))
                self.assertEqual(
                    [(row["requested_mode"], row["effective_mode"], row["active"]) for row in runs],
                    [("code", "code", 0), ("ai", "ai", 1)])

    def test_plan_with_code_route_keeps_csrf_and_prg_behavior(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "sleep_start": "23:30", "sleep_end": "07:30",
                "max_deep_work_hours_per_day": 4, "exercise_sessions_per_week": 0,
                "exercise_duration_mins": 45, "deadline_buffer_hours": 0,
                "life_admin_horizon_days": 30, "planner_use_ai": True,
                "life_admin_use_ai": False,
            }))
            server_box = {}
            ready = threading.Event()

            class CaptureServer(agent.ThreadingHTTPServer):
                def __init__(self, *args, **kwargs):
                    super().__init__(*args, **kwargs)
                    server_box["server"] = self
                    ready.set()

            with patch.object(agent, "DATA", root), patch.object(
                    agent, "DB", root / "test.sqlite3"), patch.object(
                    agent, "CONFIG", settings_path), patch.object(
                    agent, "KEY_FILE", root / "missing_API.txt"), patch.object(
                    agent, "ThreadingHTTPServer", CaptureServer), patch.dict(
                    os.environ, {"OPENAI_API_KEY": ""}), patch.object(
                    agent, "openai_text", side_effect=AssertionError("code mode called AI")):
                agent.add_task("Finish report", "study", 60, priority=4)
                thread = threading.Thread(target=agent.serve, args=(0,), daemon=True)
                thread.start()
                self.assertTrue(ready.wait(3))
                server = server_box["server"]
                try:
                    def post(values):
                        connection = http.client.HTTPConnection(
                            "127.0.0.1", server.server_port, timeout=3)
                        connection.request(
                            "POST", "/replan",
                            body=urllib.parse.urlencode(values),
                            headers={"Content-Type": "application/x-www-form-urlencoded"})
                        response = connection.getresponse()
                        result = (response.status, response.getheader("Location"))
                        response.read()
                        connection.close()
                        return result

                    values = {"csrf": agent.CSRF, "page": "/life-admin", "mode": "code"}
                    rejected_status, _ = post({**values, "csrf": "bad-token"})
                    self.assertEqual(rejected_status, 403)
                    status, location = post(values)
                    self.assertEqual(status, 303)
                    self.assertTrue(location.startswith("/life-admin?notice="))

                    connection = http.client.HTTPConnection(
                        "127.0.0.1", server.server_port, timeout=3)
                    connection.request("GET", location)
                    response = connection.getresponse()
                    page = response.read().decode("utf-8")
                    connection.close()
                    self.assertEqual(response.status, 200)
                    self.assertIn("Deterministic code plan", page)
                    self.assertIn("Generated 1 proposed blocks with the deterministic code planner.", page)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(3)

    def test_ai_preferences_only_choose_supplied_slots_and_python_places_the_block(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "sleep_start": "23:30", "sleep_end": "07:30",
                "max_deep_work_hours_per_day": 4, "exercise_sessions_per_week": 0,
                "exercise_duration_mins": 45, "deadline_buffer_hours": 0,
                "life_admin_horizon_days": 30, "planner_use_ai": True,
            }))
            start_day = agent.now().date() + dt.timedelta(days=2)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), \
                    patch.object(agent, "CONFIG", settings_path), \
                    patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
                task_id = agent.add_task(
                    "Prepare report", "study", 60, (start_day + dt.timedelta(days=4)).isoformat(),
                    scheduling_mode="beforehand", min_lead_days=1)
                con = agent.db()
                con.execute(
                    "insert into events values(?,?,?,?,?)",
                    ("meeting", "Project meeting", f"{start_day.isoformat()}T08:00:00+08:00",
                     f"{start_day.isoformat()}T09:00:00+08:00", "ICS"))
                con.commit()
                con.close()
                response = json.dumps({
                    "priority_order": [task_id],
                    "preferred_slots": [{"task_id": task_id, "slot_ids": ["slot-2"]}],
                    "rationale": "Use the supplied slot after the meeting.",
                })
                with patch.object(agent, "openai_text", return_value=response) as api:
                    result = agent.build_time_plan(start_day, use_ai=True)
                payload = json.loads(api.call_args.args[0]["input"])
                self.assertEqual(payload["tasks"][0]["scheduling_mode"], "beforehand")
                self.assertEqual(payload["existing_calendar_events"][0]["title"], "Project meeting")
                self.assertEqual(result["blocks"][0]["start"], f"{start_day.isoformat()}T09:00:00+08:00")
                self.assertEqual(result["blocks"][0]["task_id"], task_id)
                self.assertFalse(result["unplanned"])

    def test_chunk_details_persist_and_done_actions_complete_only_after_all_main_chunks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "sleep_start": "23:30", "sleep_end": "07:30",
                "max_deep_work_hours_per_day": 4, "exercise_sessions_per_week": 0,
                "exercise_duration_mins": 45, "deadline_buffer_hours": 0,
                "life_admin_horizon_days": 30, "planner_use_ai": False,
            }))
            start_day = agent.now().date() + dt.timedelta(days=2)
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), \
                    patch.object(agent, "CONFIG", settings_path):
                task_id = agent.add_task(
                    "Long research task", "study", 120, scheduling_mode="asap",
                    max_chunk_minutes=60, min_chunk_minutes=60)
                plan = agent.build_time_plan(start_day, use_ai=False)
                task_blocks = [block for block in agent.plan_blocks_for(start_day)
                               if block.get("task_id") == task_id]
                self.assertEqual(len(task_blocks), 2)
                self.assertTrue(all(block["block_type"] == "main" for block in task_blocks))
                agent.update_plan_block(task_blocks[0]["id"], "done")
                con = agent.db()
                status_after_first = con.execute(
                    "select status from tasks where id=?", (task_id,)).fetchone()["status"]
                con.close()
                self.assertEqual(status_after_first, "open")
                agent.update_plan_block(task_blocks[1]["id"], "done")
                con = agent.db()
                status_after_all = con.execute(
                    "select status from tasks where id=?", (task_id,)).fetchone()["status"]
                con.close()
            self.assertEqual(len(plan["blocks"]), 2)
            self.assertEqual(status_after_all, "done")

    def test_task_edit_route_enforces_csrf_persists_changes_and_redirects(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings_path = root / "config.json"
            settings_path.write_text(json.dumps({
                "timezone": "Asia/Singapore", "life_admin_use_ai": False,
                "exercise_sessions_per_week": 0, "planner_use_ai": False,
            }))
            server_box = {}
            ready = threading.Event()

            class CaptureServer(agent.ThreadingHTTPServer):
                def __init__(self, *args, **kwargs):
                    super().__init__(*args, **kwargs)
                    server_box["server"] = self
                    ready.set()

            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"), \
                    patch.object(agent, "CONFIG", settings_path), patch.object(
                        agent, "KEY_FILE", root / "missing_API.txt"), patch.object(
                        agent, "ThreadingHTTPServer", CaptureServer), patch.dict(
                        os.environ, {"OPENAI_API_KEY": ""}):
                task_id = agent.add_task("Draft report", "study", 120)
                thread = threading.Thread(target=agent.serve, args=(0,), daemon=True)
                thread.start()
                self.assertTrue(ready.wait(3))
                server = server_box["server"]
                try:
                    def post(values):
                        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                        connection.request(
                            "POST", "/edit-task",
                            body=urllib.parse.urlencode(values, doseq=True),
                            headers={"Content-Type": "application/x-www-form-urlencoded"})
                        response = connection.getresponse()
                        result = (response.status, response.getheader("Location"))
                        response.read()
                        connection.close()
                        return result

                    values = {
                        "csrf": agent.CSRF, "page": "/life-admin", "id": task_id,
                        "title": "Draft report", "category": "study", "duration_mins": "120",
                        "priority": "4", "scheduling_mode": "buffered",
                        "buffer_before_minutes": "15", "buffer_after_minutes": "20",
                        "min_lead_days": "2", "prep_minutes": "0", "prep_days_before": "1",
                        "allowed_days": ["1", "3"],
                    }
                    rejected_status, _ = post({**values, "csrf": "bad-token"})
                    self.assertEqual(rejected_status, 403)
                    status, location = post(values)
                    self.assertEqual(status, 303)
                    self.assertTrue(location.startswith("/life-admin?notice="))
                    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                    connection.request("GET", location)
                    response = connection.getresponse()
                    page = response.read().decode("utf-8")
                    connection.close()
                    self.assertEqual(response.status, 200)
                    self.assertIn("Task and scheduling constraints updated", page)
                    task = next(item for item in agent.planner_tasks() if item["id"] == task_id)
                    self.assertEqual(task["scheduling_mode"], "buffered")
                    self.assertEqual(task["buffer_before_minutes"], 15)
                    self.assertEqual(task["allowed_days"], ["1", "3"])
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(3)

    def test_constraint_health_formats_fractional_cap_and_explains_unscheduled_task(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            today = agent.now().date()
            settings = json.loads((Path(agent.ROOT) / "config.example.json").read_text())
            settings.update({
                "timezone": "Asia/Singapore", "max_deep_work_hours_per_day": 4.5,
                "exercise_sessions_per_week": 0,
            })
            block = {
                "id": "accepted-study", "day": today.isoformat(),
                "start": f"{today.isoformat()}T09:00:00+08:00",
                "end": f"{today.isoformat()}T13:15:00+08:00",
                "category": "study", "title": "Project research",
                "source_ref": "scheduled-task", "rationale": "Open study time", "status": "accepted",
                "task_id": "scheduled-task", "block_type": "main", "detail_mode": "buffered",
                "reserved_start": f"{today.isoformat()}T08:45:00+08:00",
                "reserved_end": f"{today.isoformat()}T13:30:00+08:00",
                "buffer_before_minutes": 15, "buffer_after_minutes": 15,
            }
            tasks = [
                {"id": "scheduled-task", "title": "Project research", "category": "study",
                 "duration_mins": 255, "deadline": None, "priority": 3, "status": "open"},
                {"id": "unscheduled-task", "title": "Submit project report", "category": "work",
                 "duration_mins": 90, "deadline": "2026-12-15", "priority": 5, "status": "open"},
            ]
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                brief = agent.build_brief(today)
                with patch.object(agent, "config", return_value=settings), \
                        patch.object(agent, "plan_blocks_for", return_value=[block]), \
                        patch.object(agent, "planner_tasks", return_value=tasks), \
                        patch.object(agent, "events_for_period", return_value=[]):
                    markup = agent.render(brief, page="/life-admin")

        self.assertIn("4h 15m / 4h 30m", markup)
        self.assertIn("Constraint health", markup)
        self.assertIn("Overloaded days", markup)
        self.assertIn("Work blocks after deadline", markup)
        self.assertIn("Skipped exercise blocks", markup)
        self.assertIn("1 open task(s) have no active plan block.", markup)
        self.assertIn("aria-describedby='health-warning-tooltip-0'", markup)
        self.assertIn("class='health-tooltip' id='health-warning-tooltip-0' role='tooltip'", markup)
        self.assertIn(
            "Needs scheduling: Submit project report (work, 90 min; 0/90 min planned; mode asap, deadline 2026-12-15).",
            markup)
        self.assertIn("daily deep-work cap", markup)
        self.assertIn("transition-delay:1s,1s,1s", agent.STYLE)
        self.assertIn("action='/task-action'", markup)
        self.assertIn("value='cancel'", markup)
        self.assertIn("name='scheduling_mode'", markup)
        self.assertIn("name='fixed_start'", markup)
        self.assertIn("action='/edit-task'", markup)
        self.assertIn("Reserved buffer: 15m before · 15m after", markup)

    def test_cancelling_task_removes_it_and_its_active_blocks_from_planning(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            today = agent.now().date()
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                cancelled_id = agent.add_task("Cancelled task", "work", 60)
                kept_id = agent.add_task("Keep this task", "study", 45)
                con = agent.db()
                start = f"{today.isoformat()}T09:00:00+08:00"
                end = f"{today.isoformat()}T10:00:00+08:00"
                con.executemany("insert into plan_blocks values(?,?,?,?,?,?,?,?,?)", [
                    ("cancel-proposed", today.isoformat(), start, end, "work", "Cancelled task", cancelled_id, "", "proposed"),
                    ("cancel-accepted", today.isoformat(), start, end, "work", "Cancelled task", cancelled_id, "", "accepted"),
                    ("cancel-done", today.isoformat(), start, end, "work", "Cancelled task", cancelled_id, "", "done"),
                    ("keep-proposed", today.isoformat(), start, end, "study", "Keep this task", kept_id, "", "proposed"),
                ])
                con.commit()
                con.close()

                removed_blocks = agent.cancel_task(cancelled_id)
                active_tasks = agent.planner_tasks()
                visible_blocks = agent.plan_blocks_for(today)
                con = agent.db()
                task_status = con.execute("select status from tasks where id=?", (cancelled_id,)).fetchone()["status"]
                con.close()

            self.assertEqual(removed_blocks, 2)
            self.assertEqual([task["id"] for task in active_tasks], [kept_id])
            self.assertEqual(task_status, "cancelled")
            self.assertEqual({block["id"] for block in visible_blocks}, {"cancel-done", "keep-proposed"})
            with patch.object(agent, "DATA", root), patch.object(agent, "DB", root / "test.sqlite3"):
                with self.assertRaisesRegex(ValueError, "Only open tasks"):
                    agent.cancel_task(cancelled_id)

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

    def test_life_admin_comparison_exports_correct_missed_and_wrong_entries(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            dataset = root / "dataset"
            dataset.mkdir()
            message = EmailMessage()
            message["Message-ID"] = "<comparison-test@example.org>"
            message["Subject"] = "Three admin reminders"
            message["From"] = "sender@example.org"
            body = (
                "Bill due 2026-12-15; renewal due 2026-12-17; "
                "appointment on 2026-12-20."
            )
            message.set_content(body)
            (dataset / "message.eml").write_bytes(message.as_bytes())
            rule_message = EmailMessage()
            rule_message["Message-ID"] = "<rule-fallback@example.org>"
            rule_message["Subject"] = "Insurance renewal"
            rule_message["From"] = "sender@example.org"
            rule_body = "Insurance renewal due 2026-12-19."
            rule_message.set_content(rule_body)
            (dataset / "rule-message.eml").write_bytes(rule_message.as_bytes())

            labels_path = root / "ground_truth_labels.csv"
            with labels_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(
                    handle, fieldnames=["filename", "expected_module_e"])
                writer.writeheader()
                writer.writerow({
                    "filename": "message.eml",
                    "expected_module_e": (
                        "clear | bill | 2026-12-15; "
                        "clear | renewal | 2026-12-17; "
                        "clear | appointment | 2026-12-20 10:30"),
                })
                writer.writerow({
                    "filename": "rule-message.eml",
                    "expected_module_e": "clear | renewal | 2026-12-19",
                })

            db_path = root / "agent.sqlite3"
            con = sqlite3.connect(db_path)
            con.row_factory = sqlite3.Row
            con.executescript("""
                create table mail(id text primary key,subject text,body text);
                create table reminder_extraction_items(
                    mail_id text,source_hash text,email_type text,classification text,
                    due_date text,title text);
                create table reminder_extractions(
                    mail_id text,source_hash text,email_type text,category text,
                    due_date text,title text);
            """)
            source_hash = hashlib.sha256(
                (message["Subject"] + "\0" + body).encode()).hexdigest()
            con.execute(
                "insert into mail values(?,?,?)",
                ("<comparison-test@example.org>", message["Subject"], body))
            con.execute(
                "insert into mail values(?,?,?)",
                ("<rule-fallback@example.org>", rule_message["Subject"], rule_body))
            con.executemany(
                "insert into reminder_extraction_items values(?,?,?,?,?,?)",
                [
                    ("<comparison-test@example.org>", source_hash, "appointment",
                     "clear", "2026-12-15", "Misclassified bill reminder"),
                    ("<comparison-test@example.org>", source_hash, "appointment",
                     "clear", "2026-12-20", "Appointment"),
                    ("<comparison-test@example.org>", source_hash, "others",
                     "clear", "2026-12-18", "Non-target reminder"),
                    ("<comparison-test@example.org>", source_hash, "renewal",
                     "clear", "2026-12-22", "Unexpected renewal"),
                    ("<comparison-test@example.org>", "stale-hash", "renewal",
                     "clear", "2026-12-17", "Stale extraction"),
                ],
            )
            con.commit()
            con.close()

            output = root / "export"
            summary = life_admin_export.export_comparison(
                dataset, labels_path, db_path, output)
            self.assertEqual(
                (summary["correct"], summary["missed"], summary["wrong"]),
                (3, 1, 1))
            self.assertEqual(summary["emails_using_ai_extraction"], 1)
            self.assertEqual(summary["emails_using_rule_fallback"], 1)
            with (output / "correct.csv").open(newline="", encoding="utf-8") as handle:
                correct = list(csv.DictReader(handle))
            with (output / "missed.csv").open(newline="", encoding="utf-8") as handle:
                missed = list(csv.DictReader(handle))
            with (output / "wrong.csv").open(newline="", encoding="utf-8") as handle:
                wrong = list(csv.DictReader(handle))
            self.assertEqual({
                (row["ground_truth_entry"], row["extracted_entry"])
                for row in correct
            }, {
                ("bill|2026-12-15", "appointment|2026-12-15"),
                ("appointment|2026-12-20", "appointment|2026-12-20"),
                ("renewal|2026-12-19", "renewal|2026-12-19"),
            })
            self.assertEqual(
                [row["ground_truth_entry"] for row in missed], ["renewal|2026-12-17"])
            self.assertEqual(
                [row["extracted_entry"] for row in wrong], ["renewal|2026-12-22"])
            self.assertTrue((output / "summary.json").is_file())

    def test_ai_life_admin_export_uses_api_txt_and_tolerates_target_category_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            dataset = root / "dataset"
            dataset.mkdir()
            message = EmailMessage()
            message["Message-ID"] = "<ai-export@example.org>"
            message["Subject"] = "Utility notice"
            message["From"] = "sender@example.org"
            message["Date"] = "Wed, 09 Dec 2026 09:30:00 +0800"
            body = "Bill payment due 2026-12-15."
            message.set_content(body)
            (dataset / "message.eml").write_bytes(message.as_bytes())
            labels_path = root / "ground_truth_labels.csv"
            with labels_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(
                    handle, fieldnames=["filename", "expected_module_e"])
                writer.writeheader()
                writer.writerow({
                    "filename": "message.eml",
                    "expected_module_e": "clear | renewal | 2026-12-15",
                })
            key_file = root / "API.txt"
            key_file.write_text("sk-test-key", encoding="utf-8")
            ai_item = {
                "email_type": "bill", "classification": "clear",
                "title": "Utility bill", "due_date": "2026-12-15",
                "amount": "", "confidence": 0.9,
                "evidence_quote": body.strip(), "reason": "",
            }
            output = root / "ai-export"
            with patch.object(agent, "KEY_FILE", key_file), patch.dict(
                    os.environ, {"OPENAI_API_KEY": ""}), patch.object(
                    agent, "openai_text", return_value=ai_json(ai_item)) as api:
                summary = ai_life_admin_export.run_ai_comparison(
                    dataset, labels_path, output)
            self.assertEqual(api.call_count, 1)
            self.assertEqual(summary["correct"], 1)
            self.assertEqual(summary["missed"], 0)
            self.assertEqual(summary["wrong"], 0)
            source = json.loads(api.call_args.args[0]["input"])["source"]
            self.assertIn("Date: Wed, 09 Dec 2026 09:30:00 +0800", source)
            self.assertIn(body.strip(), source)
            with (output / "correct.csv").open(newline="", encoding="utf-8") as handle:
                correct = next(csv.DictReader(handle))
            self.assertEqual(correct["ground_truth_type"], "renewal")
            self.assertEqual(correct["extracted_type"], "bill")


if __name__ == "__main__":
    unittest.main()
