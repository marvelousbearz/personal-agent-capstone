"""Local-first Personal Agent. Calendar sync only reads; proposals remain local."""
from __future__ import annotations

import argparse
import base64
import calendar as month_calendar
import datetime as dt
import email
import email.utils
import hashlib
import html
import http.client
import imaplib
import json
import os
import re
import secrets
import socket
import ssl
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.parse
import urllib.error
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from email import policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
from discover.integration import handle_host_get, handle_host_post

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DB = DATA / "agent.sqlite3"
TOKEN = DATA / "google_token.json"
QQ_AUTH = DATA / "qq_mail.json"
CONFIG = DATA / "config.json"
KEY_FILE = ROOT / "API.txt"
CSRF = secrets.token_urlsafe(32)
FLASH = {}
FLASH_LOCK = threading.Lock()
TAROT_LOCK = threading.RLock()
PET_LOCK = threading.RLock()
TAROT_SESSION = {}
PET_SESSION = {"pet": None, "messages": []}
PET_TYPES = {"cat": ("Cat", "curious and cozy"), "fox": ("Fox", "playful and clever"), "bunny": ("Bunny", "gentle and bright")}
SCOPES = "https://www.googleapis.com/auth/gmail.readonly"
DATE_RE = re.compile(r"\b(20\d{2}[-/](?:0?[1-9]|1[0-2])[-/](?:[0-2]?\d|3[01]))\b")
KEYWORDS = (
    "deadline", "due", "submit", "payment", "renew", "expiry", "expire", "appointment",
    "invoice", "statement", "auto-debit", "giro", "booking confirmed", "clinic", "consultation",
    "interview", "reservation", "截止", "到期", "缴费", "提交", "账单", "还款", "预约", "门诊",
)
MAIL_DATE_RE = re.compile(
    r"(?<![0-9])(?P<year>20[0-9]{2})[-/年](?P<month>[0-9]{1,2})[-/月](?P<day>[0-9]{1,2})(?![0-9])日?"
    r"|\b(?P<name>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+(?P<english_day>[0-9]{1,2}),?\s+(?P<english_year>20[0-9]{2})\b",
    re.I,
)
MAIL_REPLY_RE = re.compile(r"\b(?:reply|respond|confirm|rsvp)\b|回复|确认", re.I)
MAIL_ACTION_RE = re.compile(
    r"\b(?:deadline|due|submit|pay|payment|renew(?:al)?|expir(?:y|es?|ation)|"
    r"complete|return|upload|register)\b|截止|到期|缴费|提交|交付|续费|完成", re.I,
)
MAIL_DEADLINE_PREFIX_RE = re.compile(
    r"\b(?:deadline|due|expires?|expiry(?: date)?|expiration(?: date)?)"
    r"(?:\s+(?:is|on|by|of|set for))*\s*[:：]?\s*$|(?:截止(?:日期|时间)?|到期(?:日)?)(?:为|是)?\s*[:：]?\s*$",
    re.I,
)
MAIL_DATE_BOUNDARY_RE = re.compile(r"[.;!?。；！？\n]")
MAIL_DATE_CONNECTOR_RE = re.compile(r"\b(?:by|before|on|no later than)\s*$", re.I)
MAIL_CHINESE_DEADLINE_RE = re.compile(r"^(?:之?前|截止|到期)|^[^。；！？\n]{0,24}(?:提交|缴费|回复|确认|完成|续费)")
TAROT_CARDS = (
    ("00", "The Fool", "愚者", "new beginnings, curiosity, openness", "✧"),
    ("01", "The Magician", "魔术师", "initiative, skill, using what is at hand", "✦"),
    ("02", "The High Priestess", "女祭司", "intuition, quiet observation, mystery", "☾"),
    ("03", "The Empress", "皇后", "care, creativity, growth", "❀"),
    ("04", "The Emperor", "皇帝", "structure, boundaries, steadiness", "♜"),
    ("05", "The Hierophant", "教皇", "learning, tradition, guidance", "✥"),
    ("06", "The Lovers", "恋人", "connection, values, meaningful choices", "♡"),
    ("07", "The Chariot", "战车", "direction, determination, momentum", "✵"),
    ("08", "Strength", "力量", "patience, courage, gentle resolve", "♌"),
    ("09", "The Hermit", "隐者", "reflection, solitude, inner clarity", "✺"),
    ("10", "Wheel of Fortune", "命运之轮", "cycles, change, adaptability", "◉"),
    ("11", "Justice", "正义", "balance, fairness, accountability", "⚖"),
    ("12", "The Hanged Man", "倒吊人", "pause, perspective, letting go", "◇"),
    ("13", "Death", "死神", "endings, renewal, transition", "✷"),
    ("14", "Temperance", "节制", "moderation, harmony, integration", "◌"),
    ("15", "The Devil", "恶魔", "habits, attachment, self-awareness", "♢"),
    ("16", "The Tower", "高塔", "disruption, truth, rebuilding", "⚡"),
    ("17", "The Star", "星星", "hope, renewal, quiet inspiration", "✶"),
    ("18", "The Moon", "月亮", "uncertainty, dreams, intuition", "☽"),
    ("19", "The Sun", "太阳", "clarity, warmth, optimism", "☼"),
    ("20", "Judgement", "审判", "reflection, awakening, a fresh call", "✹"),
    ("21", "The World", "世界", "completion, perspective, wholeness", "◎"),
)


def config():
    base = json.loads((ROOT / "config.example.json").read_text())
    if CONFIG.exists():
        base.update(json.loads(CONFIG.read_text()))
    return base


def load_openai_key():
    """Use API.txt beside this script, overriding stale shell settings."""
    if KEY_FILE.exists():
        key = KEY_FILE.read_text().strip()
        if not key.startswith("sk-") or any(char.isspace() for char in key):
            raise ValueError("API.txt must contain only one complete OpenAI API key.")
        os.environ["OPENAI_API_KEY"] = key
        return True
    return bool(os.environ.get("OPENAI_API_KEY"))


def db():
    DATA.mkdir(mode=0o700, exist_ok=True)
    DATA.chmod(0o700)
    con = sqlite3.connect(DB)
    DB.chmod(0o600)
    con.row_factory = sqlite3.Row
    con.executescript("""
    create table if not exists events(id text primary key,title text,start text,end text,source text);
    create table if not exists calendar_syncs(month text primary key,synced_at text not null);
    create table if not exists mail(id text primary key,sender text,subject text,body text,received text,source text);
    create table if not exists stories(id text primary key,title text,url text,published text,source text,summary text,kind text);
    create table if not exists feedback(id text primary key,choice text,at text);
    create table if not exists briefs(day text primary key,body text,created text);
    create table if not exists proposals(id text primary key,kind text,payload text,status text);
    create table if not exists reminder_states(reminder_id text primary key,status text not null check(status in ('open','done','snoozed')),snoozed_until text,updated_at text not null);
    create table if not exists reminder_extractions(mail_id text primary key,source_hash text not null,category text not null,email_type text not null default 'ignored' check(email_type in ('bill','renewal','appointment','others','ignored')),title text not null,due_date text,amount text,confidence real,evidence_quote text,updated_at text not null,reason text not null default '');
    create table if not exists reminder_extraction_items(item_id text primary key,mail_id text not null,source_hash text not null,item_index integer not null,category text not null,email_type text not null check(email_type in ('bill','renewal','appointment','others','ignored')),classification text not null check(classification in ('clear','ambiguous','ignored')),title text not null,due_date text,amount text not null default '',duration_mins integer not null default 0,confidence real,evidence_quote text not null default '',reason text not null default '',updated_at text not null);
    create index if not exists reminder_extraction_items_mail on reminder_extraction_items(mail_id,source_hash,item_index);
    create table if not exists reminder_item_manual_edits(item_id text primary key,mail_id text not null,title text not null,email_type text not null check(email_type in ('bill','renewal','appointment','others','ignored')),due_date text,amount text not null default '',duration_mins integer not null default 0,notes text not null default '',status text not null default 'open' check(status in ('open','done','snoozed')),snoozed_until text,updated_at text not null);
    create table if not exists mail_checks(mail_id text primary key,source_hash text not null,method text not null check(method in ('code','ai')),classification text not null check(classification in ('clear','ambiguous','ignored')),checked_at text not null,reason text not null default '',user_requested integer not null default 0);
    create table if not exists reminder_manual_edits(mail_id text primary key,title text not null,email_type text not null check(email_type in ('bill','renewal','appointment','others','ignored')),due_date text,amount text not null default '',duration_mins integer not null default 0,notes text not null default '',status text not null default 'open' check(status in ('open','done','snoozed')),snoozed_until text,updated_at text not null);
    create table if not exists tasks(id text primary key,title text not null,category text not null,duration_mins integer not null,deadline text,priority integer not null default 3,status text not null default 'open',scheduling_mode text not null default 'beforehand',earliest_start text,latest_start text,fixed_start text,min_lead_days integer not null default 2,prep_minutes integer not null default 0,prep_days_before integer not null default 1,buffer_before_minutes integer not null default 0,buffer_after_minutes integer not null default 0,max_chunk_minutes integer,min_chunk_minutes integer,preferred_time_of_day text,allowed_days text not null default '[]',blocked_days text not null default '[]',depends_on text not null default '[]');
    create table if not exists planner_runs(id integer primary key autoincrement,week_start text not null,week_end text not null,requested_mode text not null, effective_mode text not null,warning text not null default '',ai_rationale text not null default '',unplanned_json text not null default '[]',generated_at text not null,active integer not null default 1);
    create table if not exists plan_blocks(id text primary key,day text not null,start text not null,end text not null,category text not null,title text not null,source_ref text,rationale text,status text not null default 'proposed');
    create table if not exists plan_block_details(block_id text primary key,task_id text,block_type text not null default 'main',scheduling_mode text not null default 'asap',reserved_start text,reserved_end text,buffer_before_minutes integer not null default 0,buffer_after_minutes integer not null default 0,planner_mode text not null default 'legacy',run_id integer);
    """)
    extraction_columns = {row["name"] for row in con.execute("pragma table_info(reminder_extractions)")}
    item_columns = {row["name"] for row in con.execute("pragma table_info(reminder_extraction_items)")}
    if "duration_mins" not in item_columns:
        con.execute("alter table reminder_extraction_items add column duration_mins integer not null default 0")
    manual_item_columns = {row["name"] for row in con.execute("pragma table_info(reminder_item_manual_edits)")}
    if "duration_mins" not in manual_item_columns:
        con.execute("alter table reminder_item_manual_edits add column duration_mins integer not null default 0")
    manual_columns = {row["name"] for row in con.execute("pragma table_info(reminder_manual_edits)")}
    if "duration_mins" not in manual_columns:
        con.execute("alter table reminder_manual_edits add column duration_mins integer not null default 0")
    if "reason" not in extraction_columns:
        con.execute("alter table reminder_extractions add column reason text not null default ''")
    if "email_type" not in extraction_columns:
        con.execute("alter table reminder_extractions add column email_type text")
        con.execute(
            "update reminder_extractions set email_type=case "
            "when category in ('bill','renewal','appointment','others','ignored') then category "
            "when category='none' then 'ignored' else 'others' end")
    con.execute("update reminder_extractions set category='ignored' where category='none'")
    con.execute("update reminder_extractions set category='others' where category='other'")
    for legacy in con.execute("select * from reminder_extractions"):
        legacy_email_type = legacy["email_type"] or (
            "ignored" if legacy["category"] == "ignored"
            else legacy["category"] if legacy["category"] in EMAIL_TYPES
            else "others")
        if legacy_email_type not in EMAIL_TYPES:
            legacy_email_type = "ignored" if legacy["category"] == "ignored" else "others"
        legacy_classification = (
            "ignored" if legacy_email_type == "ignored"
            else "ambiguous" if legacy["category"] == "ambiguous" or not legacy["due_date"]
            else "clear")
        legacy_item = {
            "email_type": legacy_email_type,
            "classification": legacy_classification,
            "title": legacy["title"] or "",
            "due_date": legacy["due_date"] or "",
            "amount": legacy["amount"] or "",
            "evidence_quote": legacy["evidence_quote"] or "",
            "reason": legacy["reason"] or "",
        }
        legacy_id = hashlib.sha256(
            (legacy["mail_id"] + "\0" + legacy["source_hash"] + "\0"
             + json.dumps(legacy_item, sort_keys=True)).encode()).hexdigest()
        con.execute(
            "insert or ignore into reminder_extraction_items "
            "(item_id,mail_id,source_hash,item_index,category,email_type,classification,title,"
            "due_date,amount,duration_mins,confidence,evidence_quote,reason,updated_at) "
            "values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (legacy_id, legacy["mail_id"], legacy["source_hash"], 0,
             legacy["category"], legacy_email_type, legacy_classification,
             legacy_item["title"], legacy_item["due_date"] or None,
             legacy_item["amount"], 0, legacy["confidence"],
             legacy_item["evidence_quote"], legacy_item["reason"], legacy["updated_at"]))
    check_columns = {row["name"] for row in con.execute("pragma table_info(mail_checks)")}
    if "user_requested" not in check_columns:
        con.execute("alter table mail_checks add column user_requested integer not null default 0")
    task_columns = {row["name"] for row in con.execute("pragma table_info(tasks)")}
    task_migrations = {
        "scheduling_mode": "text not null default 'beforehand'",
        "earliest_start": "text",
        "latest_start": "text",
        "fixed_start": "text",
        "min_lead_days": "integer not null default 2",
        "prep_minutes": "integer not null default 0",
        "prep_days_before": "integer not null default 1",
        "buffer_before_minutes": "integer not null default 0",
        "buffer_after_minutes": "integer not null default 0",
        "max_chunk_minutes": "integer",
        "min_chunk_minutes": "integer",
        "preferred_time_of_day": "text",
        "allowed_days": "text not null default '[]'",
        "blocked_days": "text not null default '[]'",
        "depends_on": "text not null default '[]'",
    }
    for column, definition in task_migrations.items():
        if column not in task_columns:
            con.execute(f"alter table tasks add column {column} {definition}")
    detail_columns = {row["name"] for row in con.execute("pragma table_info(plan_block_details)")}
    if "planner_mode" not in detail_columns:
        con.execute("alter table plan_block_details add column planner_mode text not null default 'legacy'")
    if "run_id" not in detail_columns:
        con.execute("alter table plan_block_details add column run_id integer")
    return con


def now():
    return dt.datetime.now(ZoneInfo(config()["timezone"]))


def iso(value):
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(config()["timezone"]))
    return value.astimezone(ZoneInfo(config()["timezone"]))


def request_json(url, token=None, data=None):
    headers = {"User-Agent": "PersonalAgentCapstone/0.1", "Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = urllib.parse.urlencode(data).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=15) as resp:
        return json.load(resp)


def credentials():
    path = os.environ.get("GOOGLE_CLIENT_SECRET")
    if not path:
        raise RuntimeError("Set GOOGLE_CLIENT_SECRET to your Google OAuth desktop client JSON path")
    raw = json.loads(Path(path).read_text())
    return raw.get("installed") or raw.get("web") or raw


def google_token():
    if not TOKEN.exists():
        raise RuntimeError("Gmail not connected. Run: uv run python personal_agent.py connect-gmail")
    tok = json.loads(TOKEN.read_text())
    if tok.get("expires_at", 0) > time.time() + 60:
        return tok["access_token"]
    cred = credentials()
    fresh = request_json("https://oauth2.googleapis.com/token", data={
        "client_id": cred["client_id"], "client_secret": cred["client_secret"],
        "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
    tok.update(access_token=fresh["access_token"], expires_at=time.time()+fresh.get("expires_in", 3500))
    TOKEN.write_text(json.dumps(tok)); TOKEN.chmod(0o600)
    return tok["access_token"]


def connect_gmail():
    cred = credentials()
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(24)
    result = {}
    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            if q.get("state", [None])[0] == state:
                result["code"] = q.get("code", [None])[0]
            self.send_response(200 if result.get("code") else 400)
            self.end_headers(); self.wfile.write(b"Authorization received. Return to terminal.")
        def log_message(self, *_): pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Callback)
    redirect = f"http://127.0.0.1:{server.server_port}/"
    params = {"client_id": cred["client_id"], "redirect_uri": redirect,
              "response_type": "code", "scope": SCOPES, "access_type": "offline",
              "prompt": "consent", "state": state, "code_challenge": challenge,
              "code_challenge_method": "S256"}
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)
    print("Opening Google consent page. If it does not open, paste this URL in a browser:\n" + url)
    webbrowser.open(url); server.timeout = 180; server.handle_request(); server.server_close()
    if not result.get("code"):
        raise RuntimeError("Authorization was not completed")
    tok = request_json("https://oauth2.googleapis.com/token", data={
        "client_id": cred["client_id"], "client_secret": cred["client_secret"],
        "code": result["code"], "code_verifier": verifier,
        "redirect_uri": redirect, "grant_type": "authorization_code"})
    tok["expires_at"] = time.time() + tok.get("expires_in", 3500)
    DATA.mkdir(mode=0o700, exist_ok=True); DATA.chmod(0o700)
    TOKEN.write_text(json.dumps(tok)); TOKEN.chmod(0o600)
    print("Gmail connected with a read-only scope.")


def google_get(path, query=None):
    url = "https://www.googleapis.com/" + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    return request_json(url, google_token())


def mail_body(payload):
    body = payload.get("body") or {}
    if payload.get("filename") or body.get("attachmentId"):
        return ""
    if payload.get("mimeType") == "text/plain" and body.get("data"):
        raw = body["data"]
        return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode(errors="replace")
    return "\n".join(filter(None, (mail_body(p) for p in payload.get("parts", []))))


def sync_gmail():
    con = db(); nmail = 0
    ids = google_get("gmail/v1/users/me/messages", {"maxResults": 100, "q": "newer_than:30d"}).get("messages", [])
    for item in ids:
        msg = google_get(f"gmail/v1/users/me/messages/{item['id']}", {"format": "full"})
        heads = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
        body = mail_body(msg.get("payload", {}))
        received = dt.datetime.fromtimestamp(int(msg["internalDate"])/1000, dt.timezone.utc).isoformat()
        con.execute("insert or replace into mail values(?,?,?,?,?,?)", (item["id"], heads.get("from", ""), heads.get("subject", ""), body[:20000], received, "Gmail")); nmail += 1
    con.execute("delete from mail where source='demo'")
    con.commit(); con.close()
    return f"Synced {nmail} recent emails (read-only)."


def qq_connection():
    if not QQ_AUTH.exists():
        return {}
    return json.loads(QQ_AUTH.read_text())


def sync_qq_mail(address, authorization_code=""):
    """Read recent QQ Inbox mail without changing message flags or sending mail."""
    address = address.strip().lower()
    if not re.fullmatch(r"[^\s@]+@(qq\.com|foxmail\.com|vip\.qq\.com)", address) or len(address) > 254:
        raise ValueError("Enter a QQ, Foxmail, or VIP QQ email address.")
    saved = qq_connection()
    code = "".join(authorization_code.split()) if authorization_code else ""
    if not code and saved.get("email") == address:
        code = saved.get("authorization_code", "")
    if not code:
        raise RuntimeError("Enter the QQ Mail authorization code, not your QQ password.")
    if not re.fullmatch(r"[A-Za-z0-9]{16}", code):
        raise ValueError("The QQ Mail authorization code should contain 16 letters or numbers.")
    since = now() - dt.timedelta(days=30)
    rows = []
    client = None
    try:
        client = imaplib.IMAP4_SSL("imap.qq.com", 993, ssl_context=ssl.create_default_context(), timeout=20)
        try:
            client.login(address, code)
        except imaplib.IMAP4.error as exc:
            raise RuntimeError("QQ Mail login failed. Enable IMAP and use a current authorization code.") from exc
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            raise RuntimeError("QQ Mail Inbox could not be opened.")
        status, matches = client.uid("search", None, "SINCE", since.strftime("%d-%b-%Y"))
        if status != "OK":
            raise RuntimeError("QQ Mail search failed.")
        for uid in (matches[0].split() if matches and matches[0] else [])[-100:]:
            status, size_data = client.uid("fetch", uid, "(RFC822.SIZE)")
            if status != "OK":
                continue
            size_text = b" ".join(part if isinstance(part, bytes) else part[0] for part in size_data if part)
            size_match = re.search(rb"RFC822\.SIZE\s+(\d+)", size_text)
            if size_match and int(size_match.group(1)) > 2_000_000:
                continue
            status, message_data = client.uid("fetch", uid, "(BODY.PEEK[])")
            if status != "OK":
                continue
            raw = next((part[1] for part in message_data if isinstance(part, tuple) and isinstance(part[1], bytes)), None)
            if not raw:
                continue
            msg = email.message_from_bytes(raw, policy=policy.default)
            try:
                received = email.utils.parsedate_to_datetime(str(msg.get("Date", "")))
                if received.tzinfo is None:
                    received = received.replace(tzinfo=dt.timezone.utc)
            except (ValueError, TypeError):
                received = now()
            if received < since:
                continue
            body = msg.get_body(preferencelist=("plain", "html"))
            content = body.get_content() if body else ""
            if body and body.get_content_type() == "text/html":
                content = html.unescape(re.sub(r"<[^>]+>", " ", content))
            mid = hashlib.sha256((address + "|" + uid.decode()).encode()).hexdigest()
            rows.append(("qq:" + mid, str(msg.get("From", ""))[:500], str(msg.get("Subject", "(No subject)"))[:1000],
                         content[:20000], received.isoformat(), "QQ Mail"))
    except (OSError, TimeoutError) as exc:
        raise RuntimeError("Could not reach QQ Mail. Check the network and try again.") from exc
    finally:
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass
    con = db()
    try:
        with con:
            con.execute("delete from mail where source='QQ Mail'")
            con.execute("delete from mail where source='demo'")
            con.executemany("insert into mail values(?,?,?,?,?,?)", rows)
    finally:
        con.close()
    DATA.mkdir(mode=0o700, exist_ok=True); DATA.chmod(0o700)
    with os.fdopen(os.open(QQ_AUTH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
        json.dump({"email": address, "authorization_code": code}, handle)
    QQ_AUTH.chmod(0o600)
    return f"Synced {len(rows)} recent QQ emails (read-only)."


def calendar_month_start(value=None):
    if value is None:
        return now().date().replace(day=1)
    if isinstance(value, dt.date):
        return value.replace(day=1)
    if not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])", str(value)):
        raise ValueError("Invalid calendar month.")
    return dt.date.fromisoformat(str(value) + "-01")


def next_calendar_month(first):
    return (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1)


def sync_apple_calendar(month=None):
    if sys.platform != "darwin":
        raise RuntimeError("Apple Calendar sync requires macOS; use import-ics elsewhere")
    first = calendar_month_start(month)
    zone = ZoneInfo(config()["timezone"])
    start = dt.datetime.combine(first, dt.time.min, zone)
    end_day = next_calendar_month(first)
    if first == now().date().replace(day=1):
        end_day = max(end_day, now().date() + dt.timedelta(days=8))
    end = dt.datetime.combine(end_day, dt.time.min, zone)
    cmd = ["osascript", "-l", "JavaScript", str(ROOT / "apple_calendar.js"), start.isoformat(), end.isoformat()]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError("Apple Calendar access failed. Allow Calendar automation in macOS Privacy & Security, then retry. " + result.stderr.strip()[-250:])
    try:
        rows = json.loads(result.stdout)
        if not isinstance(rows, list): raise ValueError("Expected an event list")
    except ValueError as exc:
        raise RuntimeError("Apple Calendar returned invalid event data") from exc
    prepared = []
    for item in rows:
        start_at = iso(item["start"]); end_at = iso(item["end"])
        if end_at <= start_at: continue
        event_id = hashlib.sha256((str(item["calendar"])+"|"+str(item["id"])+"|"+item["start"]).encode()).hexdigest()
        prepared.append(("apple-"+event_id, str(item["title"])[:500], item["start"], item["end"], "Apple Calendar: "+str(item["calendar"])[:100]))
    con = db()
    with con:
        stale_ids = [row["id"] for row in con.execute("select id,start,end from events where source like 'Apple Calendar:%'")
                     if iso(row["start"]) < end and iso(row["end"]) > start]
        con.executemany("delete from events where id=?", ((value,) for value in stale_ids))
        con.execute("delete from events where source='demo'")
        con.executemany("insert into events values(?,?,?,?,?)", prepared)
        con.execute("insert or replace into calendar_syncs values(?,?)", (first.strftime("%Y-%m"), now().isoformat()))
    con.close()
    return f"Synced {len(prepared)} Apple Calendar events (read-only)."


def import_ics(path):
    text = Path(path).read_text(errors="replace").replace("\r\n ", "").replace("\n ", "")
    con = db(); count = 0
    for block in text.split("BEGIN:VEVENT")[1:]:
        fields = {}
        for line in block.splitlines():
            if ":" in line:
                key, val = line.split(":", 1); fields[key.split(";",1)[0]] = val.strip()
        def date(v):
            if re.fullmatch(r"\d{8}", v): return dt.datetime.strptime(v, "%Y%m%d").date().isoformat()
            return dt.datetime.strptime(v.rstrip("Z")[:15], "%Y%m%dT%H%M%S").replace(tzinfo=dt.timezone.utc if v.endswith("Z") else ZoneInfo(config()["timezone"])).isoformat()
        if "DTSTART" not in fields: continue
        start = date(fields["DTSTART"]); end = date(fields.get("DTEND", fields["DTSTART"]))
        uid = fields.get("UID") or hashlib.sha256((start+fields.get("SUMMARY", "")).encode()).hexdigest()
        con.execute("insert or replace into events values(?,?,?,?,?)", (uid, fields.get("SUMMARY", "Busy"), start, end, "ICS")); count += 1
    con.commit(); con.close(); return count


def import_eml(path):
    paths = list(Path(path).glob("*.eml")) if Path(path).is_dir() else [Path(path)]
    con = db()
    for file in paths:
        msg = email.message_from_bytes(file.read_bytes(), policy=policy.default)
        body = msg.get_body(preferencelist=("plain",))
        content = body.get_content() if body else ""
        mid = msg.get("Message-ID") or hashlib.sha256(file.read_bytes()).hexdigest()
        con.execute("insert or replace into mail values(?,?,?,?,?,?)", (mid, str(msg.get("From", "")), str(msg.get("Subject", "")), content[:20000], str(msg.get("Date", now().isoformat())), "EML"))
    con.commit(); con.close()
    return len(paths)


def parse_notice_dates(text):
    text = unicodedata.normalize("NFKC", text)
    found = {}

    def add(year, month, day, raw, ambiguous=False, alternate=None):
        try:
            value = dt.date(int(year), int(month), int(day))
        except ValueError:
            return
        item = found.setdefault(value, {"date": value, "raw": raw, "ambiguous": False, "alternate_date": None})
        item["ambiguous"] = item["ambiguous"] or ambiguous
        if alternate is not None:
            try:
                other = dt.date(int(year), int(alternate[0]), int(alternate[1]))
            except ValueError:
                return
            item["alternate_date"] = other

    for match in re.finditer(r"(?<!\d)(20\d{2})[-/](0?[1-9]|1[0-2])[-/]([0-2]?\d|3[01])(?!\d)", text):
        year, month, day = match.groups()
        add(year, month, day, match.group())

    month_names = r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
    for match in re.finditer(rf"\b({month_names})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d{{2}})\b", text, re.I):
        month, day, year = match.groups()
        try:
            month_number = dt.datetime.strptime(month[:3], "%b").month
        except ValueError:
            continue
        add(year, month_number, day, match.group())
    for match in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({month_names})\.?,?\s+(20\d{{2}})\b", text, re.I):
        day, month, year = match.groups()
        try:
            month_number = dt.datetime.strptime(month[:3], "%b").month
        except ValueError:
            continue
        add(year, month_number, day, match.group())

    for match in re.finditer(r"(20\d{2})年(0?[1-9]|1[0-2])月([0-2]?\d|3[01])日", text):
        year, month, day = match.groups()
        add(year, month, day, match.group())

    for match in re.finditer(r"(?<![\d/])([0-3]?\d)[/-]([01]?\d)[/-](20\d{2})(?!\d)", text):
        day, month, year = match.groups()
        ambiguous = int(day) <= 12 and int(month) <= 12 and day != month
        alternate = (day, month) if ambiguous else None
        add(year, month, day, match.group(), ambiguous, alternate)

    return sorted(found.values(), key=lambda item: item["date"])


def resolve_relative_notice_dates(row):
    if isinstance(row, sqlite3.Row):
        row = dict(row)
    text = f"{row.get('subject', '')} {row.get('body', '')}".lower()
    received = str(row.get("received", "")).strip()
    anchor = None
    if received:
        try:
            try:
                parsed = dt.datetime.fromisoformat(received.replace("Z", "+00:00"))
            except (TypeError, ValueError):
                parsed = email.utils.parsedate_to_datetime(received)
        except (TypeError, ValueError, OverflowError):
            parsed = None
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=ZoneInfo(config()["timezone"]))
            anchor = parsed.astimezone(ZoneInfo(config()["timezone"])).date()
    if anchor is None:
        return []

    resolved = set()
    if re.search(r"\bt(?:o)?morrow\b", text):
        resolved.add(anchor + dt.timedelta(days=1))
    in_days = re.findall(r"\bin\s+(\d{1,3})\s+days?\b", text)
    resolved.update(anchor + dt.timedelta(days=int(days)) for days in in_days)

    month_names = {
        "jan": 1, "january": 1, "feb": 2, "february": 2,
        "mar": 3, "march": 3, "apr": 4, "april": 4,
        "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
        "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
        "oct": 10, "october": 10, "nov": 11, "november": 11,
        "dec": 12, "december": 12,
    }
    month_pattern = "|".join(sorted(month_names, key=len, reverse=True))
    for match in re.finditer(
            rf"\b(\d{{1,2}})\s+(?:{month_pattern})\b(?:\s+(20\d{{2}}))?",
            text, re.I):
        day = int(match.group(1))
        month_match = re.search(rf"(?:{month_pattern})", match.group(0), re.I)
        if not month_match:
            continue
        month = month_names[month_match.group(0).lower().rstrip(".")]
        year = int(match.group(2)) if match.group(2) else anchor.year
        try:
            resolved.add(dt.date(year, month, day))
        except ValueError:
            pass
    for match in re.finditer(
            rf"\b(?:{month_pattern})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,\s*(20\d{{2}}))?",
            text, re.I):
        day = int(match.group(1))
        month_match = re.search(rf"(?:{month_pattern})", match.group(0), re.I)
        if not month_match:
            continue
        month = month_names[month_match.group(0).lower().rstrip(".")]
        year = int(match.group(2)) if match.group(2) else anchor.year
        try:
            resolved.add(dt.date(year, month, day))
        except ValueError:
            pass
    for match in re.finditer(r"(0?[1-9]|1[0-2])月([0-2]?\d|3[01])日", text):
        month, day = match.groups()
        try:
            resolved.add(dt.date(anchor.year, int(month), int(day)))
        except ValueError:
            pass

    weekdays = {
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
        "friday": 4, "saturday": 5, "sunday": 6,
    }
    for name, weekday in weekdays.items():
        if re.search(rf"\b(?:next|this)\s+{name}\b", text):
            offset = (weekday - anchor.weekday()) % 7
            if re.search(rf"\bnext\s+{name}\b", text) and offset == 0:
                offset = 7
            if re.search(rf"\bnext\s+{name}\b", text) and offset > 0:
                resolved.add(anchor + dt.timedelta(days=offset))
            elif re.search(rf"\bthis\s+{name}\b", text):
                resolved.add(anchor + dt.timedelta(days=offset))
    return sorted(resolved)


def fetch_feeds():
    feeds = list(config().get("rss_feeds", [])) + ["https://export.arxiv.org/rss/cs.AI", "https://export.arxiv.org/rss/cs.CL"]
    con = db(); count = 0; errors = []
    for url in feeds:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PersonalAgentCapstone/0.1 (+local student project)"})
            with urllib.request.urlopen(req, timeout=12) as resp: root = ET.fromstring(resp.read(2_000_000))
            for item in root.findall(".//item")[:30]:
                title = (item.findtext("title") or "").strip(); link = (item.findtext("link") or "").strip()
                if not title or not link: continue
                sid = hashlib.sha256(link.encode()).hexdigest()
                kind = "paper" if "arxiv.org" in url else "news"
                con.execute("insert or ignore into stories values(?,?,?,?,?,?,?)", (sid, title, link, item.findtext("pubDate") or "", url, re.sub("<[^>]+>", "", item.findtext("description") or "")[:600], kind)); count += 1
        except Exception as exc: errors.append(f"{url}: {exc}")
    con.execute("delete from stories where source='demo'")
    con.commit(); con.close()
    return {"items_seen": count, "feed_errors": errors}


def mail_analysis(row):
    text = row["subject"] + " " + row["body"]
    date_matches = parse_notice_dates(text)
    relative_dates = resolve_relative_notice_dates(row)
    dates = sorted(set(item["date"] for item in date_matches) | set(relative_dates))
    keyword = any(k in text.lower() for k in KEYWORDS)
    urgent = any(k in text.lower() for k in ("reply", "respond", "confirm", "回复", "确认"))
    category = "reply" if urgent else "action" if keyword or dates else "ignore"
    amount = re.search(
        r"(?i)(?:S\$|SGD|USD|US\$|HKD|CNY|RMB|[$¥])\s?\d{1,3}(?:,\d{3})*(?:\.\d{2})?"
        r"|\b\d{1,3}(?:,\d{3})*(?:\.\d{2})?\s?(?:SGD|USD|HKD|CNY|RMB)\b",
        text)
    return {
        "category": category,
        "dates": sorted(set(dates)),
        "date_matches": date_matches,
        "ambiguous_dates": sorted(item["date"] for item in date_matches if item["ambiguous"]),
        "possible_dates": sorted(set(dates) | {item["alternate_date"] for item in date_matches if item["alternate_date"]}),
        "uncertain": keyword and not dates,
        "amount": amount.group(0) if amount else "",
    }


ADMIN_PATTERNS = (
    ("bill", re.compile(
        r"\b(?:bill|invoice|statement|payment due|amount due|auto[- ]debit|giro|repayment|utility bill|rent)\b"
        r"|账单|缴费|还款|付款|水电费|房租", re.I)),
    ("renewal", re.compile(
        r"\b(?:renew(?:al|s|ed)?|expir(?:y|e|es|ed|ation|ing)|passport|insurance|policy|subscription|"
        r"membership|visa|licen[cs]e|validity|pass)\b|续费|到期|有效期|保险|护照|签证|会员", re.I)),
    ("appointment", re.compile(
        r"\b(?:appointment|booking confirmed|clinic|consultation|interview|reservation)\b|预约|门诊", re.I)),
)

ADMIN_LABELS = {
    "bill": "Bill",
    "renewal": "Renewal",
    "appointment": "Appointment",
    "others": "Other actionable",
    "ignored": "Ignored",
}
EMAIL_TYPES = ("bill", "renewal", "appointment", "others", "ignored")
REMINDER_DUE_SOON_DAYS = 7
REMINDER_LEAD_DAYS = {"bill": 7, "renewal": 30, "appointment": 3, "others": 7}


def life_admin_category(row):
    text = row["subject"] + " " + row["body"]
    for category, pattern in ADMIN_PATTERNS:
        if pattern.search(text):
            return category
    if mail_analysis(row)["category"] in ("action", "reply"):
        return "others"
    return "ignored"


def urgency_time_tag(deadline, current_day, status="open"):
    if status == "done":
        return "completed"
    if not deadline:
        return "prepare"
    try:
        due_day = deadline if isinstance(deadline, dt.date) else dt.date.fromisoformat(str(deadline)[:10])
    except (TypeError, ValueError):
        return "prepare"
    days_until_due = (due_day - current_day).days
    if days_until_due < 0:
        return "overdue"
    if days_until_due == 0:
        return "today"
    if days_until_due <= REMINDER_DUE_SOON_DAYS:
        return "due_soon"
    return "prepare"


def _resolved_deadline(value):
    if not value:
        return None
    try:
        return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


REMINDER_DEFAULT_DURATION_MINS = 45
BILL_DEFAULT_DURATION_MINS = 30
INTER_TASK_BUFFER_MINS = 15


def reminder_duration_mins(duration_mins, email_type=""):
    try:
        duration = int(duration_mins)
    except (TypeError, ValueError):
        duration = 0
    if 15 <= duration <= 480:
        return duration
    return BILL_DEFAULT_DURATION_MINS if email_type == "bill" else REMINDER_DEFAULT_DURATION_MINS


def reminder_id(mail_id, due_date, category="", item_id=""):
    raw = f"{mail_id}\0{due_date.isoformat()}"
    if item_id:
        raw += "\0" + item_id
    return hashlib.sha256(raw.encode()).hexdigest()


def extract_admin_with_ai(row, analysis):
    """Extract zero or more date-grounded actionable items from one email."""
    if not os.environ.get("OPENAI_API_KEY"):
        return None
    source = (
        f"Subject: {row['subject']}\n"
        f"Date: {row.get('received', '')}\n"
        f"Body:\n{row['body'][:8000]}"
    )
    item_schema = {
        "type": "object",
        "properties": {
            "email_type": {"type": "string", "enum": list(EMAIL_TYPES)},
            "classification": {"type": "string", "enum": ["clear", "ambiguous", "ignored"]},
            "title": {"type": "string"},
            "due_date": {"type": "string"},
            "amount": {"type": "string"},
            "duration_mins": {"type": "integer", "minimum": 0, "maximum": 480},
            "confidence": {"type": "number"},
            "evidence_quote": {"type": "string"},
            "reason": {"type": "string"},
        },
        "required": [
            "email_type", "classification", "title", "due_date", "amount", "duration_mins",
            "confidence", "evidence_quote", "reason",
        ],
        "additionalProperties": False,
    }
    schema = {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": item_schema,
            },
        },
        "required": ["items"],
        "additionalProperties": False,
    }

    instructions = (
        "Extract every distinct actionable personal reminder item from the supplied source. "
        "One email may contain multiple bills, renewals, appointments, or other actionable items; "
        "return a separate item for each when it has its own date or actionable details. "
        "Do not split one action into duplicates. Return an empty items array when the email has "
        "no actionable items or contains only noise. "
        "Classify email_type as bill, renewal, appointment, others, or ignored. "
        "Use others for a real deadline or actionable item that does not fit bill, renewal, or appointment; "
        "do not label it ignored merely because its type is unusual. "
        "Use ignored only for non-actionable noise or irrelevant messages.\n\n"
        "Date resolution rules:\n"
        "- Prefer explicit dates or supplied candidate dates supported by the email text.\n"
        "- When the email states a relative date expression (such as 'next Friday', 'this Friday', "
        "'tomorrow', or 'in 3 days'), choose a concrete YYYY-MM-DD date ONLY from candidate_dates "
        "by anchoring it to the supplied email Date in the email timezone. "
        "State how you resolved it in reason and quote the relative phrase as evidence_quote.\n"
        "- Never invent dates or amounts not supported by the email text or its Date header.\n\n"
        "Amount rules:\n"
        "- Set amount only to one exact currency amount string visibly present in the email body. "
        "- If the email has multiple amounts, no single total, or the total would require addition, "
        "leave amount empty rather than inventing or calculating it.\n\n"
        "Duration rules:\n"
        "- Estimate duration_mins as the active time needed to handle this reminder task. "
        "- Use a number from 15 to 480. Use 30 for bills if unsure, 45 for other actionable tasks if unsure, "
        "and use 0 for ambiguous or ignored items.\n\n"
        "Classification rules:\n"
        "- Use classification clear only when this actionable item and its single resolved date are clear.\n"
        "- If an item seems actionable but its date, relative resolution ambiguity, or email_type is uncertain, "
        "use classification ambiguous, pick the best email_type (others if none of bill/renewal/appointment fit), "
        "and explain the uncertainty in reason.\n"
        "- For ambiguous or ignored items, leave title, due_date, amount, and evidence_quote empty "
        "(use empty strings). For ignored items, set email_type to ignored. "
        "For ambiguous items, require reason to explain the uncertainty. "
        "Use ignored only for noise, never for a real but uncategorized action. "
        "Do not return more than 20 items.\n\n"
        "Return schema-conforming JSON."
    )

    candidate_dates = [
        v.isoformat() if hasattr(v, "isoformat") else str(v)
        for v in analysis.get("possible_dates", [])
        if v is not None
    ]

    payload = {
        "model": os.environ.get("OPENAI_MODEL", "gpt-6.2-sol"),
        "instructions": instructions,
        "input": json.dumps({
            "source": source,
            "candidate_dates": candidate_dates,
        }, ensure_ascii=False),
        "text": {
            "format": {
                "type": "json_schema",
                "name": "life_admin_extraction",
                "strict": True,
                "schema": schema,
            }
        },
    }
    result = json.loads(openai_text(payload))
    if not isinstance(result, dict) or not isinstance(result.get("items"), list):
        raise ValueError("Invalid life-admin extraction")
    if len(result["items"]) > 20:
        raise ValueError("Life-admin extraction returned too many items")
    extracted = []
    seen = set()
    for item in result["items"]:
        if not isinstance(item, dict):
            raise ValueError("Invalid life-admin extraction item")
        email_type = item.get("email_type")
        classification = item.get("classification")
        title = item.get("title")
        due_date = item.get("due_date")
        evidence = item.get("evidence_quote")
        amount = item.get("amount")
        duration_mins = item.get("duration_mins")
        confidence = item.get("confidence")
        reason = item.get("reason")
        if email_type not in EMAIL_TYPES or classification not in ("clear", "ambiguous", "ignored"):
            raise ValueError("Invalid life-admin email type or classification")
        if (not isinstance(title, str) or not isinstance(due_date, str)
                or not isinstance(amount, str) or not isinstance(evidence, str)
                or (duration_mins is not None and (
                    isinstance(duration_mins, bool) or not isinstance(duration_mins, int)
                    or not 0 <= duration_mins <= 480))
                or isinstance(confidence, bool) or not isinstance(confidence, (int, float))
                or not 0 <= confidence <= 1
                or not isinstance(reason, str) or len(reason) > 300):
            raise ValueError("Invalid life-admin extraction fields")
        if classification in ("ignored", "ambiguous"):
            if (classification == "ignored") != (email_type == "ignored"):
                raise ValueError("Email type and classification disagree.")
            if title or due_date or amount or evidence:
                raise ValueError("Unresolved extraction included reminder evidence")
            if classification == "ambiguous" and not reason.strip():
                raise ValueError("Ambiguous extraction needs an explanation")
            normalized = {
                "category": "ambiguous" if classification == "ambiguous" else "ignored",
                "email_type": email_type,
                "classification": classification,
                "title": "",
                "due_date": "",
                "amount": "",
                "duration_mins": 0,
                "confidence": float(confidence),
                "evidence_quote": "",
                "reason": reason.strip(),
            }
        else:
            if email_type == "ignored":
                raise ValueError("A clear extraction must be actionable.")
            try:
                chosen = dt.date.fromisoformat(due_date)
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid extracted reminder date") from exc
            normalized_source = unicodedata.normalize("NFKC", source)
            normalized_evidence = unicodedata.normalize("NFKC", evidence)
            normalized_amount = unicodedata.normalize("NFKC", amount)
            if chosen not in analysis["possible_dates"] or not evidence or normalized_evidence not in normalized_source:
                raise ValueError("AI extraction was not grounded in the source")
            if amount and normalized_amount not in normalized_source:
                raise ValueError("Invalid life-admin extraction fields")
            if not title.strip() or len(title) > 160:
                raise ValueError("Invalid extracted reminder title")
            normalized = {
                "category": email_type,
                "email_type": email_type,
                "classification": "clear",
                "title": title.strip(),
                "due_date": chosen,
                "amount": amount[:80],
                "duration_mins": reminder_duration_mins(duration_mins, email_type),
                "confidence": float(confidence),
                "evidence_quote": evidence[:500],
                "date_ambiguous": chosen in analysis["ambiguous_dates"],
                "reason": "",
            }
        signature = extraction_item_id(
            "dedup", hashlib.sha256(source.encode()).hexdigest(), normalized)
        if signature not in seen:
            seen.add(signature)
            extracted.append(normalized)
    return extracted


def code_mail_classification(analysis, category):
    if category == "ignored":
        return "ignored", "Code found no bill, renewal, appointment, or other actionable item."
    if category:
        if (analysis["uncertain"] or not analysis["dates"]
                or len(analysis["possible_dates"]) > 1 or analysis["ambiguous_dates"]):
            return "ambiguous", "Code found a possible Life Admin action but could not confirm one date."
        return "clear", ""
    if analysis["uncertain"]:
        return "ambiguous", "Code found action keywords but could not confirm a supported date or category."
    return "ignored", "Code found no bill, renewal, or appointment action."


def verification_label(method, classification):
    if method not in ("code", "ai") or classification not in ("clear", "ambiguous", "ignored"):
        return "not verified"
    return f"{classification} checked by {method}"


def save_mail_check(con, mail_id, source_hash, method, classification, reason="", user_requested=False):
    con.execute(
        "insert or replace into mail_checks "
        "(mail_id,source_hash,method,classification,checked_at,reason,user_requested) values(?,?,?,?,?,?,?)",
        (mail_id, source_hash, method, classification, now().isoformat(), reason, int(user_requested)))


def extraction_item_id(mail_id, source_hash, extraction):
    if extraction.get("classification") == "clear":
        identity = {
            "email_type": extraction.get("email_type"),
            "due_date": (
                extraction["due_date"].isoformat()
                if isinstance(extraction.get("due_date"), dt.date)
                else extraction.get("due_date")),
            "evidence_quote": extraction.get("evidence_quote", "").strip().casefold(),
            "amount": extraction.get("amount", "").strip().casefold(),
            "duration_mins": extraction.get("duration_mins", 0),
        }
    else:
        identity = {
            "email_type": extraction.get("email_type"),
            "classification": extraction.get("classification"),
            "reason": extraction.get("reason", "").strip().casefold(),
        }
    return hashlib.sha256(
        (mail_id + "\0" + source_hash + "\0" + json.dumps(identity, sort_keys=True)).encode()
    ).hexdigest()


def extraction_placeholder_id(mail_id, source_hash):
    return hashlib.sha256((mail_id + "\0" + source_hash + "\0empty-items").encode()).hexdigest()


def save_admin_extractions(con, mail_id, source_hash, extractions):
    retained_ids = set()
    for index, extraction in enumerate(extractions):
        due_date = extraction.get("due_date")
        if isinstance(due_date, dt.date):
            due_date = due_date.isoformat()
        item_id = extraction_item_id(mail_id, source_hash, extraction)
        retained_ids.add(item_id)
        con.execute(
            "insert or replace into reminder_extraction_items "
            "(item_id,mail_id,source_hash,item_index,category,email_type,classification,title,"
            "due_date,amount,duration_mins,confidence,evidence_quote,reason,updated_at) "
            "values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (item_id, mail_id, source_hash, index, extraction.get("category", extraction["email_type"]),
             extraction["email_type"], extraction["classification"], extraction.get("title", ""),
             due_date or None, extraction.get("amount", ""),
             reminder_duration_mins(extraction.get("duration_mins"), extraction["email_type"]),
             extraction.get("confidence"),
             extraction.get("evidence_quote", ""), extraction.get("reason", ""), now().isoformat()))
    existing = con.execute(
        "select item_id from reminder_extraction_items where mail_id=?", (mail_id,)).fetchall()
    for row in existing:
        if row["item_id"] not in retained_ids and not con.execute(
                "select 1 from reminder_item_manual_edits where item_id=?",
                (row["item_id"],)).fetchone():
            con.execute(
                "delete from reminder_extraction_items where item_id=?", (row["item_id"],))


def aggregate_extraction_classification(extractions):
    classifications = [item["classification"] for item in extractions]
    if "ambiguous" in classifications:
        classification = "ambiguous"
    elif "clear" in classifications:
        classification = "clear"
    else:
        classification = "ignored"
    reasons = [item.get("reason", "").strip() for item in extractions if item.get("reason")]
    return classification, " ".join(dict.fromkeys(reasons))[:300]


def save_admin_manual_edit(
        mail_id, title, email_type, due_date, amount, notes, status,
        snoozed_until="", item_id="", duration_mins=0):
    mail_id = str(mail_id).strip()
    title = str(title).strip()
    email_type = str(email_type).strip()
    amount = str(amount).strip()
    notes = str(notes).strip()
    status = str(status).strip()
    due_date = str(due_date).strip()
    snoozed_until = str(snoozed_until).strip()
    item_id = str(item_id).strip()
    duration_mins = reminder_duration_mins(duration_mins, email_type)
    if not mail_id or len(title) > 160 or not title:
        raise ValueError("Reminder title must contain 1–160 characters.")
    if email_type not in EMAIL_TYPES:
        raise ValueError("Choose a valid reminder type.")
    if status not in ("open", "done", "snoozed"):
        raise ValueError("Choose open, done, or snoozed status.")
    if len(amount) > 80:
        raise ValueError("Amount must be 80 characters or fewer.")
    if len(notes) > 1000:
        raise ValueError("Notes must be 1,000 characters or fewer.")
    if due_date:
        try:
            due_date = dt.date.fromisoformat(due_date).isoformat()
        except ValueError as exc:
            raise ValueError("Deadline must be a valid YYYY-MM-DD date.") from exc
    if status == "snoozed":
        if not snoozed_until:
            raise ValueError("Enter a snoozed-until date.")
        try:
            snoozed_until = dt.date.fromisoformat(snoozed_until).isoformat()
        except ValueError as exc:
            raise ValueError("Snoozed-until must be a valid YYYY-MM-DD date.") from exc
    else:
        snoozed_until = ""
    if email_type == "ignored":
        due_date = ""
    con = db()
    try:
        mail = con.execute(
            "select subject,body from mail where id=? and source!='PDF'", (mail_id,)).fetchone()
        if not mail:
            raise ValueError("Email reminder was not found.")
        with con:
            if item_id:
                item_exists = con.execute(
                    "select 1 from reminder_extraction_items where item_id=? and mail_id=?",
                    (item_id, mail_id)).fetchone()
                existing_edit = con.execute(
                    "select 1 from reminder_item_manual_edits where item_id=? and mail_id=?",
                    (item_id, mail_id)).fetchone()
                source_hash = hashlib.sha256(
                    (mail["subject"] + "\0" + mail["body"]).encode()).hexdigest()
                is_empty_result = item_id == extraction_placeholder_id(mail_id, source_hash)
                if not (item_exists or existing_edit or is_empty_result):
                    raise ValueError("Reminder item was not found.")
                con.execute(
                    "insert or replace into reminder_item_manual_edits "
                    "(item_id,mail_id,title,email_type,due_date,amount,duration_mins,notes,status,snoozed_until,updated_at) "
                    "values(?,?,?,?,?,?,?,?,?,?,?)",
                    (item_id, mail_id, title, email_type, due_date or None, amount, duration_mins, notes,
                     status, snoozed_until or None, now().isoformat()))
            else:
                con.execute(
                    "insert or replace into reminder_manual_edits "
                    "(mail_id,title,email_type,due_date,amount,duration_mins,notes,status,snoozed_until,updated_at) "
                    "values(?,?,?,?,?,?,?,?,?,?)",
                    (mail_id, title, email_type, due_date or None, amount, duration_mins, notes, status,
                     snoozed_until or None, now().isoformat()))
    finally:
        con.close()


def recheck_admin_mail_with_ai(scope):
    if scope not in ("ambiguous", "code", "all"):
        raise ValueError("Invalid AI recheck scope.")
    if not load_openai_key():
        raise ValueError("Configure OPENAI_API_KEY or add a valid API.txt before rechecking email.")

    build_brief()
    con = db()
    try:
        entries = [dict(row) for row in con.execute(
            "select m.*,c.source_hash as checked_hash,c.method,c.classification "
            "from mail m left join mail_checks c on c.mail_id=m.id "
            "where m.source != 'PDF' and not exists "
            "(select 1 from reminder_manual_edits e where e.mail_id=m.id) "
            "order by m.received desc")]
    finally:
        con.close()

    if scope == "ambiguous":
        entries = [item for item in entries
                   if item["classification"] == "ambiguous"]
    elif scope == "code":
        entries = [item for item in entries if item["method"] == "code"]
    if not entries:
        return "No email entries match this AI recheck."

    checked = []
    failures = []
    for item in entries:
        try:
            analysis = mail_analysis(item)
            extractions = extract_admin_with_ai(item, analysis)
            if extractions is None:
                raise ValueError("AI extraction did not return a result.")
            classification, reason = aggregate_extraction_classification(extractions)
            checked.append((item, extractions, classification, reason))
        except urllib.error.HTTPError as exc:
            failures.append(f"{item['id']}: {openai_error_message(exc)}")
        except json.JSONDecodeError as exc:
            failures.append(
                f"{item['id']}: OpenAI returned invalid JSON: {str(exc)[:160]}")
        except ValueError as exc:
            failures.append(
                f"{item['id']}: OpenAI result validation failed: {str(exc)[:240]}")
        except (OSError, KeyError, TypeError) as exc:
            failures.append(
                f"{item['id']}: OpenAI response could not be processed: {str(exc)[:160]}")
    if not checked:
        detail = failures[0] if failures else "No result was returned."
        raise RuntimeError(
            f"AI recheck failed for {len(failures)} email(s): {detail}")

    con = db()
    try:
        with con:
            for item, extractions, classification, reason in checked:
                current = con.execute(
                    "select subject,body from mail where id=?", (item["id"],)).fetchone()
                if current is None:
                    raise RuntimeError("An email changed during the AI recheck; no results were saved.")
                current_hash = hashlib.sha256(
                    (current["subject"] + "\0" + current["body"]).encode()).hexdigest()
                if current_hash != hashlib.sha256(
                        (item["subject"] + "\0" + item["body"]).encode()).hexdigest():
                    raise RuntimeError("An email changed during the AI recheck; no results were saved.")
                save_admin_extractions(con, item["id"], current_hash, extractions)
                save_mail_check(
                    con, item["id"], current_hash, "ai", classification,
                    reason, user_requested=True)
    finally:
        con.close()

    counts = {name: 0 for name in ("clear", "ambiguous", "ignored")}
    for _, extractions, _, _ in checked:
        for extraction in extractions:
            counts[extraction["classification"]] += 1
    summary = (f"AI recheck complete: {counts['clear']} clear, "
               f"{counts['ambiguous']} ambiguous, {counts['ignored']} ignored.")
    if failures:
        raise RuntimeError(
            f"{summary} {len(failures)} email(s) failed; the first failure was: {failures[0]}")
    return summary


def set_reminder_state(reminder_identifier, action, day=None):
    if action not in ("done", "reopen", "snooze_3d", "snooze_before_due"):
        raise ValueError("Invalid reminder action.")
    day = day or now().date()
    con = db()
    try:
        mails = [dict(row) for row in con.execute("select * from mail where source != 'PDF'")]
        target = None
        target_item_id = None
        for item in con.execute(
                "select item_id,mail_id,due_date from reminder_extraction_items where due_date is not null "
                "union select item_id,mail_id,due_date from reminder_item_manual_edits where due_date is not null"):
            candidate = _resolved_deadline(item["due_date"])
            if candidate and reminder_id(
                    item["mail_id"], candidate, item_id=item["item_id"]) == reminder_identifier:
                mail = next((entry for entry in mails if entry["id"] == item["mail_id"]), None)
                if mail:
                    target = mail, candidate
                    target_item_id = item["item_id"]
                    break
        for mail in mails:
            if target:
                break
            analysis = mail_analysis(mail)
            for candidate in analysis["possible_dates"]:
                if reminder_id(mail["id"], candidate) == reminder_identifier:
                    target = mail, candidate
                    break
            if target:
                break
        if target is None:
            for manual in con.execute(
                    "select mail_id,due_date from reminder_manual_edits where due_date is not null"):
                candidate = _resolved_deadline(manual["due_date"])
                if candidate and reminder_id(manual["mail_id"], candidate) == reminder_identifier:
                    mail = next((item for item in mails if item["id"] == manual["mail_id"]), None)
                    if mail:
                        target = mail, candidate
                        break
        if target is None:
            raise ValueError("Reminder source was not found.")
        mail, due_date = target
        status = "open"
        snoozed_until = None
        if action == "done":
            status = "done"
        elif action in ("snooze_3d", "snooze_before_due"):
            snooze_date = day + dt.timedelta(days=3) if action == "snooze_3d" else max(
                day + dt.timedelta(days=1), due_date - dt.timedelta(days=1))
            snoozed_until = snooze_date.isoformat()
            status = "snoozed"
        with con:
            con.execute(
                "insert or replace into reminder_states values(?,?,?,?)",
                (reminder_identifier, status, snoozed_until, now().isoformat()))
            con.execute(
                "update reminder_manual_edits set status=?,snoozed_until=?,updated_at=? "
                "where mail_id=?",
                (status, snoozed_until, now().isoformat(), mail["id"]))
            if target_item_id:
                con.execute(
                    "update reminder_item_manual_edits set status=?,snoozed_until=?,updated_at=? "
                    "where item_id=?",
                    (status, snoozed_until, now().isoformat(), target_item_id))
    finally:
        con.close()


def parse_clock(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{2}:\d{2}", value):
        raise ValueError("Times must use HH:MM format.")
    try:
        parsed = dt.time.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Times must use HH:MM format.") from exc
    if parsed.second or parsed.microsecond:
        raise ValueError("Times must use HH:MM format.")
    return parsed


def save_planner_settings(values):
    current = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    def enabled(name, default):
        value = values.get(name, default)
        if isinstance(value, bool):
            return value
        if value in ("true", "1", "on"):
            return True
        if value in ("false", "0", "off"):
            return False
        raise ValueError(f"{name} must be true or false.")
    settings = {
        "sleep_start": values.get("sleep_start", current.get("sleep_start", "23:30")),
        "sleep_end": values.get("sleep_end", current.get("sleep_end", "07:30")),
        "planner_use_ai": enabled("planner_use_ai", current.get("planner_use_ai", True)),
        "life_admin_use_ai": enabled("life_admin_use_ai", current.get("life_admin_use_ai", False)),
    }
    parse_clock(settings["sleep_start"])
    parse_clock(settings["sleep_end"])
    if settings["sleep_start"] == settings["sleep_end"]:
        raise ValueError("Sleep start and end must differ.")
    for key, default, low, high, cast in (
        ("max_deep_work_hours_per_day", 4.0, 0.5, 12.0, float),
        ("exercise_sessions_per_week", 3, 0, 7, int),
        ("exercise_duration_mins", 45, 15, 180, int),
        ("deadline_buffer_hours", 12, 0, 72, int),
        ("life_admin_horizon_days", 30, 1, 365, int),
    ):
        raw = values.get(key, current.get(key, default))
        try:
            number = cast(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} must be a valid number.") from exc
        if not low <= number <= high:
            raise ValueError(f"{key} must be between {low} and {high}.")
        settings[key] = number
    current.update(settings)
    DATA.mkdir(mode=0o700, exist_ok=True)
    temporary = CONFIG.with_suffix(".tmp")
    temporary.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(CONFIG)


SCHEDULING_MODES = ("asap", "beforehand", "on_the_dot", "prep_and_fixed", "buffered")
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
TIME_OF_DAY_WINDOWS = {
    "morning": (dt.time(6), dt.time(12)),
    "afternoon": (dt.time(12), dt.time(17)),
    "evening": (dt.time(17), dt.time(22)),
}


def _task_datetime(value, label):
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a valid local date and time.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(config()["timezone"]))
    return parsed.isoformat()


def _task_day_values(values, label):
    if isinstance(values, str):
        values = [values] if values else []
    result = []
    for value in values or []:
        value = str(value).strip()
        if not value:
            continue
        if value not in {str(index) for index in range(7)}:
            try:
                dt.date.fromisoformat(value)
            except ValueError as exc:
                raise ValueError(f"{label} must contain weekdays or YYYY-MM-DD dates.") from exc
        if value not in result:
            result.append(value)
    return result


def _task_ids(values):
    if isinstance(values, str):
        values = [values] if values else []
    result = []
    for value in values or []:
        value = str(value).strip()
        if value and value not in result:
            result.append(value)
    return result


def _schedule_fields(
        scheduling_mode="beforehand", earliest_start="", latest_start="", fixed_start="",
        min_lead_days=2, prep_minutes=0, prep_days_before=1,
        buffer_before_minutes=0, buffer_after_minutes=0, max_chunk_minutes=None,
        min_chunk_minutes=None, preferred_time_of_day="", allowed_days=(),
        blocked_days=(), depends_on=()):
    if scheduling_mode not in SCHEDULING_MODES:
        raise ValueError("Choose a supported scheduling mode.")
    earliest = _task_datetime(earliest_start, "Earliest start")
    latest = _task_datetime(latest_start, "Latest start")
    fixed = _task_datetime(fixed_start, "Fixed start")
    if earliest and latest and iso(earliest) > iso(latest):
        raise ValueError("Earliest start must be before latest start.")
    if scheduling_mode in ("on_the_dot", "prep_and_fixed") and not fixed:
        raise ValueError("A fixed start time is required for this scheduling mode.")
    if preferred_time_of_day and preferred_time_of_day not in TIME_OF_DAY_WINDOWS:
        raise ValueError("Choose morning, afternoon, or evening for the preferred time.")
    integer_fields = {}
    for name, value, low, high in (
        ("min_lead_days", min_lead_days, 0, 365),
        ("prep_minutes", prep_minutes, 0, 480),
        ("prep_days_before", prep_days_before, 0, 30),
        ("buffer_before_minutes", buffer_before_minutes, 0, 720),
        ("buffer_after_minutes", buffer_after_minutes, 0, 720),
    ):
        try:
            parsed = int(value or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name.replace('_', ' ').capitalize()} must be a number.") from exc
        if not low <= parsed <= high:
            raise ValueError(f"{name.replace('_', ' ').capitalize()} must be between {low} and {high}.")
        integer_fields[name] = parsed
    if scheduling_mode == "prep_and_fixed" and integer_fields["prep_minutes"] < 15:
        raise ValueError("Preparation duration must be at least 15 minutes.")

    def optional_duration(value, label):
        if value in (None, ""):
            return None
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label} must be a number.") from exc
        if not 15 <= parsed <= 480:
            raise ValueError(f"{label} must be between 15 and 480 minutes.")
        return parsed

    maximum = optional_duration(max_chunk_minutes, "Maximum chunk")
    minimum = optional_duration(min_chunk_minutes, "Minimum chunk")
    if maximum is not None and minimum is not None and minimum > maximum:
        raise ValueError("Minimum chunk cannot exceed maximum chunk.")
    allowed = _task_day_values(allowed_days, "Allowed days")
    blocked = _task_day_values(blocked_days, "Blocked days")
    if set(allowed) & set(blocked):
        raise ValueError("A day cannot be both allowed and blocked.")
    return {
        "scheduling_mode": scheduling_mode,
        "earliest_start": earliest,
        "latest_start": latest,
        "fixed_start": fixed,
        "min_lead_days": integer_fields["min_lead_days"],
        "prep_minutes": integer_fields["prep_minutes"],
        "prep_days_before": integer_fields["prep_days_before"],
        "buffer_before_minutes": integer_fields["buffer_before_minutes"],
        "buffer_after_minutes": integer_fields["buffer_after_minutes"],
        "max_chunk_minutes": maximum,
        "min_chunk_minutes": minimum,
        "preferred_time_of_day": preferred_time_of_day or None,
        "allowed_days": json.dumps(allowed),
        "blocked_days": json.dumps(blocked),
        "depends_on": json.dumps(_task_ids(depends_on)),
    }


def _validate_task_dependencies(con, task_id, encoded_dependencies):
    dependencies = json.loads(encoded_dependencies)
    existing = {row["id"]: json.loads(row["depends_on"] or "[]") for row in con.execute(
        "select id,depends_on from tasks where status!='cancelled'")}
    if any(item not in existing for item in dependencies):
        raise ValueError("Choose existing, non-cancelled prerequisite tasks.")
    existing[task_id] = dependencies
    visiting, visited = set(), set()

    def visit(identifier):
        if identifier in visiting:
            raise ValueError("Task prerequisites cannot contain a cycle.")
        if identifier in visited:
            return
        visiting.add(identifier)
        for dependency in existing.get(identifier, []):
            visit(dependency)
        visiting.remove(identifier)
        visited.add(identifier)

    visit(task_id)


def _validated_task_values(title, category, duration_mins, deadline, priority, **schedule):
    title = title.strip()
    if not title or len(title) > 160:
        raise ValueError("Enter a task title up to 160 characters.")
    if category not in ("study", "work", "exercise"):
        raise ValueError("Choose study, work, or exercise.")
    try:
        duration_mins = int(duration_mins)
        priority = int(priority)
    except (TypeError, ValueError) as exc:
        raise ValueError("Task duration and priority must be numbers.") from exc
    if not 15 <= duration_mins <= 480 or not 1 <= priority <= 5:
        raise ValueError("Duration must be 15–480 minutes and priority 1–5.")
    if deadline:
        try:
            parsed_deadline = dt.date.fromisoformat(deadline)
        except ValueError as exc:
            raise ValueError("Deadline must be YYYY-MM-DD.") from exc
        if parsed_deadline.isoformat() != deadline:
            raise ValueError("Deadline must be YYYY-MM-DD.")
    schedule_values = _schedule_fields(**schedule)
    if schedule_values["max_chunk_minutes"] and schedule_values["max_chunk_minutes"] > duration_mins:
        raise ValueError("Maximum chunk cannot exceed the task duration.")
    if schedule_values["min_chunk_minutes"] and schedule_values["min_chunk_minutes"] > duration_mins:
        raise ValueError("Minimum chunk cannot exceed the task duration.")
    return {
        "title": title, "category": category, "duration_mins": duration_mins,
        "deadline": deadline or None, "priority": priority, **schedule_values,
    }


def add_task(
        title: str, category: str, duration_mins: int | str, deadline: str = "",
        priority: int | str = 3, **schedule: Any) -> str:
    values = _validated_task_values(title, category, duration_mins, deadline, priority, **schedule)
    task_id = secrets.token_hex(12)
    con = db()
    try:
        _validate_task_dependencies(con, task_id, values["depends_on"])
        with con:
            con.execute(
                "insert into tasks(id,title,category,duration_mins,deadline,priority,status,"
                "scheduling_mode,earliest_start,latest_start,fixed_start,min_lead_days,prep_minutes,"
                "prep_days_before,buffer_before_minutes,buffer_after_minutes,max_chunk_minutes,"
                "min_chunk_minutes,preferred_time_of_day,allowed_days,blocked_days,depends_on) "
                "values(?,?,?,?,?,?,'open',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (task_id, values["title"], values["category"], values["duration_mins"],
                 values["deadline"], values["priority"], values["scheduling_mode"],
                 values["earliest_start"], values["latest_start"], values["fixed_start"],
                 values["min_lead_days"], values["prep_minutes"], values["prep_days_before"],
                 values["buffer_before_minutes"], values["buffer_after_minutes"],
                 values["max_chunk_minutes"], values["min_chunk_minutes"],
                 values["preferred_time_of_day"], values["allowed_days"], values["blocked_days"],
                 values["depends_on"]))
    finally:
        con.close()
    return task_id


def edit_task(
        task_id: str, title: str, category: str, duration_mins: int | str, deadline: str = "",
        priority: int | str = 3, **schedule: Any) -> str:
    if not isinstance(task_id, str) or not task_id:
        raise ValueError("Choose a task to edit.")
    values = _validated_task_values(title, category, duration_mins, deadline, priority, **schedule)
    con = db()
    try:
        task = con.execute("select status from tasks where id=?", (task_id,)).fetchone()
        if not task:
            raise ValueError("Task was not found.")
        if task["status"] != "open":
            raise ValueError("Only open tasks can be edited.")
        _validate_task_dependencies(con, task_id, values["depends_on"])
        with con:
            con.execute(
                "update tasks set title=?,category=?,duration_mins=?,deadline=?,priority=?,"
                "scheduling_mode=?,earliest_start=?,latest_start=?,fixed_start=?,min_lead_days=?,"
                "prep_minutes=?,prep_days_before=?,buffer_before_minutes=?,buffer_after_minutes=?,"
                "max_chunk_minutes=?,min_chunk_minutes=?,preferred_time_of_day=?,allowed_days=?,"
                "blocked_days=?,depends_on=? where id=?",
                (values["title"], values["category"], values["duration_mins"], values["deadline"],
                 values["priority"], values["scheduling_mode"], values["earliest_start"],
                 values["latest_start"], values["fixed_start"], values["min_lead_days"],
                 values["prep_minutes"], values["prep_days_before"], values["buffer_before_minutes"],
                 values["buffer_after_minutes"], values["max_chunk_minutes"],
                 values["min_chunk_minutes"], values["preferred_time_of_day"],
                 values["allowed_days"], values["blocked_days"], values["depends_on"], task_id))
            con.execute(
                "update plan_blocks set status='cancelled' where source_ref=? and status in ('proposed','accepted')",
                (task_id,))
        return task_id
    finally:
        con.close()


def cancel_task(task_id):
    if not isinstance(task_id, str) or not task_id:
        raise ValueError("Choose a task to cancel.")
    con = db()
    try:
        with con:
            task = con.execute("select status from tasks where id=?", (task_id,)).fetchone()
            if not task:
                raise ValueError("Task was not found.")
            if task["status"] != "open":
                raise ValueError("Only open tasks can be cancelled.")
            con.execute("update tasks set status='cancelled' where id=?", (task_id,))
            cursor = con.execute(
                "update plan_blocks set status='cancelled' "
                "where source_ref=? and status in ('proposed','accepted')",
                (task_id,))
            return cursor.rowcount
    finally:
        con.close()


def compute_free_slots(start_day, events, days=7, sleep_start="23:30", sleep_end="07:30", current_time=None):
    start_clock, end_clock = parse_clock(sleep_start), parse_clock(sleep_end)
    if start_clock == end_clock:
        raise ValueError("Sleep start and end must differ.")
    timezone = ZoneInfo(config()["timezone"])
    current_time = iso(current_time or now())
    slots = []
    for offset in range(days):
        day = start_day + dt.timedelta(days=offset)
        midnight = dt.datetime.combine(day, dt.time.min, timezone)
        next_midnight = midnight + dt.timedelta(days=1)
        if start_clock > end_clock:
            awake = [(
                dt.datetime.combine(day, end_clock, timezone),
                dt.datetime.combine(day, start_clock, timezone),
            )]
        else:
            awake = [
                (midnight, dt.datetime.combine(day, start_clock, timezone)),
                (dt.datetime.combine(day, end_clock, timezone), next_midnight),
            ]
        busy = []
        for event in events:
            event_start, event_end = iso(event["start"]), iso(event["end"])
            if event_start < next_midnight and event_end > midnight:
                busy.append((max(event_start, midnight), min(event_end, next_midnight)))
        for block_start, block_end in busy:
            next_awake = []
            for free_start, free_end in awake:
                if block_end <= free_start or block_start >= free_end:
                    next_awake.append((free_start, free_end))
                else:
                    if free_start < block_start:
                        next_awake.append((free_start, block_start))
                    if block_end < free_end:
                        next_awake.append((block_end, free_end))
            awake = next_awake
        for free_start, free_end in awake:
            if day == current_time.date():
                free_start = max(free_start, current_time)
            if free_end > free_start:
                slots.append({
                    "day": day.isoformat(),
                    "start": free_start.isoformat(),
                    "end": free_end.isoformat(),
                })
    return slots


def deadline_cutoff(deadline, buffer_hours=0, timezone=None):
    timezone = timezone or ZoneInfo(config()["timezone"])
    due_day = dt.date.fromisoformat(str(deadline)[:10])
    return dt.datetime.combine(due_day + dt.timedelta(days=1), dt.time.min, timezone) - dt.timedelta(
        minutes=1, hours=buffer_hours)


def _decoded_task(row):
    task = dict(row)
    for key in ("allowed_days", "blocked_days", "depends_on"):
        value = task.get(key)
        task[key] = json.loads(value or "[]") if isinstance(value, str) else (value or [])
    return task


def _task_allows_day(task, day):
    allowed = task.get("allowed_days") or []
    blocked = task.get("blocked_days") or []
    weekday = str(day.weekday())
    date_value = day.isoformat()
    if allowed and weekday not in allowed and date_value not in allowed:
        return False
    return weekday not in blocked and date_value not in blocked


def _chunk_durations(task):
    total = int(task["duration_mins"])
    maximum = task.get("max_chunk_minutes")
    minimum = task.get("min_chunk_minutes")
    if minimum and total < minimum:
        return []
    if not maximum or total <= maximum:
        return [total]
    count = (total + maximum - 1) // maximum
    if minimum and total < count * minimum:
        return []
    base, remainder = divmod(total, count)
    return [base + (1 if index < remainder else 0) for index in range(count)]


def _reservation(block):
    return iso(block.get("reserved_start") or block["start"]), iso(block.get("reserved_end") or block["end"])


def subtract_planned_slots(free_slots, blocks):
    result = []
    for slot in free_slots:
        intervals = [(iso(slot["start"]), iso(slot["end"]))]
        for block in blocks:
            reserved_start, reserved_end = _reservation(block)
            if reserved_start.date().isoformat() != slot["day"]:
                continue
            updated = []
            for start, end in intervals:
                if reserved_end <= start or reserved_start >= end:
                    updated.append((start, end))
                else:
                    if start < reserved_start:
                        updated.append((start, reserved_start))
                    if reserved_end < end:
                        updated.append((reserved_end, end))
            intervals = updated
        result.extend(
            {"day": slot["day"], "start": start.isoformat(), "end": end.isoformat(),
             **({"slot_id": slot["slot_id"]} if slot.get("slot_id") else {})}
            for start, end in intervals if end > start)
    return result


def _candidate_blocks(task, duration, slots, constraints, block_type="main", latest_end=None):
    timezone = ZoneInfo(config()["timezone"])
    earliest = iso(task["earliest_start"]) if task.get("earliest_start") else None
    latest = iso(task["latest_start"]) if task.get("latest_start") else None
    deadline = task.get("deadline")
    cutoff = deadline_cutoff(
        deadline, constraints.get("deadline_buffer_hours", 0), timezone) if deadline else None
    if latest_end:
        cutoff = min(cutoff, latest_end) if cutoff else latest_end
    preferred = task.get("preferred_time_of_day")
    window = TIME_OF_DAY_WINDOWS.get(preferred)
    before = int(task.get("buffer_before_minutes", 0)) if block_type == "main" else 0
    after = int(task.get("buffer_after_minutes", 0)) if block_type == "main" else 0
    duration_delta = dt.timedelta(minutes=duration)
    buffer_before = dt.timedelta(minutes=before)
    buffer_after = dt.timedelta(minutes=after)
    candidates = []
    for slot_index, slot in enumerate(slots):
        day = dt.date.fromisoformat(slot["day"])
        if not _task_allows_day(task, day):
            continue
        preferred_day = task.get("preferred_day")
        if preferred_day and preferred_day != slot["day"]:
            continue
        slot_start, slot_end = iso(slot["start"]), iso(slot["end"])
        start = slot_start + dt.timedelta(
            minutes=(15 - slot_start.minute % 15) % 15,
            seconds=-slot_start.second, microseconds=-slot_start.microsecond)
        while start + duration_delta + buffer_after <= slot_end:
            reserved_start = start - buffer_before
            block_end = start + duration_delta
            reserved_end = block_end + buffer_after
            if (reserved_start >= slot_start and (earliest is None or start >= earliest)
                    and (latest is None or start <= latest) and (cutoff is None or reserved_end <= cutoff)
                    and (window is None or window[0] <= start.timetz().replace(tzinfo=None)
                         and block_end.timetz().replace(tzinfo=None) <= window[1])):
                candidates.append({
                    "day": day.isoformat(), "start": start.isoformat(), "end": block_end.isoformat(),
                    "reserved_start": reserved_start.isoformat(), "reserved_end": reserved_end.isoformat(),
                    "buffer_before_minutes": before, "buffer_after_minutes": after,
                    "category": task["category"],
                    "title": task["title"] + (" · preparation" if block_type == "prep" else ""),
                    "source_ref": task.get("source_ref", task["id"]),
                    "rationale": "", "task_id": task["id"], "block_type": block_type,
                    "scheduling_mode": task.get("scheduling_mode", "asap"),
                    "slot_id": slot.get("slot_id", f"slot-{slot_index + 1}"),
                })
            start += dt.timedelta(minutes=15)
    return candidates


def _fixed_main_block(task, slots, constraints):
    fixed = iso(task["fixed_start"]) if task.get("fixed_start") else None
    if not fixed:
        return None
    duration = int(task["duration_mins"])
    end = fixed + dt.timedelta(minutes=duration)
    before = int(task.get("buffer_before_minutes", 0))
    after = int(task.get("buffer_after_minutes", 0))
    reserved_start = fixed - dt.timedelta(minutes=before)
    reserved_end = end + dt.timedelta(minutes=after)
    if task.get("deadline") and reserved_end > deadline_cutoff(
            task["deadline"], constraints.get("deadline_buffer_hours", 0), fixed.tzinfo):
        return None
    if task.get("earliest_start") and fixed < iso(task["earliest_start"]):
        return None
    if task.get("latest_start") and fixed > iso(task["latest_start"]):
        return None
    if not _task_allows_day(task, fixed.date()):
        return None
    if task.get("preferred_time_of_day"):
        window = TIME_OF_DAY_WINDOWS[task["preferred_time_of_day"]]
        if fixed.timetz().replace(tzinfo=None) < window[0] or end.timetz().replace(tzinfo=None) > window[1]:
            return None
    if not any(reserved_start >= iso(slot["start"]) and reserved_end <= iso(slot["end"])
               for slot in slots if slot["day"] == fixed.date().isoformat()):
        return None
    return {
        "day": fixed.date().isoformat(), "start": fixed.isoformat(), "end": end.isoformat(),
        "reserved_start": reserved_start.isoformat(), "reserved_end": reserved_end.isoformat(),
        "buffer_before_minutes": before, "buffer_after_minutes": after,
        "category": task["category"], "title": task["title"],
        "source_ref": task.get("source_ref", task["id"]), "rationale": "Fixed at the requested time.",
        "task_id": task["id"], "block_type": "main",
        "scheduling_mode": task.get("scheduling_mode", "on_the_dot"),
    }


def _priority_level(priority):
    try:
        value = int(priority)
    except (TypeError, ValueError):
        value = 3
    return "high" if value >= 4 else "low" if value <= 2 else "medium"


def _task_order(tasks, priority_order=None):
    by_id = {task["id"]: task for task in tasks}
    preferred_ids = [identifier for identifier in (priority_order or []) if identifier in by_id]
    rank = {identifier: index for index, identifier in enumerate(preferred_ids)}
    tier_order = {"high": 0, "medium": 1, "low": 2}
    roots = sorted(
        tasks,
        key=lambda task: (
            tier_order[_priority_level(task.get("priority", 3))],
            0 if task.get("scheduling_mode") in ("on_the_dot", "prep_and_fixed") else 1,
            rank.get(task["id"], len(rank)),
            task.get("deadline") or "9999-12-31",
            -int(task.get("priority", 3)),
            task["id"],
        ))
    result, visiting, visited = [], set(), set()

    def visit(task):
        identifier = task["id"]
        if identifier in visiting or identifier in visited:
            return
        visiting.add(identifier)
        dependencies = task.get("depends_on") or []
        for dependency in dependencies:
            if dependency in by_id:
                visit(by_id[dependency])
        visiting.remove(identifier)
        visited.add(identifier)
        result.append(task)

    for task in roots:
        visit(task)
    return result


def _schedule_tasks(tasks, free_slots, constraints, preferences=None):
    preferences = preferences or {}
    result, unplanned = [], []
    remaining = [
        {**slot, "slot_id": slot.get("slot_id", f"slot-{index + 1}")}
        for index, slot in enumerate(free_slots)
    ]
    work_minutes = dict(constraints.get("existing_deep_work_minutes", {}))
    exercise_days = set(constraints.get("existing_exercise_days", []))
    dependency_end = dict(constraints.get("existing_dependency_end", {}))
    completed_ids = set(constraints.get("completed_dependency_ids", []))
    ai_slots = preferences.get("preferred_slots", {})
    ai_order = preferences.get("priority_order", [])

    def can_add(blocks):
        cap = int(constraints["max_deep_work_minutes"])
        additions = {}
        for block in blocks:
            if block["category"] in ("study", "work"):
                minutes = int((iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
                additions[block["day"]] = additions.get(block["day"], 0) + minutes
        return all(work_minutes.get(day, 0) + minutes <= cap for day, minutes in additions.items())

    for task in _task_order(tasks, ai_order):
        unsatisfied = [item for item in task.get("depends_on", [])
                       if item not in completed_ids and item not in dependency_end]
        if unsatisfied:
            unplanned.append({**task, "reason": "A prerequisite task is not scheduled or completed."})
            continue
        earliest_dependency = max(
            (dependency_end[item] for item in task.get("depends_on", []) if item in dependency_end),
            default=None,
        )
        task_slots = remaining
        if task.get("scheduling_mode") in ("on_the_dot", "prep_and_fixed"):
            main = _fixed_main_block(task, task_slots, constraints)
            if main is None:
                unplanned.append({**task, "reason": "The fixed time, its buffers, or another hard constraint conflicts with free time."})
                continue
            if earliest_dependency and iso(main["start"]) < earliest_dependency:
                unplanned.append({**task, "reason": "The fixed time is before a prerequisite can finish."})
                continue
            candidate_blocks = [main]
            if task["scheduling_mode"] == "prep_and_fixed" and int(task.get("prep_minutes", 0)) > 0:
                prep_task = dict(task)
                prep_task["scheduling_mode"] = "beforehand"
                prep_task["min_lead_days"] = int(task.get("prep_days_before", 1))
                prep_task["deadline"] = iso(task["fixed_start"]).date().isoformat()
                prep_task["buffer_before_minutes"] = 0
                prep_task["buffer_after_minutes"] = 0
                prep_cutoff = iso(task["fixed_start"]) - dt.timedelta(days=int(task.get("prep_days_before", 1)))
                prep_candidates = _candidate_blocks(
                    prep_task, int(task["prep_minutes"]),
                    subtract_planned_slots(task_slots, [main]), constraints,
                    block_type="prep", latest_end=prep_cutoff)
                if earliest_dependency:
                    prep_candidates = [
                        block for block in prep_candidates
                        if iso(block["start"]) >= earliest_dependency
                    ]
                if prep_candidates:
                    target_day = prep_cutoff.date()
                    prep_candidates.sort(key=lambda block: (
                        abs((dt.date.fromisoformat(block["day"]) - target_day).days),
                        iso(block["start"])))
                    prep_candidates[0]["scheduling_mode"] = "prep_and_fixed"
                    candidate_blocks.insert(0, prep_candidates[0])
                else:
                    unplanned.append({**task, "reason": "No preparation block fits before the designated fixed block."})
                    continue
            if not can_add(candidate_blocks):
                unplanned.append({**task, "reason": "The block would exceed the daily deep-work cap."})
                continue
            result.extend(candidate_blocks)
            remaining = subtract_planned_slots(remaining, candidate_blocks)
        else:
            durations = _chunk_durations(task)
            if not durations:
                unplanned.append({**task, "reason": "The task duration cannot be split within the configured chunk limits."})
                continue
            task_blocks = []
            reason = ""
            for duration in durations:
                candidates = _candidate_blocks(task, duration, remaining, constraints)
                candidates = [candidate for candidate in candidates
                              if (earliest_dependency is None or iso(candidate["start"]) >= earliest_dependency)
                              and (task["category"] != "exercise" or (
                                  candidate["day"] not in exercise_days
                                  and candidate["day"] not in {block["day"] for block in task_blocks}))]
                lead_cutoff = None
                if task.get("scheduling_mode") == "beforehand" and task.get("deadline"):
                    lead_cutoff = deadline_cutoff(
                        task["deadline"], constraints.get("deadline_buffer_hours", 0),
                        ZoneInfo(config()["timezone"])) - dt.timedelta(
                            days=int(task.get("min_lead_days", 2)))
                    target_day = deadline_cutoff(
                        task["deadline"], constraints.get("deadline_buffer_hours", 0),
                        ZoneInfo(config()["timezone"])).date() - dt.timedelta(
                            days=int(task.get("min_lead_days", 2)))
                    candidates.sort(key=lambda block: (
                        0 if iso(block["reserved_end"]) <= lead_cutoff else 1,
                        abs((dt.date.fromisoformat(block["day"]) - target_day).days),
                        iso(block["start"])))
                else:
                    candidates.sort(key=lambda block: iso(block["start"]))
                slot_preference = {slot_id: index for index, slot_id in enumerate(
                    ai_slots.get(task["id"], []))}
                if task.get("scheduling_mode") != "asap" and slot_preference:
                    candidates.sort(key=lambda block: (
                        0 if lead_cutoff is None or iso(block["reserved_end"]) <= lead_cutoff else 1,
                        slot_preference.get(block["slot_id"], len(slot_preference)),
                        (abs((dt.date.fromisoformat(block["day"]) - target_day).days)
                         if task.get("scheduling_mode") == "beforehand" and task.get("deadline") else 0),
                        iso(block["start"])))
                chosen = next((candidate for candidate in candidates if can_add(task_blocks + [candidate])), None)
                if chosen is None:
                    reason = "No available slot satisfies the deadline, time window, buffers, day rules, or daily cap."
                    if task.get("deadline"):
                        hard_cutoff = deadline_cutoff(
                            task["deadline"], constraints.get("deadline_buffer_hours", 0),
                            ZoneInfo(config()["timezone"]))
                        if now() > hard_cutoff:
                            reason = (
                                f"The deadline and required buffer passed on {task['deadline']}; "
                                "post-deadline scheduling is not permitted.")
                    break
                chosen["rationale"] = (
                    "Scheduled at the earliest feasible time." if task.get("scheduling_mode") == "asap"
                    else "Scheduled in advance of its deadline." if task.get("scheduling_mode") == "beforehand"
                    else "Scheduled in a constraint-compliant free slot.")
                task_blocks.append(chosen)
                remaining = subtract_planned_slots(remaining, [chosen])
            if reason:
                # Keep any feasible chunks: their unscheduled remainder is reported below.
                unplanned.append({**task, "scheduled_minutes": sum(
                    int((iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
                    for block in task_blocks), "reason": reason})
            result.extend(task_blocks)
            for block in task_blocks:
                minutes = int((iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
                if task["category"] in ("study", "work"):
                    work_minutes[block["day"]] = work_minutes.get(block["day"], 0) + minutes
                if task["category"] == "exercise" and block.get("block_type") != "prep":
                    exercise_days.add(block["day"])
        if task.get("scheduling_mode") in ("on_the_dot", "prep_and_fixed"):
            for block in candidate_blocks:
                if block["category"] in ("study", "work"):
                    work_minutes[block["day"]] = work_minutes.get(block["day"], 0) + int(
                        (iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
                if block["category"] == "exercise" and block.get("block_type") != "prep":
                    exercise_days.add(block["day"])
        if not any(item.get("id") == task["id"] for item in unplanned):
            dependency_end[task["id"]] = max(iso(block["end"]) for block in result if block["task_id"] == task["id"])
            completed_ids.add(task["id"])
    return result, unplanned


def validate_plan(proposed, tasks, free_slots, constraints):
    tasks_by_id = {task["id"]: task for task in tasks}
    grouped = {}
    for block in proposed:
        if not isinstance(block, dict) or block.get("task_id") not in tasks_by_id:
            continue
        task = tasks_by_id[block["task_id"]]
        block_type = block.get("block_type", "main")
        if block_type not in ("main", "prep"):
            continue
        try:
            start, end = iso(block["start"]), iso(block["end"])
            reserved_start, reserved_end = _reservation(block)
        except (KeyError, TypeError, ValueError):
            continue
        duration = int((end - start).total_seconds() // 60)
        expected = (
            int(task.get("prep_minutes", 0)) if block_type == "prep"
            else int(task["duration_mins"]) if task.get("scheduling_mode") in ("on_the_dot", "prep_and_fixed")
            else int(task.get("max_chunk_minutes") or task["duration_mins"])
        )
        if (start >= end or duration <= 0 or duration > expected
                or reserved_start > start or reserved_end < end):
            continue
        if block_type == "prep" and (
                duration != int(task.get("prep_minutes", 0))
                or reserved_start != start or reserved_end != end):
            continue
        if block_type == "main" and (
                reserved_start != start - dt.timedelta(minutes=int(task.get("buffer_before_minutes", 0)))
                or reserved_end != end + dt.timedelta(minutes=int(task.get("buffer_after_minutes", 0)))):
            continue
        if not any(reserved_start >= iso(slot["start"]) and reserved_end <= iso(slot["end"])
                   for slot in free_slots if slot["day"] == start.date().isoformat()):
            continue
        if any(start < iso(event["end"]) and end > iso(event["start"])
               or reserved_start < iso(event["end"]) and reserved_end > iso(event["start"])
               for event in constraints.get("calendar_events", [])):
            continue
        if task.get("deadline") and reserved_end > deadline_cutoff(
                task["deadline"], constraints.get("deadline_buffer_hours", 0), start.tzinfo):
            continue
        if task.get("earliest_start") and start < iso(task["earliest_start"]):
            continue
        if task.get("latest_start") and start > iso(task["latest_start"]):
            continue
        if not _task_allows_day(task, start.date()):
            continue
        if task.get("preferred_day") and start.date().isoformat() != task["preferred_day"]:
            continue
        mode = task.get("scheduling_mode", "asap")
        if mode == "on_the_dot" and (block.get("block_type") != "main" or start != iso(task["fixed_start"])):
            continue
        if mode == "prep_and_fixed" and block.get("block_type") == "main" and start != iso(task["fixed_start"]):
            continue
        if task.get("preferred_time_of_day"):
            window = TIME_OF_DAY_WINDOWS[task["preferred_time_of_day"]]
            if start.timetz().replace(tzinfo=None) < window[0] or end.timetz().replace(tzinfo=None) > window[1]:
                continue
        if block.get("block_type") == "main" and task.get("max_chunk_minutes") and duration > task["max_chunk_minutes"]:
            continue
        grouped.setdefault(task["id"], []).append({
            **block, "day": start.date().isoformat(), "start": start.isoformat(), "end": end.isoformat(),
            "reserved_start": reserved_start.isoformat(), "reserved_end": reserved_end.isoformat(),
            "category": task["category"], "title": block.get("title", task["title"]),
            "source_ref": task.get("source_ref", task["id"]),
            "rationale": str(block.get("rationale", ""))[:240],
            "scheduling_mode": mode,
        })

    work_minutes = dict(constraints.get("existing_deep_work_minutes", {}))
    exercise_days = set(constraints.get("existing_exercise_days", []))
    accepted = []
    by_task = {}
    for task_id, blocks in grouped.items():
        task = tasks_by_id[task_id]
        main_blocks = [block for block in blocks if block.get("block_type", "main") == "main"]
        prep_blocks = [block for block in blocks if block.get("block_type") == "prep"]
        if task.get("scheduling_mode") == "on_the_dot" and len(main_blocks) != 1:
            continue
        if task.get("scheduling_mode") == "prep_and_fixed" and (
                len(main_blocks) != 1 or sum(
                    int((iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
                    for block in prep_blocks) < int(task.get("prep_minutes", 0))):
            continue
        if task.get("scheduling_mode") == "prep_and_fixed" and prep_blocks and any(
                iso(block["end"]) > iso(task["fixed_start"]) - dt.timedelta(
                    days=int(task.get("prep_days_before", 1))) for block in prep_blocks):
            continue
        main_minutes = sum(
            int((iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
            for block in main_blocks)
        if main_minutes > int(task["duration_mins"]):
            continue
        if task.get("min_chunk_minutes") and any(
                int((iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
                < task["min_chunk_minutes"] for block in main_blocks):
            continue
        by_task[task_id] = blocks

    dependencies = dict(constraints.get("existing_dependency_end", {}))
    accepted_task_ids = set(constraints.get("completed_dependency_ids", []))
    for task in _task_order([tasks_by_id[task_id] for task_id in by_task]):
        task_id = task["id"]
        blocks = by_task[task_id]
        if any(dep not in accepted_task_ids and dep not in dependencies for dep in task.get("depends_on", [])):
            continue
        dependency_end = max((dependencies[dep] for dep in task.get("depends_on", []) if dep in dependencies), default=None)
        if dependency_end and min(iso(block["start"]) for block in blocks) < dependency_end:
            continue
        main_blocks = [block for block in blocks if block.get("block_type", "main") == "main"]
        if task["category"] == "exercise":
            main_days = [block["day"] for block in main_blocks]
            if len(set(main_days)) != len(main_days) or any(day in exercise_days for day in main_days):
                continue
        block_work = {}
        for block in blocks:
            if block["category"] in ("study", "work"):
                minutes = int((iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
                block_work[block["day"]] = block_work.get(block["day"], 0) + minutes
        if any(work_minutes.get(day, 0) + minutes > constraints["max_deep_work_minutes"]
               for day, minutes in block_work.items()):
            continue
        if any(_reservation(left)[0] < _reservation(right)[1]
               and _reservation(left)[1] > _reservation(right)[0]
               for index, left in enumerate(accepted + blocks)
               for right in (accepted + blocks)[index + 1:]):
            continue
        accepted.extend(blocks)
        dependencies[task_id] = max(iso(block["end"]) for block in blocks)
        accepted_task_ids.add(task_id)
        if task["category"] == "exercise":
            exercise_days.update(block["day"] for block in main_blocks)
        for work_day, minutes in block_work.items():
            work_minutes[work_day] = work_minutes.get(work_day, 0) + minutes
    return sorted(accepted, key=lambda item: (item["day"], item["start"]))


def validate_and_repair_plan(proposed, tasks, free_slots, constraints):
    return validate_plan(proposed, tasks, free_slots, constraints)


def plan_with_ai(tasks, free_slots, constraints, events=None):
    schema = {
        "type": "object",
        "properties": {
            "priority_order": {"type": "array", "items": {"type": "string"}},
            "preferred_slots": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "task_id": {"type": "string"},
                        "slot_ids": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["task_id", "slot_ids"],
                    "additionalProperties": False,
                },
            },
            "rationale": {"type": "string"},
        },
        "required": ["priority_order", "preferred_slots", "rationale"],
        "additionalProperties": False,
    }
    task_ids = {task["id"] for task in tasks}
    model_tasks = []
    for task in tasks:
        entry = {
            key: task[key] for key in (
                "id", "category", "duration_mins", "deadline", "priority", "scheduling_mode",
                "earliest_start", "latest_start", "fixed_start", "min_lead_days", "prep_minutes",
                "prep_days_before", "buffer_before_minutes", "buffer_after_minutes", "max_chunk_minutes",
                "min_chunk_minutes", "preferred_time_of_day", "allowed_days", "blocked_days", "depends_on",
                "preferred_day",
            ) if key in task
        }
        source_ref = task.get("source_ref", "")
        entry["title"] = (
            "Personal admin reminder" if source_ref.startswith(("reminder:", "deadline:"))
            else task["title"])
        model_tasks.append(entry)
    slots_with_ids = [{**slot, "slot_id": f"slot-{index + 1}"} for index, slot in enumerate(free_slots)]
    model_constraints = dict(constraints)
    if "existing_dependency_end" in model_constraints:
        model_constraints["existing_dependency_end"] = {
            identifier: value.isoformat() if isinstance(value, dt.datetime) else value
            for identifier, value in model_constraints["existing_dependency_end"].items()
        }
    payload = {
        "model": os.environ.get("OPENAI_MODEL", "gpt-6.2-sol"),
        "instructions": (
            "Return a priority order and preferred IDs of the supplied free slots only. "
            "Priority values 4-5 are high and must be scheduled before medium (3) and low (1-2) tasks. "
            "Python will enforce that ordering and may leave low-priority tasks unscheduled when capacity is limited. "
            "Do not produce dates, times, or schedule blocks. Python enforces all deadlines, "
            "fixed appointments, buffers, dependencies, sleep, calendar conflicts, and daily caps. "
            "Do not invent task or slot IDs. Explain the prioritization briefly."),
        "input": json.dumps({
            "tasks": model_tasks,
            "existing_calendar_events": events or constraints.get("calendar_events", []),
            "reminders_and_deadlines": [
                {"task_id": task["id"], "deadline": task.get("deadline")}
                for task in tasks if task.get("deadline")
            ],
            "remaining_free_slots": slots_with_ids,
            "constraints": model_constraints,
        }, ensure_ascii=False),
        "text": {"format": {"type": "json_schema", "name": "time_plan_preferences", "strict": True, "schema": schema}},
    }
    result = json.loads(openai_text(payload))
    if not isinstance(result, dict) or not isinstance(result.get("priority_order"), list) \
            or not isinstance(result.get("preferred_slots"), list) or not isinstance(result.get("rationale"), str):
        raise ValueError("AI returned invalid planner preferences.")
    valid_slots = {slot["slot_id"] for slot in slots_with_ids}
    priority_order = []
    for identifier in result["priority_order"]:
        if identifier in task_ids and identifier not in priority_order:
            priority_order.append(identifier)
    preferred = {}
    for item in result["preferred_slots"]:
        if not isinstance(item, dict) or item.get("task_id") not in task_ids:
            continue
        preferred[item["task_id"]] = [
            slot_id for slot_id in item.get("slot_ids", [])
            if slot_id in valid_slots
        ]
    return {
        "priority_order": priority_order,
        "preferred_slots": preferred,
        "rationale": result["rationale"][:500],
    }


def deterministic_plan(tasks, free_slots, constraints, preferences=None, return_diagnostics=False):
    blocks, unplanned = _schedule_tasks(tasks, free_slots, constraints, preferences)
    return (blocks, unplanned) if return_diagnostics else blocks


def build_time_plan(day=None, use_ai=None, mode=None):
    day = day or now().date()
    settings = config()
    if mode is not None:
        if mode not in ("ai", "code"):
            raise ValueError("Planner mode must be 'ai' or 'code'.")
        requested_mode = mode
    else:
        use_ai = settings.get("planner_use_ai", True) if use_ai is None else use_ai
        if not isinstance(use_ai, bool):
            raise ValueError("planner_use_ai must be true or false.")
        requested_mode = "ai" if use_ai else "code"
    use_ai = requested_mode == "ai"
    week_end = day + dt.timedelta(days=6)
    try:
        max_deep_work = float(settings.get("max_deep_work_hours_per_day", 4.0))
        exercise_target = int(settings.get("exercise_sessions_per_week", 3))
        exercise_duration = int(settings.get("exercise_duration_mins", 45))
        deadline_buffer = int(settings.get("deadline_buffer_hours", 12))
        horizon = int(settings.get("life_admin_horizon_days", 30))
        if not 0 <= exercise_target <= 7 or not 15 <= exercise_duration <= 180 or not 0 <= deadline_buffer <= 72:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid time planner limits in config.json.") from exc
    if not 0.5 <= max_deep_work <= 12 or not 1 <= horizon <= 365:
        raise ValueError("Invalid time planner limits in config.json.")
    constraints = {
        "max_deep_work_minutes": int(max_deep_work * 60),
        "max_deep_work_hours_per_day": max_deep_work,
        "deadline_buffer_hours": deadline_buffer,
        "exercise_sessions_per_week": exercise_target,
        "exercise_duration_mins": exercise_duration,
    }
    con = db()
    try:
        stored = [dict(row) for row in con.execute(
            "select p.*,d.task_id,d.block_type,d.reserved_start,d.reserved_end,"
            "d.buffer_before_minutes,d.buffer_after_minutes,d.scheduling_mode as detail_mode "
            "from plan_blocks p left join plan_block_details d on d.block_id=p.id "
            "where p.day between ? and ?",
            (day.isoformat(), week_end.isoformat()))]
        accepted = [item for item in stored if item["status"] == "accepted"]
        slipped = [item for item in stored if item["status"] == "slipped" and iso(item["end"]) > now()]
        counted = [item for item in stored if item["status"] in ("accepted", "done")]
        committed = [dict(row) for row in con.execute(
            "select p.*,d.task_id,d.block_type,d.reserved_start,d.reserved_end "
            "from plan_blocks p left join plan_block_details d on d.block_id=p.id "
            "where p.status in ('accepted','done')")]
        accepted_work = {}
        accepted_exercise_days = []
        planned_minutes = {}
        accepted_prep_ids = set()
        for block in counted:
            if block["category"] in ("study", "work"):
                accepted_work[block["day"]] = accepted_work.get(block["day"], 0) + int(
                    (iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
            if block["category"] == "exercise" and block.get("block_type") != "prep":
                accepted_exercise_days.append(block["day"])
        candidate_dependency_end = {}
        for block in committed:
            task_id = block.get("task_id") or block["source_ref"]
            if block.get("block_type") == "prep":
                accepted_prep_ids.add(task_id)
            elif task_id:
                planned_minutes[task_id] = planned_minutes.get(task_id, 0) + int(
                    (iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
                candidate_dependency_end[task_id] = max(
                    candidate_dependency_end.get(task_id, iso(block["end"])), iso(block["end"]))
        constraints["existing_deep_work_minutes"] = accepted_work
        constraints["existing_exercise_days"] = accepted_exercise_days
        task_states = {
            row["id"]: dict(row) for row in con.execute("select id,duration_mins,status from tasks")
        }
        constraints["existing_dependency_end"] = {
            identifier: end for identifier, end in candidate_dependency_end.items()
            if (identifier in task_states and (
                task_states[identifier]["status"] == "done"
                or planned_minutes.get(identifier, 0) >= task_states[identifier]["duration_mins"]))
        }
        completed_ids = [identifier for identifier, task in task_states.items() if task["status"] == "done"]
        constraints["completed_dependency_ids"] = list(completed_ids)
        events = [dict(row) for row in con.execute("select start,end,title from events")]
        events.extend({
            "start": item.get("reserved_start") or item["start"],
            "end": item.get("reserved_end") or item["end"], "title": item["title"],
        } for item in accepted + slipped)
        constraints["calendar_events"] = events
        free_slots = compute_free_slots(
            day, events, sleep_start=settings.get("sleep_start", "23:30"),
            sleep_end=settings.get("sleep_end", "07:30"))
        done_refs = {
            row["source_ref"] for row in con.execute(
                "select source_ref from plan_blocks where status in ('accepted','done') and source_ref is not null")
        }
        tasks = []
        for row in con.execute("select * from tasks where status='open'"):
            task = _decoded_task(row)
            if task["id"] in accepted_prep_ids:
                task["prep_minutes"] = 0
            remaining_duration = int(task["duration_mins"]) - planned_minutes.get(task["id"], 0)
            if remaining_duration <= 0:
                continue
            task["duration_mins"] = remaining_duration
            tasks.append(task)
        mails = [dict(row) for row in con.execute("select * from mail where source != 'PDF'")]
        for mail in mails:
            category = life_admin_category(mail)
            analysis = mail_analysis(mail)
            manual = con.execute(
                "select title,email_type,due_date,duration_mins,status,snoozed_until from reminder_manual_edits "
                "where mail_id=?", (mail["id"],)).fetchone()
            if manual:
                manual_deadline = _resolved_deadline(manual["due_date"])
                if (manual["email_type"] == "ignored" or manual["status"] == "done"
                        or (manual["status"] == "snoozed" and manual["snoozed_until"]
                            and manual["snoozed_until"] > day.isoformat())
                        or manual_deadline is None):
                    continue
                category = manual["email_type"]
                dates = [manual_deadline]
                task_title = manual["title"]
                reminder_duration = manual["duration_mins"]
            else:
                dates = analysis["dates"]
                task_title = mail["subject"] or "Review email notice"
            extraction = con.execute(
                "select * from reminder_extractions where mail_id=?", (mail["id"],)).fetchone()
            check = con.execute(
                "select method,user_requested,source_hash from mail_checks where mail_id=?",
                (mail["id"],)).fetchone()
            source_hash = hashlib.sha256((mail["subject"] + "\0" + mail["body"]).encode()).hexdigest()
            ai_override = (
                check and check["method"] == "ai" and check["user_requested"]
                and check["source_hash"] == source_hash)
            ai_items = [dict(item) for item in con.execute(
                "select * from reminder_extraction_items where mail_id=? and source_hash=? "
                "order by item_index,item_id", (mail["id"], source_hash))]
            manual_items = [dict(item) for item in con.execute(
                "select * from reminder_item_manual_edits where mail_id=?", (mail["id"],))]
            ai_items_active = (
                not manual and (
                    bool(manual_items)
                    or (check and check["method"] == "ai" and check["source_hash"] == source_hash
                        and (settings.get("life_admin_use_ai") is True or ai_override))
                    or (settings.get("life_admin_use_ai") is True and bool(ai_items))
                )
            )
            if ai_items_active:
                items_by_id = {item["item_id"]: item for item in ai_items}
                for item_edit in manual_items:
                    items_by_id.setdefault(item_edit["item_id"], {
                        "item_id": item_edit["item_id"],
                        "classification": (
                            "ignored" if item_edit["email_type"] == "ignored"
                            else "clear" if _resolved_deadline(item_edit.get("due_date"))
                            else "ambiguous"),
                        "email_type": item_edit["email_type"],
                        "title": item_edit["title"],
                        "due_date": item_edit.get("due_date"),
                    })
                for item_id, item in items_by_id.items():
                    item_edit = next(
                        (edit for edit in manual_items if edit["item_id"] == item_id), None)
                    item_type = item_edit["email_type"] if item_edit else item["email_type"]
                    item_deadline = _resolved_deadline(
                        item_edit.get("due_date") if item_edit else item.get("due_date"))
                    if (item_type == "ignored" or not item_deadline
                            or (not item_edit and item["classification"] != "clear")):
                        continue
                    item_status = item_edit.get("status", "open") if item_edit else "open"
                    item_snoozed = item_edit.get("snoozed_until") if item_edit else None
                    rid = reminder_id(mail["id"], item_deadline, item_id=item_id)
                    state = con.execute(
                        "select status,snoozed_until from reminder_states where reminder_id=?",
                        (rid,)).fetchone()
                    if not item_edit and state:
                        item_status = state["status"]
                        item_snoozed = state["snoozed_until"]
                    if (item_status == "done" or (item_status == "snoozed" and item_snoozed
                            and item_snoozed > day.isoformat())):
                        continue
                    if not day - dt.timedelta(days=30) <= item_deadline <= min(
                            week_end, day + dt.timedelta(days=horizon)):
                        continue
                    source_ref = f"reminder:{rid}"
                    if source_ref in done_refs:
                        continue
                    task_id = "auto-" + hashlib.sha256(source_ref.encode()).hexdigest()[:20]
                    tasks.append({
                        "id": task_id,
                        "title": item_edit["title"] if item_edit else item["title"],
                        "category": "work",
                        "duration_mins": reminder_duration_mins(
                            item_edit.get("duration_mins") if item_edit else item.get("duration_mins"),
                            item_type),
                        "deadline": item_deadline.isoformat(),
                        "priority": 5 if item_deadline <= day + dt.timedelta(days=2) else 3,
                        "source_ref": source_ref, "scheduling_mode": "beforehand",
                        "min_lead_days": 1, "prep_minutes": 0, "buffer_before_minutes": 0,
                        "buffer_after_minutes": 0, "depends_on": [],
                        "allowed_days": [], "blocked_days": [],
                    })
                continue
            if (not manual and (settings.get("life_admin_use_ai") is True or ai_override) and extraction
                    and extraction["source_hash"] == source_hash):
                if extraction["category"] in ("ignored", "ambiguous"):
                    continue
                category = extraction["email_type"]
                dates = [dt.date.fromisoformat(extraction["due_date"])] if extraction["due_date"] else []
                task_title = extraction["title"]
            if category == "ignored":
                continue
            if not dates and not category:
                continue
            for due_date in dates:
                if not day - dt.timedelta(days=30) <= due_date <= min(week_end, day + dt.timedelta(days=horizon)):
                    continue
                rid = reminder_id(mail["id"], due_date)
                state = con.execute("select status,snoozed_until from reminder_states where reminder_id=?", (rid,)).fetchone()
                if state and state["status"] == "done":
                    continue
                if (state and state["status"] == "snoozed" and state["snoozed_until"]
                        and state["snoozed_until"] > day.isoformat()):
                    continue
                source_ref = f"reminder:{rid}" if category else f"deadline:{mail['id']}:{due_date.isoformat()}"
                if source_ref in done_refs:
                    continue
                task_id = "auto-" + hashlib.sha256(source_ref.encode()).hexdigest()[:20]
                tasks.append({
                    "id": task_id, "title": task_title,
                    "category": "work",
                    "duration_mins": reminder_duration_mins(
                        manual["duration_mins"] if manual else (
                            extraction.get("duration_mins") if extraction else 0),
                        category),
                    "deadline": due_date.isoformat(), "priority": 5 if due_date <= day + dt.timedelta(days=2) else 3,
                    "source_ref": source_ref, "scheduling_mode": "beforehand",
                    "min_lead_days": 1, "prep_minutes": 0, "buffer_before_minutes": 0,
                    "buffer_after_minutes": 0, "depends_on": [], "allowed_days": [], "blocked_days": [],
                })
        accepted_exercise = len(set(accepted_exercise_days))
        exercise_days = [
            (day + dt.timedelta(days=round(index * 6 / max(1, exercise_target - accepted_exercise - 1))))
            for index in range(max(0, exercise_target - accepted_exercise))
        ]
        for index, exercise_day in enumerate(exercise_days):
            task_id = f"exercise:{day.isoformat()}:{index + 1}"
            tasks.append({
                "id": task_id, "title": "Exercise", "category": "exercise",
                "duration_mins": exercise_duration, "deadline": week_end.isoformat(),
                "preferred_day": exercise_day.isoformat(),
                "priority": 2, "source_ref": task_id, "scheduling_mode": "asap",
                "depends_on": [], "allowed_days": [], "blocked_days": [],
            })
        seen_refs = set()
        unique_tasks = []
        for task in tasks:
            ref = task.get("source_ref", task["id"])
            if ref not in seen_refs:
                seen_refs.add(ref)
                unique_tasks.append(task)
        tasks = unique_tasks
        con.commit()
    finally:
        con.close()

    warning = ""
    preferences = {}
    effective_mode = requested_mode if not tasks else "code"
    if use_ai and os.environ.get("OPENAI_API_KEY") and tasks:
        try:
            preferences = plan_with_ai(tasks, free_slots, constraints, events)
            effective_mode = "ai"
        except (OSError, ValueError, KeyError, TypeError, urllib.error.HTTPError) as exc:
            warning = f"AI planner unavailable ({exc}); used deterministic scheduling."
    if use_ai and not os.environ.get("OPENAI_API_KEY"):
        warning = "AI planner enabled but OPENAI_API_KEY is unavailable; used deterministic scheduling."
    if effective_mode == "ai":
        generated, unplanned = _schedule_tasks(tasks, free_slots, constraints, preferences)
    else:
        generated, unplanned = deterministic_plan(
            tasks, free_slots, constraints, return_diagnostics=True)
    blocks = validate_plan(generated, tasks, free_slots, constraints)
    valid_main_minutes = {}
    for block in blocks:
        if block.get("block_type", "main") == "main":
            valid_main_minutes[block["task_id"]] = valid_main_minutes.get(block["task_id"], 0) + int(
                (iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
    known_unplanned = {item["id"]: item for item in unplanned}
    for task in tasks:
        if valid_main_minutes.get(task["id"], 0) < int(task["duration_mins"]):
            existing = known_unplanned.get(task["id"], {**task})
            existing["scheduled_minutes"] = valid_main_minutes.get(task["id"], 0)
            existing.setdefault(
                "reason", "Only part of this task fits the remaining slots; schedule the remainder later.")
            known_unplanned[task["id"]] = existing
    unplanned = list(known_unplanned.values())
    for item in unplanned:
        scheduled_minutes = int(item.get("scheduled_minutes", 0))
        item["priority_level"] = _priority_level(item.get("priority", 3))
        item["remaining_minutes"] = max(
            0, int(item.get("duration_mins", 0)) - scheduled_minutes)
    high_priority_unplanned = [
        item for item in unplanned if item["priority_level"] == "high"]
    if high_priority_unplanned:
        titles = ", ".join(item["title"] for item in high_priority_unplanned[:3])
        high_warning = (
            f"High-priority tasks need attention because they could not be fully scheduled: {titles}.")
        warning = f"{warning} {high_warning}".strip()
    con = db()
    try:
        with con:
            old_ids = [row["id"] for row in con.execute(
                "select id from plan_blocks where status='proposed'")]
            if old_ids:
                con.executemany(
                    "update plan_blocks set status='superseded' where id=?",
                    [(item,) for item in old_ids])
            con.execute("update planner_runs set active=0 where active=1")
            run_cursor = con.execute(
                "insert into planner_runs(week_start,week_end,requested_mode,effective_mode,"
                "warning,ai_rationale,unplanned_json,generated_at,active) "
                "values(?,?,?,?,?,?,?,?,1)",
                (day.isoformat(), week_end.isoformat(), requested_mode, effective_mode,
                 warning, preferences.get("rationale", ""),
                 json.dumps(unplanned, ensure_ascii=False), now().isoformat()))
            run_id = run_cursor.lastrowid
            for block in blocks:
                block_id = hashlib.sha256(
                    f"{run_id}\0{block['source_ref']}\0{block['day']}\0{block['start']}\0{block.get('block_type', 'main')}".encode()
                ).hexdigest()
                con.execute(
                    "insert or replace into plan_blocks values(?,?,?,?,?,?,?,?,?)",
                    (block_id, block["day"], block["start"], block["end"], block["category"],
                     block["title"], block["source_ref"], block["rationale"], "proposed"))
                con.execute(
                    "insert or replace into plan_block_details("
                    "block_id,task_id,block_type,scheduling_mode,reserved_start,reserved_end,"
                    "buffer_before_minutes,buffer_after_minutes,planner_mode,run_id) "
                    "values(?,?,?,?,?,?,?,?,?,?)",
                    (block_id, block.get("task_id"), block.get("block_type", "main"),
                     block.get("scheduling_mode", "asap"), block.get("reserved_start", block["start"]),
                     block.get("reserved_end", block["end"]), block.get("buffer_before_minutes", 0),
                     block.get("buffer_after_minutes", 0), effective_mode, run_id))
    finally:
        con.close()
    return {
        "blocks": blocks,
        "unplanned": unplanned,
        "skipped": [item for item in unplanned if item["priority_level"] == "low"],
        "high_priority_unplanned": high_priority_unplanned,
        "warning": warning,
        "ai_rationale": preferences.get("rationale", ""),
        "requested_mode": requested_mode,
        "effective_mode": effective_mode,
        "run_id": run_id,
    }


def plan_blocks_for(start_day, days=7):
    end_day = start_day + dt.timedelta(days=days - 1)
    con = db()
    try:
        return [dict(row) for row in con.execute(
            "select p.*,d.task_id,d.block_type,d.scheduling_mode as detail_mode,"
            "d.reserved_start,d.reserved_end,d.buffer_before_minutes,d.buffer_after_minutes,"
            "d.planner_mode,d.run_id "
            "from plan_blocks p left join plan_block_details d on d.block_id=p.id "
            "where p.day between ? and ? and p.status not in ('cancelled','superseded') "
            "order by p.day,p.start",
            (start_day.isoformat(), end_day.isoformat()))]
    finally:
        con.close()


def planner_run_for(day=None):
    day = day or now().date()
    con = db()
    try:
        row = con.execute(
            "select * from planner_runs where active=1 and week_start=?",
            (day.isoformat(),)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["unplanned"] = json.loads(result.pop("unplanned_json") or "[]")
        return result
    finally:
        con.close()


def events_for_period(start_day, days=7):
    timezone = ZoneInfo(config()["timezone"])
    start = dt.datetime.combine(start_day, dt.time.min, timezone)
    end = start + dt.timedelta(days=days)
    con = db()
    try:
        rows = [dict(row) for row in con.execute("select * from events")]
        return [row for row in rows if iso(row["start"]) < end and iso(row["end"]) > start]
    finally:
        con.close()


def update_plan_block(block_id, action):
    if action not in ("accept", "done", "slipped"):
        raise ValueError("Invalid plan action.")
    con = db()
    try:
        block = con.execute(
            "select p.*,d.task_id,d.block_type from plan_blocks p "
            "left join plan_block_details d on d.block_id=p.id where p.id=?", (block_id,)).fetchone()
        if not block:
            raise ValueError("Plan block was not found.")
        if action == "accept":
            if block["status"] != "proposed":
                raise ValueError("Only proposed blocks can be accepted.")
            status = "accepted"
        elif action == "done":
            if block["status"] not in ("proposed", "accepted"):
                raise ValueError("This block is no longer active.")
            status = "done"
        else:
            if block["status"] != "accepted":
                raise ValueError("Only accepted blocks can be marked slipped.")
            status = "slipped"
        with con:
            con.execute("update plan_blocks set status=? where id=?", (status, block_id))
            if action == "done":
                task_id = block["task_id"] or block["source_ref"]
                if block["block_type"] != "prep":
                    task = con.execute(
                        "select duration_mins from tasks where id=? and status='open'", (task_id,)).fetchone()
                    if task:
                        completed_blocks = con.execute(
                            "select p.start,p.end from plan_blocks p "
                            "left join plan_block_details d on d.block_id=p.id "
                            "where p.status='done' and coalesce(d.task_id,p.source_ref)=? "
                            "and coalesce(d.block_type,'main')='main'", (task_id,)).fetchall()
                        completed = sum(
                            int((iso(item["end"]) - iso(item["start"])).total_seconds() // 60)
                            for item in completed_blocks)
                        if completed >= task["duration_mins"]:
                            con.execute("update tasks set status='done' where id=?", (task_id,))
                if block["source_ref"] and block["source_ref"].startswith("reminder:"):
                    con.execute(
                        "insert or replace into reminder_states values(?,?,?,?)",
                        (block["source_ref"].removeprefix("reminder:"), "done", None, now().isoformat()))
    finally:
        con.close()


def accept_proposed_blocks(start_day, days=7):
    end_day = start_day + dt.timedelta(days=days - 1)
    con = db()
    try:
        with con:
            cursor = con.execute(
                "update plan_blocks set status='accepted' where status='proposed' and day between ? and ?",
                (start_day.isoformat(), end_day.isoformat()))
        return cursor.rowcount
    finally:
        con.close()


def replan_calendar_conflicts(start_day=None):
    start_day = start_day or now().date()
    end_day = start_day + dt.timedelta(days=6)
    con = db()
    try:
        blocks = [dict(row) for row in con.execute(
            "select p.*,d.reserved_start,d.reserved_end from plan_blocks p "
            "left join plan_block_details d on d.block_id=p.id "
            "where p.status in ('proposed','accepted') and p.day between ? and ?",
            (start_day.isoformat(), end_day.isoformat()))]
        events = [dict(row) for row in con.execute("select start,end from events")]
        conflicted_accepted = []
        has_conflicts = False
        for block in blocks:
            start = iso(block.get("reserved_start") or block["start"])
            end = iso(block.get("reserved_end") or block["end"])
            if any(start < iso(event["end"]) and end > iso(event["start"]) for event in events):
                has_conflicts = True
                if block["status"] == "accepted":
                    conflicted_accepted.append(block["id"])
        if conflicted_accepted:
            with con:
                con.executemany(
                    "update plan_blocks set status='slipped' where id=?",
                    [(block_id,) for block_id in conflicted_accepted])
    finally:
        con.close()
    if not has_conflicts:
        return None
    active_run = planner_run_for(start_day)
    result = build_time_plan(
        start_day, mode=active_run["requested_mode"] if active_run else None)
    return {"slipped": len(conflicted_accepted), **result}


def planner_tasks():
    con = db()
    try:
        return [_decoded_task(row) for row in con.execute(
            "select * from tasks where status='open' order by deadline,priority desc,title")]
    finally:
        con.close()


def planner_health(blocks, tasks, events, settings, unplanned=None):
    warnings = []
    warning_details = {}
    counted = [block for block in blocks if block["status"] in ("proposed", "accepted", "done")]
    deep_work = {}
    exercise_days = set()
    task_by_id = {task["id"]: task for task in tasks}
    planned_main, active_main, planned_prep = {}, {}, {}
    calendar_conflicts = 0
    deadline_violations = 0
    work_after_deadline = 0
    work_after_deadline_titles = set()
    for block in counted:
        start, end = iso(block["start"]), iso(block["end"])
        block_type = block.get("block_type") or "main"
        task_id = block.get("task_id") or block["source_ref"]
        if block_type == "prep":
            planned_prep[task_id] = planned_prep.get(task_id, 0) + int(
                (end - start).total_seconds() // 60)
        else:
            planned_main[task_id] = planned_main.get(task_id, 0) + int(
                (end - start).total_seconds() // 60)
            if block["status"] in ("proposed", "accepted"):
                active_main[task_id] = active_main.get(task_id, 0) + int(
                    (end - start).total_seconds() // 60)
        if block["category"] in ("study", "work"):
            deep_work[block["day"]] = deep_work.get(block["day"], 0) + int(
                (end - start).total_seconds() // 60)
        if block["category"] == "exercise" and block_type != "prep":
            exercise_days.add(block["day"])
        if block["status"] not in ("proposed", "accepted"):
            continue
        reserved_start = iso(block.get("reserved_start") or block["start"])
        reserved_end = iso(block.get("reserved_end") or block["end"])
        if any(reserved_start < iso(event["end"]) and reserved_end > iso(event["start"])
               for event in events):
            calendar_conflicts += 1
            warnings.append(f"Calendar conflict: {block['title']} on {block['day']}.")
        task = task_by_id.get(task_id)
        if task and task.get("deadline"):
            cutoff = deadline_cutoff(
                task["deadline"], int(settings.get("deadline_buffer_hours", 12)), end.tzinfo)
            if reserved_end > cutoff:
                deadline_violations += 1
                warnings.append(f"Deadline buffer violated by {block['title']} on {block['day']}.")
            actual_deadline_cutoff = deadline_cutoff(
                task["deadline"], 0, end.tzinfo)
            if (block["category"] in ("study", "work") and block_type != "prep"
                    and reserved_end > actual_deadline_cutoff):
                work_after_deadline += 1
                work_after_deadline_titles.add(block["title"])
            if (task.get("scheduling_mode") == "beforehand"
                    and reserved_end > cutoff - dt.timedelta(days=int(task.get("min_lead_days", 2)))):
                warnings.append(
                    f"Advance target missed for {block['title']} on {block['day']}; "
                    "the planner used the nearest feasible slot before the deadline.")
        if task and task.get("scheduling_mode") == "on_the_dot" and start != iso(task["fixed_start"]):
            warnings.append(f"Fixed-time violation: {block['title']} was shifted from its requested start.")
        if (task and task.get("scheduling_mode") == "prep_and_fixed"
                and block_type == "main" and start != iso(task["fixed_start"])):
            warnings.append(f"Fixed-time violation: {block['title']} was shifted from its requested start.")
    cap = int(float(settings.get("max_deep_work_hours_per_day", 4)) * 60)
    overloaded_days = []
    for work_day, minutes in deep_work.items():
        if minutes > cap:
            overloaded_days.append(work_day)
            warnings.append(f"Deep-work limit exceeded on {work_day} ({minutes // 60}h {minutes % 60}m).")
    target = int(settings.get("exercise_sessions_per_week", 3))
    skipped_exercise_blocks = max(0, target - len(exercise_days))
    if skipped_exercise_blocks:
        warnings.append(
            f"Exercise target shortfall: {len(exercise_days)} of {target} sessions planned.")
    if work_after_deadline:
        title_summary = ", ".join(sorted(work_after_deadline_titles)[:3])
        warnings.append(
            f"Work scheduled after deadline: {work_after_deadline} block(s)"
            + (f" ({title_summary})" if title_summary else "") + ".")
    unscheduled = []
    for task in tasks:
        fully_planned = planned_main.get(task["id"], 0) >= int(task["duration_mins"])
        prep_planned = (
            task.get("scheduling_mode") != "prep_and_fixed"
            or planned_prep.get(task["id"], 0) >= int(task.get("prep_minutes", 0)))
        if not fully_planned or not prep_planned or active_main.get(task["id"], 0) == 0:
            unscheduled.append(task)
    unscheduled_by_id = {task["id"]: task for task in unscheduled}
    for item in unplanned or []:
        if item.get("category") == "exercise":
            continue
        identifier = item.get("id")
        if identifier and identifier not in unscheduled_by_id:
            unscheduled_by_id[identifier] = dict(item)
    unscheduled = list(unscheduled_by_id.values())
    if unscheduled:
        no_active = sum(active_main.get(task["id"], 0) == 0 for task in unscheduled)
        message = (
            f"{no_active} open task(s) have no active plan block." if no_active == len(unscheduled)
            else f"{len(unscheduled)} open task(s) are missing active plan time.")
        warnings.append(message)
        task_details = []
        for task in unscheduled:
            deadline = f", deadline {task['deadline']}" if task.get("deadline") else ", no deadline set"
            mode = task.get("scheduling_mode", "asap")
            planned = planned_main.get(task["id"], 0)
            reason = task.get("reason")
            if not reason:
                reason = (
                    "A fixed appointment or its buffer may conflict with sleep, events, or another block."
                    if mode == "on_the_dot" else
                    "Both advance preparation and the fixed main block need valid free time."
                    if mode == "prep_and_fixed" else
                    "Prerequisite tasks must be planned and completed before this task can start."
                    if task.get("depends_on") else
                    f"The planner targets {task.get('min_lead_days', 2)} day(s) before the deadline, "
                    "then falls back to a later slot only if it still meets the hard deadline buffer."
                    if mode == "beforehand" else
                    "Review its time window, buffers, day restrictions, dependencies, and daily cap.")
            task_details.append(
                f"{task['title']} ({task['category']}, {task['duration_mins']} min; "
                f"{planned}/{task['duration_mins']} min planned; mode {mode}{deadline}). {reason}")
        warning_details[message] = (
            "Needs scheduling: " + "; ".join(task_details) + " "
            "They may not fit the free time left after sleep, calendar events, the daily deep-work cap, "
            "and any deadline buffer. Review the task details or planner limits, then generate the plan again.")
    return {
        "warnings": warnings,
        "warning_details": warning_details,
        "deep_work_minutes": deep_work,
        "deep_work_cap_minutes": cap,
        "exercise_sessions": len(exercise_days),
        "exercise_target": target,
        "overloaded_days": overloaded_days,
        "work_after_deadline": work_after_deadline,
        "skipped_exercise_blocks": skipped_exercise_blocks,
        "calendar_conflicts": calendar_conflicts,
        "deadline_buffer_violations": deadline_violations,
        "unscheduled_tasks": len(unscheduled),
        "planned_main_minutes": planned_main,
        "planned_prep_minutes": planned_prep,
    }
    text = f"{row['subject']}\n{row['body']}"
    needs_reply = bool(MAIL_REPLY_RE.search(text))
    needs_action = bool(MAIL_ACTION_RE.search(text))
    dates = set()
    previous_end = 0
    for match in MAIL_DATE_RE.finditer(text):
        prefix = MAIL_DATE_BOUNDARY_RE.split(text[previous_end:match.start()])[-1].strip()
        suffix = text[match.end():].lstrip()
        previous_end = match.end()
        has_action = MAIL_ACTION_RE.search(prefix) or MAIL_REPLY_RE.search(prefix)
        explicit_deadline = MAIL_DEADLINE_PREFIX_RE.search(prefix)
        action_date = has_action and MAIL_DATE_CONNECTOR_RE.search(prefix)
        chinese_deadline = (
            re.search(r"(?:请于|请在|须在|应于|在|于)$", prefix)
            and MAIL_CHINESE_DEADLINE_RE.match(suffix)
        )
        if not (explicit_deadline or action_date or chinese_deadline):
            continue
        try:
            if match["year"]:
                date = dt.date(int(match["year"]), int(match["month"]), int(match["day"]))
            else:
                date = dt.datetime.strptime(
                    f"{match['name'][:3]} {match['english_day']} {match['english_year']}", "%b %d %Y"
                ).date()
        except ValueError:
            continue
        dates.add(date)
    category = "reply" if needs_reply else "action" if needs_action or dates else "ignore"
    return {"category": category, "dates": sorted(dates), "uncertain": category != "ignore" and not dates}


def choose_stories(con, kind, limit=5):
    rows = [dict(x) for x in con.execute("select * from stories where kind=? limit 100", (kind,))]
    seen = set(); chosen = []
    feedback = {x["id"]: x["choice"] for x in con.execute("select * from feedback")}
    for row in rows:
        key = re.sub(r"\W+", "", row["title"].lower())[:55]
        if key in seen or feedback.get(row["id"]) == "skip": continue
        seen.add(key); row["feedback"] = feedback.get(row["id"])
        try:
            published = email.utils.parsedate_to_datetime(row["published"])
        except (TypeError, ValueError):
            try: published = dt.datetime.fromisoformat(row["published"])
            except (TypeError, ValueError): published = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
        if published.tzinfo is None: published = published.replace(tzinfo=dt.timezone.utc)
        row["published_at"] = published.timestamp()
        row["new_since_yesterday"] = published >= now() - dt.timedelta(hours=36)
        chosen.append(row)
    chosen.sort(key=lambda r: (r["new_since_yesterday"], r["feedback"] == "open", r["published_at"]), reverse=True)
    return chosen[:limit]


def local_admin_recommendation(brief):
    reminder_rank = {"overdue": 0, "due_soon": 1}
    reminders = [
        item for item in brief.get("reminders", [])
        if item["status"] == "open" and item["priority"] in reminder_rank
    ]
    if reminders:
        item = min(reminders, key=lambda value: (
            reminder_rank[value["priority"]], value["date"], value["title"].lower()))
        delay = abs(item["days_until_due"])
        reason = "This notice is overdue." if item["days_until_due"] < 0 else (
            "This notice is due today." if delay == 0 else f"This notice is due in {delay} days.")
        return {
            "status": "ready", "priority_title": item["title"],
            "reason": reason + " Check the original source before acting.",
            "next_step": "Review the source and decide what to do.",
            "source": f"Local life-admin reminder · {item['source']}",
        }
    current = now()
    blocks = [
        item for item in brief.get("plan_today", [])
        if item["status"] in ("proposed", "accepted") and iso(item["end"]) > current
    ]
    if blocks:
        item = min(blocks, key=lambda value: (
            value["status"] != "accepted", iso(value["start"]), value["title"].lower()))
        next_step = "Review and accept this proposed block." if item["status"] == "proposed" else "Prepare for this accepted block."
        return {
            "status": "ready", "priority_title": item["title"],
            "reason": f"On today's plan at {iso(item['start']).strftime('%H:%M')}.",
            "next_step": next_step, "source": "Local time plan",
        }
    return None


def build_brief(day=None, use_ai=False, use_ai_extract=False):
    day = day or now().date(); con = db()
    old_row = con.execute("select body from briefs where day=?", (day.isoformat(),)).fetchone()
    old = json.loads(old_row["body"]) if old_row else {}
    events = [dict(x) for x in con.execute("select * from events")]
    mails = [dict(x) for x in con.execute("select * from mail where source != 'PDF'")]
    due = []
    review_needed = []
    horizon = config().get("life_admin_horizon_days", 30)
    if not isinstance(horizon, int) or isinstance(horizon, bool) or not 1 <= horizon <= 365:
        con.close()
        raise ValueError("life_admin_horizon_days must be an integer from 1 to 365.")
    reminder_states = {
        row["reminder_id"]: dict(row)
        for row in con.execute("select * from reminder_states")
    }
    manual_edits = {
        row["mail_id"]: dict(row)
        for row in con.execute("select * from reminder_manual_edits")
    }
    manual_item_edits = {
        row["item_id"]: dict(row)
        for row in con.execute("select * from reminder_item_manual_edits")
    }
    reminders = []
    verification_by_mail = {}
    ai_admin_entries_by_mail = {}
    ai_extraction_enabled = config().get("life_admin_use_ai") is True
    for row in mails:
        a = mail_analysis(row)
        reminder_category = life_admin_category(row)
        source_hash = hashlib.sha256((row["subject"] + "\0" + row["body"]).encode()).hexdigest()
        manual = manual_edits.get(row["id"])
        if manual:
            manual_status = manual["status"]
            snoozed_until = manual.get("snoozed_until")
            if (manual_status == "snoozed"
                    and (not snoozed_until or snoozed_until <= day.isoformat())):
                manual_status, snoozed_until = "open", None
                with con:
                    con.execute(
                        "update reminder_manual_edits set status='open',snoozed_until=null,updated_at=? "
                        "where mail_id=?",
                        (now().isoformat(), row["id"]))
                manual.update({"status": manual_status, "snoozed_until": None})
            email_type = manual["email_type"]
            deadline = _resolved_deadline(manual.get("due_date"))
            classification = (
                "ignored" if email_type == "ignored"
                else "clear" if deadline else "ambiguous")
            verification = {
                "source_hash": source_hash, "method": "human",
                "classification": classification, "reason": manual.get("notes", ""),
                "status": "human edited",
            }
            verification_by_mail[row["id"]] = verification
            if classification == "ambiguous":
                review_needed.append({
                    "mail_id": row["id"], "title": manual["title"],
                    "source": row["source"], "sender": row["sender"],
                    "body": row["body"],
                    "reason": manual.get("notes") or "This actionable reminder has no resolved deadline.",
                })
            if deadline and email_type != "ignored":
                if manual_status != "done" and day <= deadline <= day + dt.timedelta(days=7):
                    due.append({
                        "date": deadline.isoformat(), "title": manual["title"],
                        "source": row["source"], "mail_id": row["id"],
                        "category": email_type,
                    })
                if day - dt.timedelta(days=30) <= deadline <= day + dt.timedelta(days=horizon):
                    matching_events = [
                        event["title"] for event in events
                        if iso(event["start"]).date() == deadline
                    ]
                    time_tag = urgency_time_tag(deadline, day, manual_status)
                    reminders.append({
                        "id": reminder_id(row["id"], deadline),
                        "date": deadline.isoformat(),
                        "title": manual["title"],
                        "source": row["source"],
                        "sender": row["sender"],
                        "received": row["received"],
                        "mail_id": row["id"],
                        "category": email_type,
                        "email_type": email_type,
                        "amount": manual["amount"],
                        "confidence": None,
                        "evidence_quote": "",
                        "date_ambiguous": False,
                        "alternate_dates": [],
                        "days_until_due": (deadline - day).days,
                        "priority": time_tag,
                        "time_tag": time_tag,
                        "lead_days": REMINDER_LEAD_DAYS.get(
                            email_type, REMINDER_LEAD_DAYS["others"]),
                        "event_titles": matching_events,
                        "status": manual_status,
                        "snoozed_until": snoozed_until,
                        "extraction_warning": "",
                        "verification_status": "human edited",
                        "verification_reason": manual.get("notes", ""),
                        "manual_notes": manual.get("notes", ""),
                        "body": row["body"],
                    })
            continue
        stored_check = con.execute(
            "select * from mail_checks where mail_id=?", (row["id"],)).fetchone()
        if not stored_check or stored_check["source_hash"] != source_hash:
            classification, check_reason = code_mail_classification(a, reminder_category)
            save_mail_check(con, row["id"], source_hash, "code", classification, check_reason)
            verification = {
                "source_hash": source_hash, "method": "code",
                "classification": classification, "reason": check_reason,
            }
        else:
            verification = dict(stored_check)
            if (verification["method"] == "ai" and not ai_extraction_enabled
                    and not verification.get("user_requested", 0)):
                classification, check_reason = code_mail_classification(a, reminder_category)
                save_mail_check(
                    con, row["id"], source_hash, "code", classification, check_reason)
                verification = {
                    "source_hash": source_hash, "method": "code",
                    "classification": classification, "reason": check_reason,
                }
        verification["status"] = verification_label(
            verification["method"], verification["classification"])
        verification_by_mail[row["id"]] = verification
        stored_ai_items = [dict(item) for item in con.execute(
            "select * from reminder_extraction_items where mail_id=? and source_hash=? "
            "order by item_index,item_id", (row["id"], source_hash))]
        item_edits_for_mail = [
            item for item in manual_item_edits.values() if item["mail_id"] == row["id"]
        ]
        extraction_warning = ""
        if (use_ai_extract and ai_extraction_enabled
                and reminder_category != "ignored"
                and not os.environ.get("OPENAI_API_KEY")):
            extraction_warning = (
                "AI extraction skipped: configure OPENAI_API_KEY; showing rule-based results.")
        if ((use_ai or use_ai_extract) and ai_extraction_enabled
                and os.environ.get("OPENAI_API_KEY")
                and (reminder_category != "ignored" or a["uncertain"])
                and (a["uncertain"] or len(a["possible_dates"]) > 1
                     or (use_ai_extract and reminder_category != "ignored"))):
            try:
                fresh_items = extract_admin_with_ai(row, a)
                if fresh_items is not None:
                    classification, reason = aggregate_extraction_classification(fresh_items)
                    with con:
                        save_admin_extractions(con, row["id"], source_hash, fresh_items)
                        save_mail_check(
                            con, row["id"], source_hash, "ai", classification, reason)
                    verification = {
                        "source_hash": source_hash, "method": "ai",
                        "classification": classification, "reason": reason,
                        "user_requested": 0,
                        "status": verification_label("ai", classification),
                    }
                    verification_by_mail[row["id"]] = verification
                    stored_ai_items = [dict(item) for item in con.execute(
                        "select * from reminder_extraction_items where mail_id=? and source_hash=? "
                        "order by item_index,item_id", (row["id"], source_hash))]
            except (OSError, ValueError, KeyError, TypeError, urllib.error.HTTPError):
                extraction_warning = "AI extraction unavailable; verify the source."
        if stored_ai_items and ai_extraction_enabled and verification["method"] != "ai":
            classification, reason = aggregate_extraction_classification(stored_ai_items)
            save_mail_check(con, row["id"], source_hash, "ai", classification, reason)
            verification = {
                "source_hash": source_hash, "method": "ai",
                "classification": classification, "reason": reason,
                "user_requested": 0,
                "status": verification_label("ai", classification),
            }
            verification_by_mail[row["id"]] = verification
        ai_items_active = (
            verification["method"] == "ai"
            and (ai_extraction_enabled or verification.get("user_requested", 0))
        ) or bool(item_edits_for_mail)
        if ai_items_active:
            items_by_id = {item["item_id"]: item for item in stored_ai_items}
            for item_edit in item_edits_for_mail:
                items_by_id.setdefault(item_edit["item_id"], {
                    "item_id": item_edit["item_id"], "item_index": len(items_by_id),
                    "category": item_edit["email_type"], "email_type": item_edit["email_type"],
                    "classification": (
                        "ignored" if item_edit["email_type"] == "ignored"
                        else "clear" if _resolved_deadline(item_edit.get("due_date"))
                        else "ambiguous"),
                    "title": item_edit["title"], "due_date": item_edit.get("due_date"),
                    "amount": item_edit.get("amount", ""), "confidence": None,
                    "duration_mins": item_edit.get("duration_mins", 0),
                    "evidence_quote": "", "reason": item_edit.get("notes", ""),
                })
            if not items_by_id:
                placeholder_id = extraction_placeholder_id(row["id"], source_hash)
                items_by_id[placeholder_id] = {
                    "item_id": placeholder_id, "item_index": 0, "category": "ignored",
                    "email_type": "ignored", "classification": "ignored", "title": "",
                    "due_date": None, "amount": "", "confidence": None,
                    "evidence_quote": "", "reason": verification.get(
                        "reason", "AI found no actionable reminder in this email."),
                }
            item_entries = []
            for item in sorted(
                    items_by_id.values(), key=lambda value: (value.get("item_index", 0), value["item_id"])):
                item_id = item["item_id"]
                item_edit = manual_item_edits.get(item_id)
                email_type = item_edit["email_type"] if item_edit else item["email_type"]
                deadline = _resolved_deadline(
                    item_edit.get("due_date") if item_edit else item.get("due_date"))
                classification = (
                    "ignored" if email_type == "ignored"
                    else "clear" if deadline
                    else "ambiguous" if item_edit
                    else item["classification"])
                title = (
                    item_edit["title"] if item_edit else item.get("title")
                ) or f"{row['subject'] or 'Untitled email'} · Item needs review"
                item_reason = (
                    item_edit.get("notes", "") if item_edit else item.get("reason", ""))
                status = item_edit.get("status", "open") if item_edit else "open"
                snoozed_until = item_edit.get("snoozed_until") if item_edit else None
                if not item_edit and deadline:
                    identifier = reminder_id(row["id"], deadline, item_id=item_id)
                    state = reminder_states.get(identifier, {})
                    status = state.get("status", "open")
                    snoozed_until = state.get("snoozed_until")
                if (status == "snoozed"
                        and (not snoozed_until or snoozed_until <= day.isoformat())):
                    status, snoozed_until = "open", None
                    if item_edit:
                        with con:
                            con.execute(
                                "update reminder_item_manual_edits set status='open',"
                                "snoozed_until=null,updated_at=? where item_id=?",
                                (now().isoformat(), item_id))
                        item_edit.update({"status": "open", "snoozed_until": None})
                reminder_items = []
                if classification == "ambiguous":
                    review_needed.append({
                        "mail_id": row["id"], "item_id": item_id, "title": title,
                        "source": row["source"], "sender": row["sender"], "body": row["body"],
                        "reason": (
                            "AI also found this notice ambiguous: " + item_reason
                            if item_reason and not item_edit
                            else item_reason or "The AI could not resolve this reminder item."),
                    })
                if (classification == "clear" and deadline
                        and day <= deadline <= day + dt.timedelta(days=7)):
                    due.append({
                        "date": deadline.isoformat(), "title": title,
                        "source": row["source"], "mail_id": row["id"],
                        "item_id": item_id, "category": email_type,
                    })
                if (classification == "clear" and deadline
                        and day - dt.timedelta(days=30) <= deadline <= day + dt.timedelta(days=horizon)):
                    identifier = reminder_id(row["id"], deadline, item_id=item_id)
                    matching_events = [
                        event["title"] for event in events
                        if iso(event["start"]).date() == deadline
                    ]
                    time_tag = urgency_time_tag(deadline, day, status)
                    reminder = {
                        "id": identifier, "item_id": item_id,
                        "date": deadline.isoformat(), "title": title,
                        "source": row["source"], "sender": row["sender"],
                        "received": row["received"], "mail_id": row["id"],
                        "category": email_type, "email_type": email_type,
                        "amount": item_edit["amount"] if item_edit else item.get("amount", ""),
                        "duration_mins": reminder_duration_mins(
                            item_edit.get("duration_mins") if item_edit else item.get("duration_mins"),
                            email_type),
                        "confidence": item.get("confidence"),
                        "evidence_quote": "" if item_edit else item.get("evidence_quote", ""),
                        "date_ambiguous": bool(item.get("date_ambiguous", False)) and not item_edit,
                        "alternate_dates": [],
                        "days_until_due": (deadline - day).days,
                        "priority": time_tag, "time_tag": time_tag,
                        "lead_days": REMINDER_LEAD_DAYS.get(email_type, REMINDER_LEAD_DAYS["others"]),
                        "event_titles": matching_events, "status": status,
                        "snoozed_until": snoozed_until,
                        "extraction_warning": extraction_warning,
                        "verification_status": "human edited" if item_edit else verification_label(
                            "ai", item["classification"]),
                        "verification_reason": item_reason,
                        "manual_notes": item_reason if item_edit else "",
                        "body": row["body"],
                    }
                    reminders.append(reminder)
                    reminder_items.append(reminder)
                item_entries.append({
                    "mail_id": row["id"], "item_id": item_id,
                    "title": title, "sender": row["sender"], "source": row["source"],
                    "body": row["body"], "category": email_type,
                    "email_type": email_type, "classification": classification,
                    "method": "human" if item_edit else "ai",
                    "verification_status": "human edited" if item_edit else verification_label(
                        "ai", item["classification"]),
                    "amount": item_edit["amount"] if item_edit else item.get("amount", ""),
                    "reason": item_reason, "date": deadline.isoformat() if deadline else "",
                    "reminders": reminder_items, "status": status,
                    "manual_notes": item_reason if item_edit else "",
                    "manual_edited": bool(item_edit), "extraction_warning": extraction_warning,
                })
            ai_admin_entries_by_mail[row["id"]] = item_entries
            continue

        extracted = None
        review_entry = None
        if a["uncertain"] or (
                reminder_category != "ignored" and len(a["possible_dates"]) > 1):
            reason = (
                "Action keywords were found, but rule-based date parsing could not confirm a supported date."
                if a["uncertain"] else "The message contains multiple possible dates; the correct date needs confirmation."
            )
            if not ai_extraction_enabled:
                reason += " AI extraction is disabled; review the source manually."
            elif not os.environ.get("OPENAI_API_KEY"):
                reason += " AI could not run because no API key is configured; review the source manually."
            elif not use_ai_extract:
                reason += " No AI check has been run yet."
            review_entry = {
                "mail_id": row["id"], "title": row["subject"], "source": row["source"],
                "sender": row["sender"], "body": row["body"],
                "reason": reason,
            }
        if extracted and extracted["category"] == "ignored":
            continue
        if extracted and extracted["category"] == "ambiguous":
            if review_entry is None:
                review_entry = {
                    "mail_id": row["id"], "title": row["subject"], "source": row["source"],
                    "sender": row["sender"], "body": row["body"],
                }
            review_entry["reason"] = "AI also found this notice ambiguous: " + extracted.get(
                "reason", "it could not confirm a supported category or date.")
            review_needed.append(review_entry)
            continue
        if extracted:
            review_entry = None
        elif review_entry and extraction_warning:
            review_entry["reason"] = (
                f"{extraction_warning} Review the source and try again.")
        elif extraction_warning and (a["uncertain"] or len(a["possible_dates"]) > 1):
            review_entry = {
                "mail_id": row["id"], "title": row["subject"], "source": row["source"],
                "sender": row["sender"], "body": row["body"],
                "reason": f"{extraction_warning} Review the source and try again.",
            }
        if review_entry:
            review_needed.append(review_entry)
        if verification["classification"] == "ambiguous":
            continue

        selected_due_dates = (
            [extracted["due_date"]] if extracted else a["dates"])
        for date in selected_due_dates:
            if (verification["classification"] == "clear"
                    and day <= date <= day + dt.timedelta(days=7)):
                due.append({"date":date.isoformat(), "title":row["subject"], "source":row["source"], "mail_id":row["id"], "category":a["category"]})
        if reminder_category == "ignored" and not extracted:
            continue
        selected_dates = [extracted["due_date"]] if extracted else a["dates"]
        selected_category = (
            extracted.get("email_type", extracted["category"]) if extracted else reminder_category)
        for date in selected_dates:
            if not day - dt.timedelta(days=30) <= date <= day + dt.timedelta(days=horizon):
                continue
            identifier = reminder_id(row["id"], date)
            state = reminder_states.get(identifier, {})
            status = state.get("status", "open")
            snoozed_until = state.get("snoozed_until")
            if status == "snoozed" and snoozed_until and snoozed_until <= day.isoformat():
                status, snoozed_until = "open", None
            matching_events = [
                event["title"] for event in events
                if iso(event["start"]).date() == date
            ]
            lead_days = REMINDER_LEAD_DAYS.get(selected_category, REMINDER_LEAD_DAYS["others"])
            countdown = (date - day).days
            time_tag = urgency_time_tag(date, day, status)
            reminders.append({
                "id": identifier,
                "date": date.isoformat(),
                "title": extracted["title"] if extracted else row["subject"],
                "source": row["source"],
                "sender": row["sender"],
                "received": row["received"],
                "mail_id": row["id"],
                "category": selected_category,
                "email_type": selected_category,
                "amount": extracted["amount"] if extracted else a["amount"],
                "confidence": extracted["confidence"] if extracted else None,
                "evidence_quote": extracted["evidence_quote"] if extracted else "",
                "date_ambiguous": date in a["ambiguous_dates"] and not extracted,
                "alternate_dates": [
                    item["alternate_date"].isoformat()
                    for item in a["date_matches"]
                    if item["date"] == date and item["alternate_date"]
                ],
                "days_until_due": countdown,
                "priority": time_tag,
                "time_tag": time_tag,
                "lead_days": lead_days,
                "event_titles": matching_events,
                "status": status,
                "snoozed_until": snoozed_until,
                "extraction_warning": extraction_warning,
                "verification_status": verification["status"],
                "verification_reason": verification.get("reason", ""),
                "body": row["body"],
            })
    due.sort(key=lambda x:x["date"])
    reminders.sort(key=lambda item: (
        item["status"] != "open",
        item["date"],
        item["title"].lower(),
    ))
    reminders_by_mail = {}
    for reminder in reminders:
        reminders_by_mail.setdefault(reminder["mail_id"], []).append(reminder)
    review_by_mail = {item["mail_id"]: item for item in review_needed}
    admin_entries = []
    for row in mails:
        verification = verification_by_mail[row["id"]]
        manual = manual_edits.get(row["id"])
        if manual:
            email_type = manual["email_type"]
            deadline = _resolved_deadline(manual.get("due_date"))
            classification = (
                "ignored" if email_type == "ignored"
                else "clear" if deadline else "ambiguous")
            admin_entries.append({
                "mail_id": row["id"],
                "title": manual["title"],
                "sender": row["sender"],
                "source": row["source"],
                "body": row["body"],
                "category": email_type,
                "email_type": email_type,
                "classification": classification,
                "method": "human",
                "verification_status": "human edited",
                "amount": manual["amount"],
                "reason": manual.get("notes", ""),
                "date": deadline.isoformat() if deadline else "",
                "reminders": reminders_by_mail.get(row["id"], []),
                "manual_notes": manual.get("notes", ""),
                "status": manual["status"],
                "snoozed_until": manual.get("snoozed_until"),
                "manual_edited": True,
            })
            continue
        if row["id"] in ai_admin_entries_by_mail:
            admin_entries.extend(ai_admin_entries_by_mail[row["id"]])
            continue
        extraction = con.execute(
            "select category,email_type,due_date,reason,amount from reminder_extractions "
            "where mail_id=? and source_hash=?",
            (row["id"], verification["source_hash"])).fetchone()
        email_type = extraction["email_type"] if extraction else life_admin_category(row)
        if email_type not in EMAIL_TYPES:
            email_type = "others"
        resolved_date = ""
        if verification["classification"] != "ambiguous":
            if extraction and extraction["category"] not in ("ignored", "ambiguous"):
                resolved_date = extraction["due_date"] or ""
            elif verification["classification"] == "clear":
                code_dates = mail_analysis(row)["possible_dates"]
                if len(code_dates) == 1:
                    resolved_date = code_dates[0].isoformat()
        review_entry = review_by_mail.get(row["id"])
        admin_entries.append({
            "mail_id": row["id"],
            "title": row["subject"] or "Untitled email",
            "sender": row["sender"],
            "source": row["source"],
            "body": row["body"],
            "category": email_type,
            "email_type": email_type,
            "classification": verification["classification"],
            "method": verification["method"],
            "verification_status": verification["status"],
            "amount": (
                extraction["amount"] if extraction and extraction["amount"]
                else mail_analysis(row)["amount"]),
            "reason": (
                review_entry.get("reason", "") if review_entry
                else verification.get("reason", "")),
            "date": resolved_date,
            "reminders": reminders_by_mail.get(row["id"], []),
            "status": "open",
            "manual_notes": "",
            "manual_edited": False,
        })
    def admin_entry_sort_key(item):
        deadline = None if item["classification"] == "ambiguous" else _resolved_deadline(item.get("date"))
        return (
            deadline is None,
            deadline or dt.date.max,
            item.get("mail_id", ""),
            item.get("item_id", ""),
            item.get("title", "").casefold(),
        )
    admin_entries.sort(key=admin_entry_sort_key)
    today_events = [e for e in events if iso(e["start"]).date() == day]
    news, papers = choose_stories(con,"news"), choose_stories(con,"paper")
    interests = config().get("learning_interests", [])
    papers.sort(key=lambda p: sum(t.lower() in p["title"].lower() for t in interests),reverse=True)
    clashes = []
    for d in due:
        if any(iso(e["start"]).date().isoformat() == d["date"] for e in events): clashes.append(d["title"])
    plan_today = [
        dict(row) for row in con.execute(
            "select * from plan_blocks where day=? and status in ('proposed','accepted') order by start",
            (day.isoformat(),))
    ]
    brief = {"day":day.isoformat(),"events":today_events,"due":due,"news":news,"learning":papers[:3],"clashes":clashes,"reminders":reminders,"review_needed":review_needed,"admin_entries":admin_entries,"plan_today":plan_today,"counts":{"mail":len(mails),"calendar":len(events)}}
    evidence = {"events": today_events, "due": due, "reminders": reminders, "plan_today": plan_today, "learning": papers[:3]}
    brief["evidence_hash"] = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    local_priority = local_admin_recommendation(brief)
    if local_priority:
        brief["agent"] = local_priority
    elif old.get("evidence_hash") == brief["evidence_hash"] and old.get("agent", {}).get("status") == "ready":
        brief["agent"] = old["agent"]
    elif use_ai and os.environ.get("OPENAI_API_KEY"):
        try: brief["agent"] = agent_recommendation(brief)
        except (OSError, ValueError, KeyError, TypeError): brief["agent"] = {"status": "unavailable"}
    else:
        brief["agent"] = {"status": "needs_update" if os.environ.get("OPENAI_API_KEY") else "not_configured"}
    con.execute("insert or replace into briefs values(?,?,?)", (day.isoformat(),json.dumps(brief),now().isoformat()))
    con.commit(); con.close(); return brief


def _openai_connect(address, timeout, source_address=None):
    """Try IPv4 before the system resolver's order; fall back for IPv6-only networks."""
    host, port = address
    try:
        ipv4_addresses = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    except socket.gaierror:
        ipv4_addresses = ()
    for _, _, _, _, target in ipv4_addresses:
        try:
            connect_timeout = min(timeout, 5) if isinstance(timeout, (int, float)) else 5
            return socket.create_connection(target, timeout=connect_timeout, source_address=source_address)
        except OSError:
            continue
    return socket.create_connection(address, timeout=timeout, source_address=source_address)


class _OpenAIHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _openai_connect


class _OpenAIHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, request):
        return self.do_open(_OpenAIHTTPSConnection, request, context=self._context)


def openai_text(payload, *, timeout=25):
    key = os.environ.get("OPENAI_API_KEY")
    if not key: raise ValueError("OPENAI_API_KEY is not configured")
    req = urllib.request.Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode(),
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    opener = urllib.request.build_opener(_OpenAIHTTPSHandler(context=ssl.create_default_context()))
    with opener.open(req, timeout=timeout) as resp: result = json.load(resp)
    return "\n".join(c.get("text", "") for o in result.get("output", [])
                     for c in o.get("content", []) if c.get("type") == "output_text")


def openai_error_message(error):
    """Turn API status codes into useful guidance without displaying secret data."""
    try:
        detail = json.load(error).get("error", {})
        code = detail.get("code")
    except (OSError, ValueError, TypeError, AttributeError):
        code = None
    if error.code == 401 or code == "invalid_api_key":
        return "OpenAI API key 无效。请检查项目目录中的 API.txt 是否包含完整密钥，然后重启服务。"
    if code == "insufficient_quota":
        return "OpenAI API 额度不足。请检查项目余额或用量限制。"
    if error.code == 429:
        return "OpenAI API 请求过于频繁，请稍后重试。"
    if error.code == 403:
        return "当前 API key 没有访问所选模型的权限，请检查项目权限或 OPENAI_MODEL。"
    if error.code == 404:
        return "所选 OPENAI_MODEL 不可用，请检查模型名称或项目权限。"
    return f"OpenAI API 请求失败（HTTP {error.code}），请稍后重试。"


def tarot_openai_error_message(error):
    """Give tarot errors in English without exposing API response details."""
    if error.code == 401:
        return "Your OpenAI API key is invalid. Check API.txt and restart the app."
    if error.code == 429:
        return "The OpenAI API is busy or out of quota. Check your usage and try again."
    if error.code == 403:
        return "This API key cannot access the selected model. Check your project permissions or OPENAI_MODEL."
    if error.code == 404:
        return "The selected OpenAI model is unavailable. Check OPENAI_MODEL."
    return f"The OpenAI API returned HTTP {error.code}. Please try again later."


def reset_companion_session(clear_legacy=False):
    """Start fresh; optionally remove records written by older app versions."""
    with PET_LOCK, TAROT_LOCK:
        PET_SESSION["pet"] = None
        PET_SESSION["messages"].clear()
        TAROT_SESSION.clear()
        if clear_legacy and DB.exists():
            con = sqlite3.connect(DB)
            try:
                with con:
                    for table in ("tarot_readings", "pet_messages", "pet"):
                        con.execute(f"drop table if exists {table}")
            finally:
                con.close()


def get_pet():
    with PET_LOCK:
        pet = PET_SESSION["pet"]
        return (pet.copy() if pet else None), [item.copy() for item in PET_SESSION["messages"][-8:]]


def adopt_pet(species, name):
    name = name.strip()
    if species not in PET_TYPES or not 1 <= len(name) <= 24 or any(ord(char) < 32 for char in name):
        raise ValueError("Choose a pet and a name of 1–24 characters.")
    with PET_LOCK:
        if PET_SESSION["pet"]:
            raise ValueError("You already have a pet.")
        PET_SESSION["pet"] = {"species": species, "name": name, "adopted_at": now().isoformat()}
    return f"{name} is home. Say hello below."


def talk_to_pet(message):
    message = message.strip()
    if not 1 <= len(message) <= 500:
        raise ValueError("Write a message of 1–500 characters.")
    with PET_LOCK:
        pet, history = get_pet()
        if not pet: raise ValueError("Adopt a pet first.")
        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("Add your OpenAI key to API.txt and restart the app.")
        payload = {
            "model": os.environ.get("OPENAI_MODEL", "gpt-6.2-sol"),
            "instructions": ("You are a small companion in a personal notebook. Use the supplied pet name, "
                             "species and personality. Always reply in natural English, even if the user writes "
                             "in another language. Do not include Chinese or other non-English text. "
                             "Be warm, playful and brief (1–3 sentences). Speak like a small pet with personality, "
                             "not a productivity assistant. Do not claim to have seen the user's calendar, email, "
                             "private data, or surroundings. Do not make up memories outside the supplied conversation. "
                             "Do not claim to be a real animal. Return only the reply text."),
            "input": json.dumps({"pet": {"name": pet["name"], "species": pet["species"],
                                           "personality": PET_TYPES[pet["species"]][1]},
                                 "recent_messages": [{"role": item["role"], "text": item["body"]} for item in history[-6:]],
                                 "user_message": message}, ensure_ascii=False),
        }
        try:
            answer = openai_text(payload).strip()
            if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", answer):
                payload["instructions"] += " Your previous reply was not in English. Rewrite it in English only."
                answer = openai_text(payload).strip()
            if not 1 <= len(answer) <= 600:
                raise ValueError("Invalid pet response")
            if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", answer):
                raise ValueError("Pet reply was not in English")
        except urllib.error.HTTPError as exc:
            raise RuntimeError(pet_openai_error_message(exc)) from exc
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise RuntimeError("Pet reply is unavailable. Check your API key and network, then try again.") from exc
        stamp = now().isoformat()
        PET_SESSION["messages"].extend((
            {"role": "user", "body": message, "created_at": stamp},
            {"role": "pet", "body": answer, "created_at": stamp},
        ))
        del PET_SESSION["messages"][:-40]
    return f"{pet['name']} replied."


def pet_openai_error_message(error):
    """Keep pet-specific API errors in English without leaking credentials."""
    try:
        code = json.load(error).get("error", {}).get("code")
    except (OSError, ValueError, TypeError, AttributeError):
        code = None
    if error.code == 401 or code == "invalid_api_key":
        return "The OpenAI API key is invalid. Check API.txt and restart the app."
    if code == "insufficient_quota":
        return "The OpenAI API has no remaining quota. Check your project usage."
    if error.code == 429:
        return "The OpenAI API is busy. Please try again shortly."
    if error.code == 403:
        return "This API key cannot access the selected model. Check your project settings."
    if error.code == 404:
        return "The selected AI model is unavailable. Check OPENAI_MODEL."
    return f"The OpenAI API request failed (HTTP {error.code}). Please try again."


def get_daily_tarot(day=None):
    """Return this run's latest card and reading for a day, if any."""
    day = day or now().date()
    day = day.isoformat() if isinstance(day, dt.date) else day
    with TAROT_LOCK:
        saved = TAROT_SESSION.get(day)
        return ({"card": saved["card"], "reading": saved["reading"].copy(), "day": day,
                 "question": saved.get("question"), "answer": saved.get("answer")}
                if saved else None)


def draw_daily_tarot(day=None):
    """Draw a new card and keep the latest reading for this run."""
    day = day or now().date()
    if isinstance(day, str): day = dt.date.fromisoformat(day)
    with TAROT_LOCK:
        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("Place the complete API key in API.txt beside personal_agent.py, then restart the server.")
        existing = get_daily_tarot(day)
        choices = [card for card in TAROT_CARDS if not existing or card[0] != existing["card"][0]]
        card = secrets.choice(choices)
        payload = {
            "model": os.environ.get("OPENAI_MODEL", "gpt-6.2-sol"),
            "instructions": ("You write a playful English daily tarot reading for entertainment and reflection. "
                             "Use only the supplied card symbolism and date. Never claim certainty or predict concrete events, "
                             "health outcomes, finances, or another person's actions. Never imply you know the user's calendar. "
                             "If the card is Death, explain transition rather than literal death. "
                             "Return only a JSON object with exactly four string fields: energy, study, connection, reflection. "
                             "Write every value in natural, warm English. "
                             "Energy is a short overall outlook; study and connection are gentle possibilities; reflection is one question. "
                             "Each field must be 10 to 180 characters, with no Markdown."),
            "input": json.dumps({"day": day.isoformat(), "card": card[1], "themes": card[3]}),
        }
        for attempt in range(3):
            try:
                answer = json.loads(openai_text(payload, timeout=40))
                fields = ("energy", "study", "connection", "reflection")
                if not isinstance(answer, dict) or set(answer) != set(fields):
                    raise ValueError("Invalid tarot response")
                if any(not isinstance(answer[field], str) for field in fields):
                    raise ValueError("Invalid tarot response")
                reading = {field: answer[field].strip() for field in fields}
                if any(not 10 <= len(reading[field]) <= 180 for field in fields):
                    raise ValueError("Invalid tarot response")
                break
            except urllib.error.HTTPError as exc:
                if exc.code not in (408, 409, 425, 429, 500, 502, 503, 504):
                    raise RuntimeError(tarot_openai_error_message(exc)) from exc
                last_error = exc
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                last_error = exc
            if attempt == 2:
                if isinstance(last_error, urllib.error.HTTPError):
                    raise RuntimeError(tarot_openai_error_message(last_error)) from last_error
                raise RuntimeError("AI interpretation is unavailable after automatic retries. Check your network and try again.") from last_error
            time.sleep(0.5 * (2 ** attempt))
        result = {"card": card, "reading": reading, "day": day.isoformat(),
                  "question": None, "answer": None}
        TAROT_SESSION[day.isoformat()] = result
        return result


def ask_current_card(question, day=None):
    """Answer one question about the current card without saving it to disk."""
    day = day or now().date()
    day = day.isoformat() if isinstance(day, dt.date) else day
    question = question.strip()
    if not 3 <= len(question) <= 220 or any(ord(char) < 32 and char not in "\n\t" for char in question):
        raise ValueError("Write a question of 3–220 characters.")
    with TAROT_LOCK:
        saved = TAROT_SESSION.get(day)
        if not saved:
            raise ValueError("Draw a tarot card first.")
        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("Add your OpenAI key to API.txt and restart the app.")
        card = saved["card"]
        payload = {
            "model": os.environ.get("OPENAI_MODEL", "gpt-6.2-sol"),
            "instructions": ("You are the voice of a tarot card in a thoughtful personal notebook. "
                             "Answer the user's question in warm, natural English using only the supplied card name "
                             "and symbolism as a metaphor. Write 2 or 3 concise sentences, no more than 80 words. "
                             "Offer one gentle, practical next step. Do not claim certainty, predict real events, "
                             "or imply you know the user's calendar, email, private life, or other people. "
                             "If the card is Death, discuss transition, never literal death. "
                             "Do not give medical, legal, or financial advice. Return only the answer text."),
            "input": json.dumps({"card": card[1], "themes": card[3], "question": question}, ensure_ascii=False),
        }
        try:
            answer = openai_text(payload).strip()
            if not 20 <= len(answer) <= 1200:
                raise ValueError("Invalid card answer")
        except urllib.error.HTTPError as exc:
            raise RuntimeError(tarot_openai_error_message(exc)) from exc
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise RuntimeError("The card could not answer right now. Check your connection and try again.") from exc
        saved["question"] = question
        saved["answer"] = answer
        return answer


def agent_recommendation(brief):
    """Choose a grounded priority from tool results; never allow the model to invent an item."""
    items = {}
    for event in brief["events"][:20]:
        key = "event:" + event["id"]
        items[key] = {"title": event["title"], "when": event["start"], "source": event["source"]}
    for due in brief["due"][:20]:
        key = "due:" + due["mail_id"] + ":" + due["date"]
        items[key] = {"title": due["title"], "when": due["date"], "source": due["source"]}
    if not items: return {"status": "no_data"}
    payload = {
        "model": os.environ.get("OPENAI_MODEL", "gpt-6.2-sol"),
        "instructions": ("You are a personal morning-brief agent. Choose exactly one priority_id from the supplied item IDs. "
                         "Use only the supplied facts. Do not invent dates, tasks, commitments, or events. "
                         "Return only a JSON object with priority_id, reason, and next_step. "
                         "Keep reason and next_step under 120 characters each. The next_step must be a suggestion, not an action."),
        "input": json.dumps({"day": brief["day"], "items": items}, ensure_ascii=False),
    }
    answer = json.loads(openai_text(payload))
    choice = answer["priority_id"]
    if choice not in items: raise ValueError("Model chose an unknown item")
    reason, next_step = answer["reason"], answer["next_step"]
    if not isinstance(reason, str) or not isinstance(next_step, str) or len(reason) > 120 or len(next_step) > 120:
        raise ValueError("Model returned an invalid recommendation")
    return {"status": "ready", "priority_title": items[choice]["title"], "source": items[choice]["source"],
            "reason": reason, "next_step": next_step}


def suggest_reply(subject, body):
    key = os.environ.get("OPENAI_API_KEY")
    if not key: return "Add an API.txt file beside personal_agent.py to enable a draft reply."
    payload = {"model":os.environ.get("OPENAI_MODEL","gpt-6.2-sol"),"instructions":f"Draft an email reply in this voice: {config().get('reply_voice','concise and polite')}. Do not invent facts, dates or commitments. Return only the draft. This is a proposal; the app never sends mail.","input":f"Subject: {subject}\nMessage: {body[:4000]}"}
    return openai_text(payload)


STYLE = """
:root{color-scheme:light;--ink:#14243b;--muted:#68778b;--line:#e4eaf2;--paper:#fff;--canvas:#f5f7fb;--blue:#4258e8;--blue-dark:#3548ca;--mint:#bcf1dc;--shadow:0 12px 40px rgba(25,45,80,.055)}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--canvas);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}button,a{font:inherit}a{color:inherit;text-decoration:none}a:hover{text-decoration:underline}button{cursor:pointer}button:focus-visible,a:focus-visible,summary:focus-visible{outline:3px solid #91a6ff;outline-offset:3px}.app{min-height:100vh;display:grid;grid-template-columns:244px minmax(0,1fr)}.sidebar{position:sticky;top:0;height:100vh;background:#111c31;color:#c4ccda;padding:28px 18px;display:flex;flex-direction:column;gap:32px}.brand{display:flex;align-items:center;gap:12px;padding:0 12px;color:white;font-weight:750;font-size:17px;letter-spacing:-.04em}.brand-mark{height:34px;width:34px;display:grid;place-items:center;border-radius:11px;background:linear-gradient(145deg,#91a4ff,#5368ed);box-shadow:0 8px 20px #5368ed55;color:white;font-size:19px}.nav-label,.eyebrow{font-size:10px;letter-spacing:.17em;text-transform:uppercase;font-weight:800}.nav-label{padding:0 12px;color:#7f8da5;margin:0 0 9px}.nav{display:grid;gap:3px}.nav a{display:flex;align-items:center;gap:12px;padding:11px 12px;border-radius:11px;color:#a9b5c7;font-size:13px;font-weight:600}.nav a:hover,.nav a.active{background:#263653;color:white;text-decoration:none}.nav-icon{width:18px;text-align:center;color:#8da5ff;font-size:16px}.sidebar-bottom{margin-top:auto;border-top:1px solid #2c3a50;padding:22px 12px 0}.privacy-dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:#a4e9c5;margin-right:8px;box-shadow:0 0 0 4px #a4e9c51c}.sidebar-bottom strong{display:block;color:white;font-size:12px;margin-bottom:4px}.sidebar-bottom small{color:#8e9aaf;font-size:11px}.main{min-width:0;padding:0 clamp(24px,4vw,64px) 44px;max-width:1580px;width:100%;margin:auto}.topbar{height:86px;display:flex;align-items:center;justify-content:space-between;gap:20px;border-bottom:1px solid var(--line)}.breadcrumb{display:flex;align-items:center;gap:10px;color:#8a97aa;font-size:12px;font-weight:600}.breadcrumb strong{color:#26354b}.top-actions{display:flex;align-items:center;gap:11px}.date-chip{border:1px solid var(--line);background:#fff;padding:8px 12px;border-radius:10px;color:#5d6a7e;font-size:12px;font-weight:650}.avatar{width:34px;height:34px;border-radius:11px;background:#dce4fb;display:grid;place-items:center;color:#4258b7;font-weight:800}.intro{padding:37px 0 24px;display:flex;justify-content:space-between;align-items:end;gap:20px}.intro h1{font-size:clamp(27px,3vw,38px);line-height:1.12;letter-spacing:-.05em;margin:8px 0 8px;font-weight:760}.intro p{color:var(--muted);margin:0;font-size:13px}.eyebrow{color:var(--blue)}.button-row{display:flex;gap:9px;align-items:center;flex-wrap:wrap}.button{border:1px solid var(--line);background:#fff;color:#33445d;border-radius:11px;padding:10px 14px;min-height:42px;font-size:12px;font-weight:750;display:inline-flex;align-items:center;justify-content:center;gap:8px;box-shadow:0 3px 8px #1a2c4a08;transition:transform .18s,box-shadow .18s,background .18s,border-color .18s}.button:hover{transform:translateY(-2px);box-shadow:0 8px 20px #1a2c4a12;text-decoration:none}.button:active{transform:scale(.98)}.button-primary{border-color:var(--blue);background:var(--blue);color:#fff;box-shadow:0 6px 15px #4258e82d}.button-primary:hover{background:var(--blue-dark)}.button:disabled{opacity:.7;cursor:wait;transform:none}.button .spinner{display:none;width:14px;height:14px;border:2px solid #ffffff75;border-top-color:#fff;border-radius:50%;animation:spin .65s linear infinite}.button.is-loading .spinner{display:inline-block}.button.is-loading .button-icon{display:none}@keyframes spin{to{transform:rotate(360deg)}}.notice{min-height:0;margin:0;color:#1b765b;font-size:12px;font-weight:650}.notice:not(:empty){margin:0 0 14px;padding:10px 13px;background:#e5f7ed;border:1px solid #c7ecd6;border-radius:10px}.hero{position:relative;overflow:hidden;background:radial-gradient(circle at 83% 9%,#5164a9 0,transparent 34%),linear-gradient(115deg,#1c2d50,#14233e 75%);border-radius:20px;padding:clamp(24px,3vw,38px);color:white;box-shadow:0 18px 42px #1b2e5822}.hero:after{content:"";position:absolute;right:-65px;bottom:-150px;width:350px;height:350px;border:1px solid #ffffff1d;border-radius:50%;box-shadow:0 0 0 48px #ffffff07,0 0 0 96px #ffffff05;pointer-events:none}.hero-content{position:relative;z-index:1;max-width:730px}.hero-head{display:flex;align-items:center;justify-content:space-between;gap:15px}.hero .eyebrow{color:#b7c8ff}.hero-date{font-size:11px;color:#c3cce1;background:#ffffff14;border:1px solid #ffffff21;border-radius:100px;padding:6px 11px}.hero h2{font-size:clamp(23px,2.4vw,31px);letter-spacing:-.04em;line-height:1.2;margin:20px 0 8px}.hero p{margin:0;color:#c4cee0;font-size:13px}.hero .priority-step{margin-top:16px;color:#fff;font-size:14px}.hero .priority-meta{margin-top:14px;font-size:11px;color:#aebbd4}.hero .priority-meta strong{color:#d7e5ff}.hero .hero-empty{margin:18px 0 4px;color:#d9e3f1}.hero-bottom{display:flex;gap:10px;flex-wrap:wrap;margin-top:28px}.hero-pill{background:#ffffff14;border:1px solid #ffffff20;border-radius:9px;padding:7px 10px;font-size:11px;color:#d7e3f8}.stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:18px 0 30px}.stat{background:var(--paper);border:1px solid var(--line);border-radius:15px;padding:19px 21px;box-shadow:var(--shadow);display:flex;align-items:center;gap:15px}.stat-icon{width:40px;height:40px;flex:none;display:grid;place-items:center;border-radius:12px;font-size:18px}.stat-icon.blue{background:#e8edff;color:#5368e8}.stat-icon.amber{background:#fff1d7;color:#b97922}.stat-icon.green{background:#e0f6eb;color:#158d66}.stat strong{display:block;font-size:22px;letter-spacing:-.04em;line-height:1.1}.stat span:last-child{display:block;color:var(--muted);font-size:11px;margin-top:3px;font-weight:600}.section-grid{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(290px,1fr);gap:17px;margin-bottom:17px;align-items:start}.card{background:var(--paper);border:1px solid var(--line);border-radius:16px;padding:22px 23px;box-shadow:var(--shadow);min-width:0;scroll-margin-top:20px}.card-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;margin-bottom:18px}.card-head h2{font-size:15px;letter-spacing:-.02em;margin:0;font-weight:750}.card-head p{font-size:11px;color:#8b98a9;margin:4px 0 0}.card-kicker{font-size:10px;color:#8a97aa;font-weight:750;background:#f4f6fa;border:1px solid #e9edf4;padding:5px 8px;border-radius:8px;white-space:nowrap}.list{list-style:none;margin:0;padding:0}.list li+li{border-top:1px solid #eef1f6}.event-row{display:grid;grid-template-columns:62px 10px minmax(0,1fr);align-items:center;gap:13px;min-height:62px}.event-time{font-size:12px;font-weight:750;color:#53627a;font-variant-numeric:tabular-nums}.timeline-dot{width:8px;height:8px;border-radius:50%;background:var(--blue);box-shadow:0 0 0 4px #e8edff}.row-title{font-size:12px;font-weight:690;overflow-wrap:anywhere}.row-meta{font-size:10px;color:#91a0b1;margin-top:3px}.simple-row{padding:12px 0;display:flex;align-items:flex-start;gap:11px}.simple-row:first-child{padding-top:0}.simple-row:last-child{padding-bottom:0}.row-badge{flex:none;min-width:36px;height:34px;display:grid;place-items:center;background:#f0f3ff;color:#5267d9;border-radius:9px;font-size:13px}.row-badge.amber{background:#fff5e4;color:#bc873c}.row-badge.green{background:#e7f8ef;color:#289268}.row-body{min-width:0;flex:1}.row-body a{font-weight:690;font-size:12px;color:#253958;line-height:1.45;display:block;overflow-wrap:anywhere}.row-body a:hover{color:var(--blue)}.row-body small{display:block;color:#93a0b1;font-size:10px;margin-top:4px}.empty{padding:16px 0;color:#8b98a9;font-size:12px}.tiny-actions{display:flex;gap:5px;margin-top:8px}.tiny-actions button{background:#f4f6fb;border:1px solid #e7ebf2;border-radius:7px;color:#637288;padding:4px 8px;font-size:10px;font-weight:650}.tiny-actions button:hover{background:#e8edff;color:#4258e8}details{margin-top:15px;border-top:1px solid var(--line);padding-top:14px}summary{cursor:pointer;color:#5367d8;font-size:11px;font-weight:700}details .list{margin-top:14px}.subtle{color:#8b98a9;font-size:11px;margin:-7px 0 16px}.footer{display:flex;justify-content:space-between;gap:18px;color:#9ba6b7;font-size:10px;padding:13px 2px}.footer a{color:#6979c6}@media(max-width:1050px){.app{grid-template-columns:74px minmax(0,1fr)}.sidebar{padding:24px 12px}.brand{padding:0 7px}.brand-name,.nav-label,.nav-text,.sidebar-bottom{display:none}.nav a{justify-content:center;padding:11px}.nav-icon{width:auto}.section-grid{grid-template-columns:1fr 1fr}}@media(max-width:760px){.app{display:block}.sidebar{position:static;height:auto;padding:11px 18px;display:flex;flex-direction:row;align-items:center;gap:10px}.brand{padding:0}.brand-name{display:inline;font-size:14px}.nav{display:flex;gap:2px;overflow-x:auto;margin-left:auto}.nav a{padding:7px 8px}.main{padding:0 17px 30px}.topbar{height:58px}.intro{padding:26px 0 20px;display:block}.intro h1{font-size:30px}.button-row{margin-top:18px}.hero{padding:24px}.stats{gap:8px}.stat{padding:13px;gap:9px}.stat-icon{display:none}.stat strong{font-size:19px}.section-grid{grid-template-columns:1fr;gap:12px}.card{padding:19px}.footer{display:block}.footer span{display:block;margin-top:5px}}@media(max-width:440px){.date-chip{display:none}.brand-name{display:none}.nav a{padding:6px}.intro h1{font-size:27px}.button-row{display:grid;grid-template-columns:1fr 1fr}.button-row form:first-child{grid-column:1/-1}.button-row .button{width:100%}.hero-bottom{gap:7px}.hero-pill{font-size:10px}.stats{grid-template-columns:repeat(3,minmax(0,1fr))}.stat{padding:11px}.stat span:last-child{font-size:10px}}
@media(prefers-reduced-motion:reduce){*,*:before,*:after{scroll-behavior:auto!important;animation-duration:.01ms!important;transition-duration:.01ms!important}}
.page-banner{display:flex;justify-content:space-between;gap:20px;align-items:center;padding:24px 27px;margin-bottom:18px;border:1px solid #dfe6f5;border-radius:17px;background:linear-gradient(115deg,#eef2ff,#f9fbff 68%)}.page-banner strong{display:block;font-size:24px;line-height:1.15;letter-spacing:-.04em}.page-banner p{margin:7px 0 0;color:#68778b;font-size:12px;max-width:540px}.page-banner .banner-mark{font-size:38px;line-height:1;color:#b6c3f7}.page-layout{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(280px,.85fr);gap:17px;align-items:start}.page-layout>.card{min-height:240px}.page-stack{display:grid;gap:17px}.overview-links{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.workspace-link{display:block;background:#fff;border:1px solid var(--line);border-radius:15px;padding:19px 20px;box-shadow:var(--shadow);transition:transform .18s,box-shadow .18s}.workspace-link:hover{text-decoration:none;transform:translateY(-2px);box-shadow:0 12px 26px #1a2c4a12}.workspace-link .link-icon{display:grid;place-items:center;width:34px;height:34px;background:#eef1ff;color:#5267d9;border-radius:10px;margin-bottom:17px;font-size:17px}.workspace-link strong{display:block;font-size:13px;color:#243854}.workspace-link small{display:block;color:#8d9aac;font-size:11px;margin-top:5px}.workspace-link .arrow{float:right;color:#8c9bd6}.page-note{padding:15px 17px;background:#f7f9fd;border:1px solid #e9eef6;border-radius:11px;font-size:11px;color:#67778d;line-height:1.65}.page-note strong{color:#354661}.section-label{font-size:11px;letter-spacing:.13em;text-transform:uppercase;color:#8592a6;font-weight:800;margin:29px 0 12px}.mini-stat{display:flex;justify-content:space-between;gap:15px;padding:11px 0;border-bottom:1px solid #eef1f6;font-size:12px}.mini-stat:last-child{border:0}.mini-stat span{color:#8794a5}.mini-stat strong{text-align:right;color:#263b5a;font-weight:700}.side-action{display:inline-flex;margin-top:14px;color:#4258e8;font-size:11px;font-weight:750}.side-action:hover{text-decoration:underline}.page-layout .simple-row{padding:15px 0}.page-layout .event-row{min-height:72px}@media(max-width:900px){.page-layout{grid-template-columns:1fr}.overview-links{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:600px){.overview-links{grid-template-columns:1fr 1fr;gap:9px}.workspace-link{padding:14px}.workspace-link .link-icon{margin-bottom:10px}.page-banner{padding:20px}.page-banner strong{font-size:21px}.page-banner .banner-mark{font-size:28px}}@media(max-width:440px){.overview-links{grid-template-columns:1fr}.page-banner .banner-mark{display:none}}
.tarot-section{margin-top:24px}.tarot-heading{display:flex;justify-content:space-between;align-items:end;gap:16px;margin:0 1px 13px}.tarot-heading h2{margin:4px 0 0;font-size:18px;letter-spacing:-.03em}.tarot-heading .eyebrow{color:#8c67ae}.tarot-heading small{font-size:11px;color:#8f95a6}.tarot-stage{position:relative;overflow:hidden;display:grid;grid-template-columns:minmax(0,1fr) 240px;align-items:center;gap:28px;min-height:315px;padding:32px 38px;background:radial-gradient(circle at 73% 45%,#765a9b55 0,transparent 28%),radial-gradient(circle at 8% 100%,#b186ba22 0,transparent 34%),linear-gradient(130deg,#201b38,#302442 66%,#1e1b33);border:1px solid #574b6b;border-radius:21px;box-shadow:0 18px 45px #231b3b22;color:#f6eddb}.tarot-stage:before{content:'✦  ·  ✧     ✦       ·    ✧';position:absolute;top:22px;right:32px;color:#d9bf8b66;letter-spacing:15px;font-size:13px;pointer-events:none}.tarot-copy,.tarot-form,.tarot-reading{position:relative;z-index:1}.tarot-kicker{display:block;color:#d3b889;font-size:10px;font-weight:800;letter-spacing:.22em;text-transform:uppercase}.tarot-copy h3{font:500 clamp(26px,3vw,38px)/1.15 Georgia,serif;letter-spacing:-.03em;margin:17px 0 13px;color:#fff8e9}.tarot-copy p{max-width:450px;font-size:13px;line-height:1.75;color:#d5c9dc;margin:0 0 20px}.tarot-meta{display:flex;align-items:center;gap:9px;color:#c5b2ce;font-size:11px}.tarot-meta:before{content:'✦';color:#d8bd80}.tarot-form{text-align:center;justify-self:center}.tarot-card{position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;width:178px;height:252px;padding:15px;border:1px solid #dbc594;border-radius:12px;background:linear-gradient(145deg,#28233d,#433453 60%,#252039);color:#edd8a3;box-shadow:0 15px 34px #0f102250,0 0 0 5px #d4b77d18;isolation:isolate}.tarot-card:before{content:'';position:absolute;inset:8px;border:1px solid #d6b8798a;border-radius:7px;pointer-events:none}.tarot-card:after{content:'✦';position:absolute;top:17px;left:19px;color:#e4ce9b;font-size:11px}.tarot-back{cursor:pointer;transform:rotate(-6deg);transition:transform .3s,box-shadow .3s}.tarot-back:hover{transform:rotate(0) translateY(-9px);box-shadow:0 23px 42px #0f102270,0 0 0 5px #d4b77d28}.tarot-back:focus-visible{outline:3px solid #f1d591;outline-offset:5px}.tarot-back .tarot-seal{width:95px;height:95px;display:grid;place-items:center;border:1px solid #cbb080;border-radius:50%;font-size:50px;box-shadow:0 0 0 8px #bca06d16,0 0 0 18px #bca06d0b}.tarot-back small{position:absolute;bottom:21px;color:#d6c096;font-size:10px;letter-spacing:.18em}.tarot-form-caption{display:block;margin-top:17px;color:#e5d4ba;font-size:12px;font-weight:700}.tarot-reading-card{grid-template-columns:205px minmax(0,1fr);gap:32px}.tarot-front{justify-self:center;animation:tarot-reveal .65s ease-out both}.tarot-front .tarot-number{position:absolute;top:23px;font:13px Georgia,serif;letter-spacing:.18em}.tarot-front .tarot-symbol{font-size:64px;line-height:1;text-shadow:0 0 30px #eacb8a88}.tarot-front .tarot-card-name{position:absolute;bottom:31px;font:16px Georgia,serif;text-align:center;color:#fff3dc}.tarot-front .tarot-card-zh{position:absolute;bottom:16px;font-size:10px;color:#d6bd91;letter-spacing:.1em}.tarot-reading{min-width:0}.tarot-reading h3{margin:9px 0 8px;color:#fff7e9;font:500 25px Georgia,serif}.tarot-reading .tarot-overview{font-size:13px;line-height:1.7;color:#eadfeb;margin:0 0 14px}.tarot-reading-grid{display:grid;grid-template-columns:1fr 1fr;gap:9px}.tarot-reading-grid div{padding:12px 13px;background:#ffffff0d;border:1px solid #ffffff16;border-radius:10px}.tarot-reading-grid strong{display:block;color:#e5c989;font-size:10px;letter-spacing:.09em;margin-bottom:5px}.tarot-reading-grid p{margin:0;color:#e0d5e5;font-size:11px;line-height:1.6}.tarot-disclaimer{margin:10px 2px 0;color:#8d879a;font-size:10px}.tarot-setup{color:#d7c4d9;font-size:11px;margin-top:11px}.tarot-form.is-loading .tarot-back{pointer-events:none;opacity:.65;animation:tarot-pulse 1s ease-in-out infinite alternate}@keyframes tarot-reveal{from{opacity:0;transform:rotateY(-82deg) translateY(10px)}to{opacity:1;transform:rotateY(0) translateY(0)}}@keyframes tarot-pulse{to{box-shadow:0 0 0 9px #d4b77d30,0 15px 34px #0f102250}}@media(max-width:900px){.tarot-stage{grid-template-columns:1fr 200px}.tarot-reading-card{grid-template-columns:185px 1fr}}@media(max-width:650px){.tarot-stage,.tarot-reading-card{grid-template-columns:1fr;padding:27px;gap:26px}.tarot-form,.tarot-front{justify-self:center}.tarot-copy{text-align:center}.tarot-copy p{margin-left:auto;margin-right:auto}.tarot-meta{justify-content:center}.tarot-reading-grid{grid-template-columns:1fr 1fr}}@media(max-width:420px){.tarot-reading-grid{grid-template-columns:1fr}.tarot-heading{align-items:start;flex-direction:column;gap:3px}}
.notice.error{color:#9b3d53;background:#fff0f2;border-color:#f5ced8}
.verification-tag{display:inline-block;margin-left:4px;padding:3px 7px;border:1px solid #d5dced;border-radius:20px;background:#f4f6fb;color:#45556e;font-size:9px;font-weight:750;letter-spacing:.01em;text-transform:none}.verification-reason{color:#8f5a2a}.ambiguous-warning{margin:0 0 12px;padding:11px 13px;border:1px solid #efc98f;border-radius:10px;background:#fff7e8;color:#82551d;font-size:11px}.ambiguous-warning strong{margin-right:4px}.recheck-actions{margin:0 0 12px}
.admin-form{display:grid;gap:10px}.admin-form label{font-size:11px;color:#596a81;font-weight:700}.admin-form input,.admin-form select{width:100%;min-height:38px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink)}.admin-form .field-row{display:grid;grid-template-columns:1fr 1fr;gap:9px}.admin-form .check-row{display:flex;align-items:center;gap:8px}.admin-form .check-row input{width:auto;min-height:auto}.admin-actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}.admin-actions button{background:#f4f6fb;border:1px solid #e7ebf2;border-radius:7px;color:#53627a;padding:5px 8px;font-size:10px;font-weight:700}.admin-actions button:hover{background:#e8edff;color:#4258e8}.admin-badge{display:inline-block;border-radius:20px;padding:3px 7px;background:#eef1ff;color:#5063ca;font-size:9px;font-weight:800;text-transform:uppercase;letter-spacing:.04em}.admin-badge.overdue,.admin-badge.due_soon{background:#fff0e8;color:#ad5630}.admin-badge.done{background:#e7f8ef;color:#27845e}.admin-badge.snoozed{background:#f2effa;color:#7157a3}.admin-details{margin-top:8px;border-top:1px solid #eef1f6;padding-top:7px}.admin-details summary,.task-edit summary{font-size:10px;color:#53627a;font-weight:750;cursor:pointer}.task-edit{margin-top:7px;padding-top:7px;border-top:1px solid #eef1f6}.task-edit summary{padding:3px 0}.planner-block{padding:12px 0;border-bottom:1px solid #eef1f6}.planner-block:last-child{border-bottom:0}.planner-block-head{display:flex;justify-content:space-between;gap:12px}.planner-block time{font-size:11px;font-weight:750;color:#51627a;white-space:nowrap}.planner-block small{display:block;color:#8794a5;font-size:10px;margin-top:4px}.planner-block .block-buffer{padding:5px 7px;border-radius:6px;background:#fff7e8;color:#82551d;font-weight:700}.health-list{margin:0;padding-left:17px;color:#8e5c27;font-size:11px}.admin-subheading{font-size:12px;font-weight:750;margin:18px 0 9px}.upload-hint{margin:0;color:#8b98a9;font-size:10px}
.reminder-filters{display:grid;grid-template-columns:repeat(3,minmax(0,1fr)) auto;gap:9px;align-items:end;margin-bottom:12px}.reminder-filters label{display:grid;gap:4px;color:#68778b;font-size:10px;font-weight:700}.reminder-filters select{width:100%;min-height:36px;padding:6px 8px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);font:inherit}.reminder-filters button{min-height:36px;padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:#f4f6fb;color:#53627a;font-size:10px;font-weight:700}.reminder-filters button:hover{background:#e8edff;color:#4258e8}.reminder-filter-count{grid-column:1/-1;color:#8794a5;font-size:10px}.reminder-scroll{max-height:560px;overflow-y:auto;overscroll-behavior:contain;scrollbar-gutter:stable}.reminder-scroll:focus-visible{outline:3px solid #91a6ff;outline-offset:3px;border-radius:6px}.reminder-no-match{margin:8px 0 0;color:#8b98a9;font-size:11px}@media(max-width:600px){.reminder-filters{grid-template-columns:1fr 1fr}.reminder-filters label:first-child{grid-column:1/-1}.reminder-filters button{grid-column:1/-1}.reminder-filter-count{grid-column:1/-1}}
.hero-clock-layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(280px,330px);align-items:center;gap:28px}.hero-clock-layout .hero-content{max-width:none}.hero-clock-layout .hero-head{justify-content:flex-start}.live-clock{--clock-progress:0%;position:relative;z-index:1;overflow:hidden;min-height:218px;padding:23px 25px;border:1px solid #c4d0ff42;border-radius:18px;background:linear-gradient(145deg,#ffffff1c,#ffffff08 58%),radial-gradient(circle at 90% 8%,#88a3ff33,transparent 45%);box-shadow:inset 0 1px #ffffff27,0 18px 36px #101b3540;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px)}.live-clock:before{content:'';position:absolute;inset:-80px auto auto -75px;width:185px;height:185px;border-radius:50%;background:#93b6ff19;filter:blur(22px);pointer-events:none}.clock-top{display:flex;align-items:center;justify-content:space-between;gap:12px;color:#c8d3ef;font-size:10px;font-weight:800;letter-spacing:.18em}.clock-live{display:inline-flex;align-items:center;gap:7px;color:#c8f6d9;letter-spacing:.12em}.clock-live:before{content:'';width:6px;height:6px;border-radius:50%;background:#8cf3bc;box-shadow:0 0 0 4px #8cf3bc1d,0 0 12px #8cf3bc99;animation:clock-glow 2s ease-in-out infinite}.clock-face{display:flex;align-items:center;justify-content:space-between;gap:9px;margin:19px 0 10px}.clock-digits{display:flex;align-items:baseline;white-space:nowrap;color:#fff;font-size:clamp(47px,5vw,66px);font-weight:670;line-height:1;letter-spacing:-.075em;font-variant-numeric:tabular-nums}.clock-digits span[data-hour],.clock-digits span[data-minute]{display:inline-block;min-width:1.35em}.clock-colon{display:inline-block;color:#bdc9fa;animation:clock-colon 1s ease-in-out infinite}.clock-seconds{align-self:flex-end;margin:0 0 5px 9px;color:#c6d5ff;font-size:23px;font-weight:550;letter-spacing:-.04em}.clock-orbit{position:relative;flex:none;width:57px;height:57px;border-radius:50%;background:conic-gradient(#b9f6d6 var(--clock-progress),#ffffff26 0);display:grid;place-items:center;box-shadow:0 0 20px #91eabc20}.clock-orbit:before{content:'';position:absolute;inset:4px;border-radius:50%;background:#26375c}.clock-orbit:after{content:'✦';position:relative;color:#d4e5ff;font-size:19px;text-shadow:0 0 16px #c4d5ff}.clock-date{color:#d7e0f3;font-size:13px;font-weight:650;letter-spacing:.01em}.clock-zone{display:flex;align-items:center;gap:7px;margin-top:7px;color:#91a8d2;font-size:10px;letter-spacing:.07em}.clock-zone:before{content:'◷';font-size:13px}.clock-bump{animation:clock-bump .34s ease-out}.clock-script-off{display:none}@keyframes clock-bump{from{opacity:.35;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}@keyframes clock-glow{50%{opacity:.45;box-shadow:0 0 0 5px #8cf3bc12,0 0 5px #8cf3bc55}}@keyframes clock-colon{50%{opacity:.4}}@media(max-width:1100px){.hero-clock-layout{grid-template-columns:minmax(0,1fr) 285px;gap:17px}.live-clock{padding:21px}.clock-digits{font-size:49px}.clock-orbit{width:48px;height:48px}}@media(max-width:900px){.hero-clock-layout{grid-template-columns:1fr}.live-clock{order:-1;min-height:auto}.clock-face{margin:15px 0 8px}.clock-digits{font-size:clamp(51px,7vw,64px)}}@media(max-width:440px){.live-clock{padding:19px}.clock-digits{font-size:clamp(42px,12vw,52px)}.clock-seconds{font-size:18px;margin-left:6px}.clock-orbit{width:43px;height:43px}.clock-date{font-size:12px}}@media(prefers-reduced-motion:reduce){.clock-live:before,.clock-colon,.clock-bump{animation:none!important}}
/* Tarot draw transition */
.tarot-form{position:relative;perspective:900px}
.tarot-ghost{position:absolute;top:0;left:0;z-index:0;width:178px;height:252px;border:1px solid #d6bc89;border-radius:12px;background:linear-gradient(145deg,#302843,#51405d 60%,#29233f);box-shadow:0 13px 30px #0d0b2655;opacity:0;pointer-events:none;transform:rotate(-6deg)}
.tarot-ghost:before{content:'✦';position:absolute;inset:8px;display:grid;place-items:center;border:1px solid #d6b8798a;border-radius:7px;color:#e4ce9b;font-size:38px}
.tarot-form .tarot-back{z-index:1;transform-style:preserve-3d;backface-visibility:hidden}
.tarot-loading-label{display:block;min-height:18px;margin-top:6px;color:#dfc998;font-size:11px;letter-spacing:.04em;opacity:0;transition:opacity .25s}
.tarot-shuffling .tarot-loading-label,.tarot-revealing .tarot-loading-label{opacity:1}
.tarot-shuffling .tarot-back{pointer-events:none;animation:tarot-center-shuffle 1.5s ease-in-out infinite}
.tarot-shuffling .tarot-ghost-one{animation:tarot-shuffle-left 1.5s ease-in-out infinite}
.tarot-shuffling .tarot-ghost-two{animation:tarot-shuffle-right 1.5s ease-in-out infinite}
.tarot-revealing .tarot-back{pointer-events:none;animation:tarot-turn-away .42s cubic-bezier(.65,.05,.35,1) both}
.tarot-revealing .tarot-ghost{opacity:0;transition:opacity .18s}
.tarot-redraw-form{width:178px}
.tarot-redraw-form .tarot-front{cursor:pointer;transition:box-shadow .3s,transform .3s}
.tarot-redraw-form .tarot-front:hover{transform:translateY(-7px);box-shadow:0 22px 42px #0f102275,0 0 0 5px #d4b77d28}
.tarot-redraw-form .tarot-front:focus-visible{outline:3px solid #f1d591;outline-offset:5px}
.tarot-redraw-form .tarot-redraw-back{position:absolute;top:0;left:0;opacity:0;pointer-events:none;transition:opacity .25s .18s}
.tarot-shuffling .tarot-redraw-form .tarot-front{pointer-events:none;animation:tarot-turn-away .35s ease-in both}
.tarot-shuffling .tarot-redraw-form .tarot-redraw-back{opacity:1}
.tarot-revealing .tarot-redraw-form .tarot-front{opacity:0;pointer-events:none}
.tarot-revealing .tarot-redraw-form .tarot-redraw-back{opacity:1;animation:tarot-turn-away .42s cubic-bezier(.65,.05,.35,1) both}
@keyframes tarot-center-shuffle{0%,100%{transform:rotate(-6deg) translateY(0)}50%{transform:rotate(0) translateY(-13px);box-shadow:0 24px 44px #0b092477,0 0 0 7px #d4b77d24}}
@keyframes tarot-shuffle-left{0%,100%{opacity:0;transform:translate(0,0) rotate(-6deg)}18%,74%{opacity:.75}48%{opacity:.95;transform:translate(-38px,8px) rotate(-17deg)}}
@keyframes tarot-shuffle-right{0%,100%{opacity:0;transform:translate(0,0) rotate(-6deg)}18%,74%{opacity:.75}48%{opacity:.95;transform:translate(39px,7px) rotate(12deg)}}
@keyframes tarot-turn-away{from{opacity:1;transform:rotate(0) rotateY(0) translateY(-8px)}to{opacity:0;transform:rotateY(88deg) translateY(-8px) scale(.94)}}
@media(prefers-reduced-motion:reduce){.tarot-shuffling .tarot-back,.tarot-shuffling .tarot-ghost,.tarot-revealing .tarot-back,.tarot-shuffling .tarot-redraw-form .tarot-front{animation:none!important}.tarot-shuffling .tarot-ghost{opacity:0}.tarot-shuffling .tarot-redraw-form .tarot-front{opacity:0}}

/* Notebook shell and page bookmarks */
:root{--ink:#263b37;--muted:#766f61;--line:#e6dccb;--paper:#fffdf7;--canvas:#e7ddca;--blue:#315d57;--blue-dark:#244944;--shadow:0 10px 28px rgba(66,54,36,.07)}
body{background:radial-gradient(circle at 50% -12%,#f7f0e2 0,#e7dac3 52%,#d8c8ad 100%);color:var(--ink)}
.app{display:grid;grid-template-columns:minmax(0,1fr) 146px;align-items:start;max-width:1530px;min-height:100vh;margin:0 auto;padding:25px 33px 32px 40px}
.main{grid-column:1;grid-row:1;position:relative;z-index:1;isolation:isolate;overflow:hidden;max-width:none;min-height:calc(100vh - 57px);width:100%;margin:0;padding:0 clamp(34px,4vw,64px) 26px clamp(49px,5vw,80px);border:1px solid #d9cdb7;border-radius:18px 4px 4px 18px;background:#fffdf7;box-shadow:0 27px 60px #594a3650,10px 7px 0 -4px #f5eddf,15px 11px 0 -6px #d4c6ae}
.main:before{content:'';position:absolute;z-index:0;inset:0;pointer-events:none;opacity:.38;background:repeating-linear-gradient(to bottom,transparent 0,transparent 35px,#e9e3d8 36px,transparent 37px)}
.main:after{content:'';position:absolute;z-index:0;inset:0 auto 0 0;width:30px;pointer-events:none;border-right:1px solid #e7d7c2;background:linear-gradient(90deg,#e5d9c5,#f6eddf 62%,#fffaf0);box-shadow:inset -4px 0 8px #cbbda333}
.main>*{position:relative;z-index:1}
.sidebar{grid-column:2;grid-row:1;position:sticky;top:25px;z-index:2;display:block;width:146px;height:auto;min-height:0;margin:0;padding:110px 0 0;background:transparent;color:var(--ink)}
.bookmark-nav{position:relative}
.nav-label{display:block!important;margin:0 0 14px 17px;color:#766c5c;font-size:10px;font-weight:800;letter-spacing:.22em}
.nav{display:grid;gap:8px;overflow:visible;margin:0}
.nav a{display:flex;align-items:center;gap:8px;min-height:49px;width:146px;padding:8px 10px 8px 15px;border:1px solid #d5c7ae;border-left:0;border-radius:0 11px 11px 0;background:#e4e6d7;color:#354b42;box-shadow:3px 4px 8px #65574128;font-size:11px;font-weight:760;line-height:1.15;transition:transform .2s,box-shadow .2s,background .2s}
.nav a:nth-child(2),.nav a:nth-child(6){background:#f4e3c5}
.nav a:nth-child(3),.nav a:nth-child(7){background:#eadbd6}
.nav a:nth-child(4){background:#e1e5ed}
.nav a:nth-child(5){background:#e9e2eb}
.nav a:hover{transform:translateX(5px);background:#f8e9d0;color:#263b37;text-decoration:none;box-shadow:5px 6px 12px #65574135}
.nav a.active,.nav a.active:hover{transform:translateX(8px);background:#315d57;color:#fff;border-color:#315d57;box-shadow:5px 8px 14px #34534d40}
.nav a:focus-visible{outline:3px solid #bc8f4c;outline-offset:3px}
.bookmark-no{flex:none;color:#8f8c79;font:700 10px Georgia,serif}
.nav a.active .bookmark-no{color:#c5d8cf}
.nav-icon{flex:none;width:17px;color:#547268;font-size:17px;text-align:center}
.nav a.active .nav-icon{color:#d4eee2}
.nav-text{display:inline!important;min-width:0;overflow-wrap:anywhere}
.topbar{height:83px;gap:16px;border-bottom:1px solid #e6d9c6}
.topbar .brand{flex:none;display:flex;align-items:center;gap:11px;padding:0;color:#28433d;font-size:17px}
.brand-mark{width:34px;height:34px;border-radius:10px;background:#315d57;box-shadow:0 5px 12px #315d5733;color:#f9e8ba}
.brand-name{display:inline!important;color:#28433d}
.brand-accent{color:#a97c49}
.breadcrumb{margin-left:auto;color:#8e8577;font-size:11px;white-space:nowrap}
.breadcrumb strong{color:#3d5750}
.folio{font-family:Georgia,serif;letter-spacing:.12em;color:#a0784d}
.date-chip{background:#faf4e8;border-color:#e9ddc9;color:#6e6658}
.avatar{border:1px solid #d8d4b9;border-radius:50%;background:#e5eadc;color:#3d6255}
.intro{padding:31px 0 25px}
.intro h1{font-family:Georgia,Times,serif;font-size:clamp(31px,3.3vw,45px);font-weight:500;letter-spacing:-.045em;color:#233d37}
.intro .eyebrow,.section-label{color:#a1774b;letter-spacing:.18em}
.intro p{color:#766f63}
.button{border-color:#dbcfba;background:#fffaf0;color:#38554b;box-shadow:0 3px 8px #62513612}
.button-primary{border-color:#315d57;background:#315d57;color:#fff;box-shadow:0 5px 15px #315d572b}
.button-primary:hover{background:#244944}
.hero{background:radial-gradient(circle at 86% 5%,#55786a 0,transparent 38%),linear-gradient(120deg,#2b4a44,#193730 78%);border:1px solid #315149;box-shadow:0 20px 36px #263f3530}
.card,.stat{background:#fffefa;border-color:#e8dfd0;box-shadow:0 8px 22px #6a5c4511}
.card-head h2{font-family:Georgia,serif;font-size:18px;font-weight:600}
.page-banner{background:linear-gradient(118deg,#f2e5cb,#fbf4e7 68%);border-color:#e4d3b4;box-shadow:0 9px 22px #6a54331a}
.page-banner strong{font-family:Georgia,serif;font-weight:600;color:#3e5143}
.page-note{background:#f8efd6;border-color:#e8d7a7;color:#776846;box-shadow:0 6px 14px #6a543311}
.page-note strong{color:#70583a}
.section-label{margin-top:30px;font-size:11px}
.overview-links{grid-template-columns:repeat(2,minmax(0,1fr));gap:0 22px;margin-bottom:18px}
.workspace-link{position:relative;display:grid;grid-template-columns:42px 1fr 18px;align-items:center;column-gap:11px;min-height:74px;padding:12px 3px;border:0;border-bottom:1px solid #dfd5c4;border-radius:0;background:transparent;box-shadow:none;color:#354f46}
.workspace-link:hover{transform:translateX(3px);box-shadow:none;background:#faf3e6}
.workspace-link .link-icon{grid-row:1/3;grid-column:1;box-shadow:none;border-radius:50%;background:#e8eddf;color:#496b5c}
.workspace-link strong{grid-column:2;grid-row:1;align-self:end;font-family:Georgia,serif;font-size:16px;font-weight:600}
.workspace-link small{grid-column:2;grid-row:2;align-self:start;color:#8b8272}
.workspace-link .arrow{grid-column:3;grid-row:1/3;color:#a88658}
.footer{border-top:1px solid #e8dece;margin-top:18px;color:#9b8e79}
@media(max-width:1100px){.app{grid-template-columns:minmax(0,1fr) 112px;padding:18px 16px 24px}.sidebar{width:112px;top:18px}.nav a{width:112px;padding:8px 7px 8px 9px}.bookmark-no{display:none}.main{padding-left:46px;padding-right:30px}.breadcrumb{display:none}}
@media(max-width:850px){.app{display:flex;flex-direction:column;padding:12px 14px 20px}.sidebar{order:0;position:sticky;top:0;z-index:20;width:100%;padding:0 0 9px;background:#e7ddca;height:auto}.bookmark-nav{width:100%}.nav-label{margin:0 0 4px 4px;font-size:9px}.nav{display:flex;gap:5px;overflow-x:auto;padding:3px 2px 7px;scrollbar-width:thin}.nav a{flex:0 0 auto;width:auto;min-height:40px;padding:7px 12px;border:1px solid #d5c7ae;border-radius:9px;font-size:11px;white-space:nowrap}.nav a:hover,.nav a.active,.nav a.active:hover{transform:translateY(-2px)}.nav-icon{font-size:14px}.main{order:1;min-height:calc(100vh - 90px);padding:0 29px 25px 47px;border-radius:13px}.topbar{height:71px}.intro{padding:26px 0 22px}}
@media(max-width:600px){.app{padding:0}.sidebar{padding:8px 10px 6px}.nav-label{display:none!important}.main{min-height:calc(100vh - 64px);padding:0 18px 22px 30px;border-radius:0;border-left:0;border-right:0}.main:after{width:15px}.topbar{height:67px}.topbar .brand{font-size:15px}.brand-mark{width:30px;height:30px}.top-actions{gap:5px}.date-chip{display:none}.intro{padding:24px 0 19px;align-items:start}.intro h1{font-size:clamp(29px,8vw,39px)}.overview-links{grid-template-columns:1fr}.workspace-link{min-height:65px}.footer{display:block}}

.mail-dialog{width:min(440px,calc(100vw - 32px));border:1px solid #d9cbb3;border-radius:18px;padding:0;background:#fffaf0;color:#31483e;box-shadow:0 25px 80px #172d2670}.mail-dialog::backdrop{background:#14251dcc;backdrop-filter:blur(4px)}.mail-dialog-inner{padding:27px 28px 25px}.mail-dialog-head{display:flex;justify-content:space-between;align-items:start;gap:14px}.mail-dialog h2{font:normal 29px Georgia,serif;letter-spacing:-.035em;margin:5px 0 8px}.mail-dialog p{font-size:13px;color:#766d5c;line-height:1.6;margin:0 0 20px}.mail-dialog label{display:block;font-size:11px;font-weight:750;letter-spacing:.04em;margin:14px 0 6px}.mail-dialog input{display:block;width:100%;height:44px;padding:0 12px;border:1px solid #cdbf9f;border-radius:9px;background:#fff;color:#233d32;font:14px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}.mail-dialog input:focus-visible{outline:3px solid #a8c5aa;outline-offset:2px}.mail-dialog .dialog-actions{display:flex;justify-content:flex-end;gap:9px;margin-top:22px}.mail-dialog .dialog-hint{font-size:11px;color:#887d69;margin:9px 0 0}.mail-dialog .dialog-hint a{text-decoration:underline}.dialog-close{background:none;border:0;color:#7f7565;font-size:25px;line-height:1;padding:0 2px}.mail-account{display:block;font-size:11px;color:#607465;margin-top:7px}
.month-card{margin-bottom:18px;padding:25px 27px 18px;border:1px solid #e1d5c1;border-radius:17px;background:#fffdf8;box-shadow:0 9px 25px #6a5c4510}.month-toolbar{display:flex;align-items:center;justify-content:space-between;gap:18px;margin-bottom:22px}.month-toolbar h2{margin:5px 0 2px;font:normal clamp(28px,3vw,38px) Georgia,serif;letter-spacing:-.04em;color:#2f4f43}.month-toolbar p{margin:0;color:#887e6d;font-size:11px}.month-controls{display:flex;align-items:center;gap:6px}.month-controls a{display:grid;place-items:center;min-width:34px;height:34px;padding:0 9px;border:1px solid #dfd3bd;border-radius:9px;background:#faf4e8;color:#456557;font-size:15px;font-weight:700}.month-controls a:hover{background:#e7eadf;text-decoration:none}.month-controls .month-today-link{font-size:11px}.calendar-weekdays,.calendar-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr))}.calendar-weekdays{margin-bottom:7px;color:#9a8e79;text-align:center;font-size:10px;font-weight:800;letter-spacing:.13em}.calendar-grid{border-top:1px solid #e7dfd0;border-left:1px solid #e7dfd0;border-radius:10px;overflow:hidden}.calendar-day{display:flex;flex-direction:column;align-items:flex-start;gap:5px;min-width:0;min-height:91px;padding:10px;border-right:1px solid #e7dfd0;border-bottom:1px solid #e7dfd0;background:#fffdf8;transition:background .18s,box-shadow .18s}.calendar-day:hover{background:#f5f2e8;text-decoration:none}.calendar-day.is-outside{background:#f9f6ef;color:#b3a995}.calendar-day.is-selected{background:#edf3e9;box-shadow:inset 0 0 0 2px #7c9d86}.calendar-day.is-today{background:#faf1da}.calendar-day.is-today.is-selected{background:#f2edcf}.calendar-day-number{display:grid;place-items:center;width:27px;height:27px;border-radius:50%;font-size:12px;font-weight:750;color:#526359}.is-today .calendar-day-number{background:#b9894b;color:#fff;box-shadow:0 2px 8px #a4743b50}.calendar-event{display:block;width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;border-left:3px solid #5c8b76;background:#eef3e9;padding:4px 6px;color:#36584b;font-size:10px;font-weight:700}.calendar-more{font-size:10px;color:#7c7568}.calendar-day-quiet{color:#c5bba8;font-size:15px;line-height:1}.calendar-legend{display:flex;justify-content:flex-end;gap:18px;margin-top:12px;color:#918773;font-size:10px}.calendar-legend span{display:inline-flex;align-items:center;gap:6px}.calendar-legend i{width:9px;height:9px;border-radius:50%;display:inline-block}.today-swatch{background:#b9894b}.event-swatch{background:#5c8b76}.selected-day-list .event-row{min-height:66px}
@media(max-width:700px){.month-card{padding:18px 12px 14px}.month-toolbar{margin:0 5px 17px}.month-toolbar h2{font-size:29px}.calendar-day{min-height:65px;padding:5px 4px;gap:2px}.calendar-day-number{width:25px;height:25px}.calendar-event{font-size:0;width:7px;height:7px;border:0;border-radius:50%;padding:0;margin-left:9px;background:#5c8b76}.calendar-more{display:none}.calendar-day-quiet{display:none}.calendar-weekdays{font-size:9px;letter-spacing:0}}
@media(max-width:420px){.month-toolbar{align-items:flex-start}.month-toolbar h2{font-size:25px}.month-controls a{min-width:28px;height:30px;padding:0 6px}.calendar-day{min-height:55px}.calendar-day-number{width:22px;height:22px;font-size:11px}.calendar-event{margin-left:8px}}
.pet-section{margin:32px 0 12px}.pet-heading{display:flex;align-items:end;justify-content:space-between;gap:14px;margin-bottom:14px}.pet-heading h2{margin:6px 0 0;font:normal 25px Georgia,serif;color:#315047}.pet-heading small{color:#908373;font-size:11px}.pet-card{display:grid;grid-template-columns:minmax(245px,.8fr) minmax(0,1.2fr);overflow:hidden;border:1px solid #dcd0b8;border-radius:19px;background:#fffdf7;box-shadow:0 13px 32px #594b321b}.pet-scene{position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;overflow:hidden;border-right:1px solid #d6dccb}.pet-illustration{position:relative}.pet-ear{position:absolute;border:7px solid #a97954;border-radius:50% 50% 14% 14%;background:#dfb087;transform:rotate(-20deg)}.pet-ear.right{transform:rotate(20deg)}.pet-face{position:absolute;border:6px solid #a97954;border-radius:46% 46% 44% 44%;background:#e9be94}.pet-eye{position:absolute;top:52px;width:10px;height:13px;border-radius:50%;background:#425347}.pet-eye.left{left:42px}.pet-eye.right{right:42px}.pet-nose{position:absolute;top:76px;left:50%;width:13px;height:10px;border-radius:50%;background:#916457;transform:translateX(-50%)}.pet-cheek{position:absolute;top:76px;width:23px;height:12px;border-radius:50%;background:#d98f84a0}.pet-cheek.left{left:20px}.pet-cheek.right{right:20px}.pet-mouth{position:absolute;top:88px;left:50%;color:#815b50;font-size:21px;line-height:1;transform:translateX(-50%)}.pet-illustration.fox .pet-ear{border-radius:8% 85% 12% 10%;background:#cf8056;border-color:#9c6044}.pet-illustration.fox .pet-ear.left{transform:rotate(-27deg)}.pet-illustration.fox .pet-ear.right{transform:scaleX(-1) rotate(-27deg)}.pet-illustration.fox .pet-face{background:#df9b6b;border-color:#9c6044}.pet-illustration.fox .pet-nose{background:#514941}.pet-illustration.bunny .pet-ear{border-color:#ad9588;background:#f5d9d2;border-radius:60%}.pet-illustration.bunny .pet-ear.left{transform:rotate(-10deg)}.pet-illustration.bunny .pet-ear.right{transform:rotate(10deg)}.pet-illustration.bunny .pet-face{background:#f1e4d8;border-color:#ad9588}.pet-illustration.bunny .pet-nose{background:#c98f91}
.pet-scene-label{z-index:1;margin-top:12px;padding:7px 13px;border:1px solid #7b927750;border-radius:99px;background:#fff9e4b8;color:#53715c;font-size:10px;font-weight:800;letter-spacing:.1em}.pet-content{display:flex;flex-direction:column;min-width:0;padding:28px 30px 25px}.pet-kicker{color:#a77c48;font-size:10px;font-weight:800;letter-spacing:.18em}.pet-content h3{margin:8px 0 5px;font:normal 29px Georgia,serif;color:#2f4d42}.pet-content p{margin:0;color:#7c776b;font-size:12px;line-height:1.6}.pet-adopt-form{margin-top:19px}.pet-adopt-form label,.pet-message-form label{display:block;margin-bottom:7px;color:#526b5b;font-size:11px;font-weight:750}.pet-choices{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}.pet-choice{position:relative;cursor:pointer}.pet-choice input{position:absolute;opacity:0}.pet-choice span{display:block;padding:9px 13px;border:1px solid #d9cdb9;border-radius:10px;background:#faf5ea;color:#5d6355;font-size:12px;font-weight:700;transition:background .2s,transform .2s}.pet-choice input:checked+span{border-color:#628775;background:#e7efe3;color:#315a49;box-shadow:inset 0 0 0 1px #628775}.pet-choice input:focus-visible+span{outline:3px solid #b89057;outline-offset:2px}.pet-choice:hover span{transform:translateY(-2px)}.pet-input-row{display:flex;gap:9px}.pet-input-row input{flex:1;min-width:0;height:42px;border:1px solid #d5c9b4;border-radius:9px;background:#fff;padding:0 12px;color:#27443c;font:13px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}.pet-input-row input:focus{outline:3px solid #bdd8c5}.pet-submit{flex:none;border:0;border-radius:9px;padding:0 16px;background:#315d57;color:#fff;font-size:12px;font-weight:750;cursor:pointer}.pet-submit:hover{background:#244a45}.pet-submit:disabled{opacity:.55;cursor:wait}.pet-privacy{margin-top:auto!important;padding-top:15px;color:#968a79!important;font-size:10px!important}.pet-history{display:flex;flex-direction:column;gap:9px;max-height:170px;overflow:auto;margin:15px 0;padding-right:3px}.pet-bubble{max-width:87%;padding:9px 12px;border-radius:13px;background:#eff2e7;color:#3b594b;font-size:12px;line-height:1.5;overflow-wrap:anywhere}.pet-bubble.user{align-self:flex-end;background:#f4ead8;color:#655541}.pet-bubble.pet{align-self:flex-start}.pet-message-form{margin-top:auto}.pet-message-form .pet-input-row{height:42px}.pet-quick{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}.pet-quick button{border:1px solid #dcd1bd;border-radius:99px;padding:6px 10px;background:#fcf8ee;color:#6a725e;font-size:10px;cursor:pointer}.pet-quick button:hover{background:#edf2e8}.pet-local-notice{margin:10px 0 0!important;color:#4e765b!important;font-size:11px!important}.pet-local-notice.error{color:#a45148!important}
@media(max-width:760px){.pet-card{grid-template-columns:1fr}.pet-scene{border-right:0;border-bottom:1px solid #d6dccb}.pet-content{padding:23px}}@media(max-width:440px){.pet-heading{align-items:start;flex-direction:column;gap:3px}.pet-choices{gap:5px}.pet-choice span{padding:8px 10px}.pet-input-row{flex-wrap:wrap}.pet-input-row input{flex-basis:100%}.pet-submit{height:39px}.pet-message-form .pet-input-row{height:auto}}
.pet-card.is-thinking .pet-illustration{animation:pet-thinking .8s ease-in-out infinite alternate}.pet-card.is-thinking .pet-scene:before,.pet-card.is-thinking .pet-scene:after{animation:pet-sparkle .8s ease-in-out infinite alternate}@keyframes pet-thinking{to{transform:translateY(-11px) rotate(-4deg)}}@keyframes pet-sparkle{to{opacity:.2;transform:scale(1.5)}}@media(prefers-reduced-motion:reduce){.pet-card.is-thinking .pet-illustration,.pet-card.is-thinking .pet-scene:before,.pet-card.is-thinking .pet-scene:after{animation:none}}
.pet-scene{min-height:360px;background:radial-gradient(circle at 50% 44%,#fff8d9 0 12%,transparent 55%),linear-gradient(155deg,#d8e8df,#edf1dd 70%,#e2e8d6)}.pet-scene:before,.pet-scene:after{display:none}.pet-play-button{position:relative;z-index:2;display:flex;flex-direction:column;align-items:center;border:0;background:transparent;padding:0;cursor:pointer;-webkit-tap-highlight-color:transparent}.pet-play-button:focus-visible{outline:3px solid #b58b53;outline-offset:4px;border-radius:20px}.pet-illustration{width:190px;height:237px;transform-origin:50% 88%;animation:pet-idle 3.2s ease-in-out infinite;filter:drop-shadow(0 15px 9px #4b6c5532)}.pet-ear{top:12px;width:62px;height:86px;left:auto}.pet-ear.left{left:16px}.pet-ear.right{right:16px}.pet-face{inset:45px 13px 57px;border-width:7px;z-index:3}.pet-body{position:absolute;z-index:1;left:43px;top:139px;width:104px;height:94px;border:6px solid #a97954;border-radius:48% 48% 38% 38%;background:#dfb087;animation:pet-body-bob 3.2s ease-in-out infinite}.pet-belly{position:absolute;left:26px;top:26px;width:43px;height:50px;border-radius:50%;background:#f6debf99}.pet-paw{position:absolute;z-index:4;top:183px;width:37px;height:44px;border:5px solid #a97954;border-radius:48%;background:#e9be94;transform-origin:50% 90%}.pet-paw.left{left:38px;transform:rotate(16deg)}.pet-paw.right{right:38px;transform:rotate(-16deg)}.pet-tail{position:absolute;z-index:0;top:148px;right:1px;width:64px;height:65px;border:12px solid #a97954;border-left:0;border-bottom:0;border-radius:0 80% 0 0;transform-origin:10% 80%;animation:pet-tail-wag 2.1s ease-in-out infinite alternate}.pet-shadow{width:160px;height:19px;margin:0;border-radius:50%;background:#506f5b38;filter:blur(6px);animation:pet-shadow-pulse 3.2s ease-in-out infinite}.pet-eye{animation:pet-blink 5.4s infinite;transform-origin:center}.pet-cheek{animation:pet-cheek-glow 3.2s ease-in-out infinite}.pet-illustration.fox .pet-body{border-color:#9c6044;background:#cf8056}.pet-illustration.fox .pet-paw{border-color:#9c6044;background:#df9b6b}.pet-illustration.fox .pet-tail{width:80px;height:78px;right:-10px;top:150px;border:18px solid #c87c50;border-left:0;border-bottom:0}.pet-illustration.bunny .pet-body{border-color:#ad9588;background:#eee2d8}.pet-illustration.bunny .pet-paw{border-color:#ad9588;background:#f1e4d8}.pet-illustration.bunny .pet-tail{width:33px;height:33px;top:172px;right:14px;border:5px solid #ad9588;border-radius:50%;background:#f5e5da}.pet-illustration.bunny .pet-ear{top:-31px;height:126px;width:47px}.pet-illustration.bunny .pet-ear.left{left:32px}.pet-illustration.bunny .pet-ear.right{right:32px}.pet-sparkle{position:absolute;color:#b99862;pointer-events:none;animation:pet-float 3.6s ease-in-out infinite}.pet-sparkle.one{left:18%;top:17%;font-size:20px}.pet-sparkle.two{right:16%;top:27%;font-size:28px;animation-delay:-1.4s}.pet-sparkle.three{right:22%;bottom:22%;font-size:13px;animation-delay:-2.3s}.pet-scene-label{margin-top:9px}.pet-tap-hint{z-index:1;margin-top:8px;color:#64806e;font-size:10px}.pet-thought{display:none;position:absolute;z-index:5;top:17px;left:53%;padding:8px 13px;border:1px solid #d4c8ae;border-radius:16px 16px 16px 3px;background:#fffdf2;color:#657560;font:italic 13px Georgia,serif;box-shadow:0 7px 16px #465b3b20}.pet-thought span{font-size:22px;line-height:0;animation:pet-dots .8s ease-in-out infinite alternate}.pet-thought span:nth-child(2){animation-delay:.2s}.pet-thought span:nth-child(3){animation-delay:.4s}.pet-card.is-thinking .pet-thought{display:block}.pet-card.is-petted .pet-illustration,.pet-card.is-waving .pet-illustration{animation:pet-happy .48s ease-in-out 3}.pet-card.is-petted .pet-paw.left,.pet-card.is-waving .pet-paw.left{animation:pet-wave .28s ease-in-out 5 alternate}.pet-card.is-petted .pet-sparkle,.pet-card.is-waving .pet-sparkle{color:#d1848d;animation:pet-heart-burst .8s ease-out 2}.pet-card.is-thinking .pet-illustration{animation:pet-think-rock 1.1s ease-in-out infinite alternate}.pet-card.is-thinking .pet-paw.right{animation:pet-wave .7s ease-in-out infinite alternate}.pet-card.is-thinking .pet-scene-label{color:#846b55}.pet-bubble.pet:last-child{animation:pet-reply-pop .48s ease-out both}@keyframes pet-idle{50%{transform:translateY(-9px) rotate(1.5deg)}}@keyframes pet-body-bob{50%{transform:scaleY(.95)}}@keyframes pet-tail-wag{to{transform:rotate(22deg)}}@keyframes pet-shadow-pulse{50%{transform:scale(.84);opacity:.55}}@keyframes pet-blink{0%,43%,46%,75%,78%,100%{transform:scaleY(1)}44%,76%{transform:scaleY(.12)}}@keyframes pet-cheek-glow{50%{opacity:.55}}@keyframes pet-float{50%{transform:translateY(-13px) rotate(12deg);opacity:.35}}@keyframes pet-dots{to{opacity:.2;transform:translateY(-3px)}}@keyframes pet-happy{50%{transform:translateY(-20px) rotate(-5deg)}}@keyframes pet-wave{to{transform:rotate(-40deg) translateY(-17px)}}@keyframes pet-heart-burst{50%{transform:translateY(-19px) scale(1.6)}}@keyframes pet-think-rock{to{transform:rotate(6deg) translateY(-4px)}}@keyframes pet-reply-pop{from{opacity:0;transform:translateY(12px) scale(.95)}to{opacity:1;transform:translateY(0) scale(1)}}@media(max-width:760px){.pet-scene{min-height:300px}.pet-illustration{margin:0;transform:scale(.9)}.pet-shadow{margin:0}}@media(prefers-reduced-motion:reduce){.pet-illustration,.pet-body,.pet-tail,.pet-shadow,.pet-eye,.pet-cheek,.pet-sparkle,.pet-thought span,.pet-card.is-thinking .pet-illustration,.pet-card.is-thinking .pet-paw.right,.pet-card.is-petted .pet-illustration,.pet-card.is-petted .pet-paw.left,.pet-card.is-petted .pet-sparkle,.pet-card.is-waving .pet-illustration,.pet-card.is-waving .pet-paw.left,.pet-card.is-waving .pet-sparkle,.pet-bubble.pet:last-child{animation:none!important}}

/* Tarot typography uses local display faces, so the reading works offline. */
.tarot-section{--tarot-display:"Didot","Bodoni MT","Baskerville","Palatino Linotype",Georgia,serif}
.tarot-heading h2{font-family:var(--tarot-display);font-size:30px;font-weight:500;letter-spacing:-.025em}
.tarot-copy h3{font-family:var(--tarot-display);font-size:clamp(30px,3.2vw,42px);font-weight:500;letter-spacing:-.02em}
.tarot-reading h3{font-family:var(--tarot-display);font-size:31px;font-weight:500;letter-spacing:-.02em}
.tarot-front .tarot-card-name{font-family:var(--tarot-display);font-size:18px;line-height:1.1;letter-spacing:.015em;max-width:132px}
.tarot-front .tarot-card-subtitle{position:absolute;bottom:16px;font:700 8px/1 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;letter-spacing:.2em;color:#d6bd91}
.tarot-form-caption{font-family:"Baskerville","Palatino Linotype",Georgia,serif;font-size:16px;font-weight:500}
.tarot-reading .tarot-overview{font-size:14px;line-height:1.65}

"""

STYLE += """
.reminder-filters label{position:relative}
.reminder-filters select{appearance:none;min-height:40px;padding:8px 34px 8px 11px;border-color:#d8dfeb;border-radius:10px;background:linear-gradient(180deg,#fff,#f8faff);box-shadow:0 2px 5px #1a2c4a0a;color:#33445d;font-size:11px;font-weight:650;cursor:pointer;transition:border-color .18s,box-shadow .18s,background .18s}
.reminder-filters label:after{content:"⌄";position:absolute;right:12px;bottom:8px;color:#6678c7;font-size:14px;line-height:1;pointer-events:none}
.reminder-filters select:hover{border-color:#aebbf1;background:#f8f9ff}
.reminder-filters select:focus-visible{outline:3px solid #c3ccff;outline-offset:2px;border-color:#6578e8;box-shadow:0 0 0 3px #4258e815}
.reminder-filters button{border-radius:10px;background:#eef1fb;color:#5062a3;transition:background .18s,transform .18s}
.reminder-filters button:hover{transform:translateY(-1px)}
.admin-badge.time-tag.today{background:#ffdf72;color:#704300;box-shadow:0 0 0 2px #ffdf7250;font-size:10px}
.admin-badge.time-tag.overdue{background:#ffe5df;color:#a23f31}
.admin-badge.time-tag.due_soon{background:#fff0d6;color:#805215}
.admin-badge.time-tag.prepare{background:#eaf0e8;color:#496b53}
.verification-tag.human-edited-tag{border-color:#b9d8c6;background:#e6f4eb;color:#286b48;font-weight:850}
.admin-edit{margin-top:9px;padding:0;border:0}
.admin-edit-toggle{display:inline-flex;align-items:center;gap:6px;padding:6px 9px;border:1px solid #dfe5ef;border-radius:8px;background:#fff;color:#5266bd;font-size:10px;font-weight:750;transition:background .16s,border-color .16s,transform .16s}
.admin-edit-toggle:hover{border-color:#b9c5f1;background:#f3f5ff;transform:translateY(-1px)}
.admin-edit-toggle span:first-child{font-size:14px;line-height:1}
.admin-reminder-form{display:grid;gap:9px;margin-top:8px;padding:13px;border:1px solid #e1e7f1;border-radius:11px;background:#f8faff}
.admin-reminder-form label{display:grid;gap:4px;color:#596a81;font-size:10px;font-weight:750}
.admin-reminder-form input,.admin-reminder-form select,.admin-reminder-form textarea{width:100%;min-height:36px;padding:7px 9px;border:1px solid #dce3ee;border-radius:8px;background:#fff;color:#26354b;font:inherit}
.admin-reminder-form textarea{resize:vertical;min-height:62px}
.admin-reminder-form .field-row{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.admin-edit-hint{color:#8794a5;font-size:9px;line-height:1.5}
.admin-reminder-form .button{justify-self:start;min-height:36px;padding:7px 11px;font-size:10px}
.reminder-card-header{display:flex;align-items:flex-start;gap:12px;min-width:0}
.reminder-card-content{flex:1 1 auto;min-width:0}
.reminder-card-content .row-title{padding-right:4px}
.reminder-card-tags{display:flex;align-items:center;flex-wrap:wrap;gap:4px;min-width:0;margin-top:3px}
.reminder-card-tags .verification-tag,.reminder-card-tags .admin-badge{margin-left:0}
.reminder-card-header>.admin-edit{flex:0 0 42px;flex-shrink:0;margin:0}
.reminder-card-header>.admin-edit .admin-edit-toggle{width:42px;height:36px;justify-content:center;padding:0}
.reminder-card-header>.admin-edit .admin-edit-label{display:none}
.reminder-card-header>.admin-edit[open]{flex-basis:min(390px,52%)}
.reminder-card-header>.admin-edit[open] .admin-edit-toggle{margin-left:auto}
.reminder-card-header>.admin-edit[open] .admin-reminder-form{width:100%}
@media(max-width:900px){.reminder-card-header>.admin-edit[open]{flex-basis:min(360px,58%)}}
@media(max-width:600px){.reminder-card-header{flex-wrap:wrap}.reminder-card-content{flex-basis:calc(100% - 54px)}.reminder-card-header>.admin-edit[open]{flex-basis:100%;order:2}.reminder-card-header>.admin-edit[open] .admin-edit-toggle{margin-left:0}.admin-reminder-form .field-row{grid-template-columns:1fr}}
.health-warning{position:relative;cursor:help;text-decoration:underline dotted #9b7651;text-underline-offset:3px}
.health-warning:focus-visible{outline:2px solid #b89057;outline-offset:2px;border-radius:4px}
.health-tooltip{position:absolute;z-index:40;left:0;bottom:calc(100% + 10px);width:max-content;max-width:min(360px,calc(100vw - 48px));padding:11px 13px;border:1px solid #d5c7ae;border-radius:10px;background:#1f2c42;color:#f8f6ef;box-shadow:0 10px 24px #17233c35;font-size:11px;font-weight:500;line-height:1.55;text-decoration:none;white-space:normal;pointer-events:none;opacity:0;visibility:hidden;transform:translateY(4px);transition:opacity .16s ease,transform .16s ease,visibility 0s linear .16s}
.health-tooltip:after{content:'';position:absolute;left:14px;top:100%;border:6px solid transparent;border-top-color:#1f2c42}
.health-warning:hover .health-tooltip,.health-warning:focus .health-tooltip{opacity:1;visibility:visible;transform:none;transition-delay:1s,1s,1s}
.quick-add-form{min-width:0;max-width:100%}.quick-add-form label{min-width:0;overflow-wrap:anywhere}.quick-add-form input,.quick-add-form select{min-width:0;max-width:100%}.quick-add-form .field-row{grid-template-columns:repeat(2,minmax(0,1fr));min-width:0}.quick-add-advanced{min-width:0;margin-top:3px;padding:10px 0 0;border-top:1px solid #eef1f6}.quick-add-advanced>summary{list-style:none;display:flex;align-items:center;gap:7px;padding:3px 0;color:#53627a}.quick-add-advanced>summary::-webkit-details-marker{display:none}.quick-add-advanced>summary:before{content:'▸';font-size:13px;color:#5367d8}.quick-add-advanced[open]>summary:before{content:'▾'}
@media(max-width:600px){.quick-add-form .field-row{grid-template-columns:minmax(0,1fr)}}
.button-compact{min-height:34px;padding:6px 10px;font-size:10px}.planner-generate-actions{display:flex;align-items:center;gap:7px;flex-wrap:wrap}.planner-generate-actions .button{min-height:42px;padding:10px 14px;font-size:12px}.planner-generate-actions .button-compact{min-height:34px;padding:6px 10px;font-size:10px}.planner-generate-actions .button-primary{background:var(--blue);border-color:var(--blue);color:#fff}.planner-generate-actions .button-primary:hover{background:var(--blue-dark)}.planner-run-summary{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:12px 0 8px;padding:9px 11px;border:1px solid #e6ebf4;border-radius:9px;background:#f8faff;color:#40516c;font-size:11px}.planner-run-summary small{color:#8a97aa;font-size:9px}.planner-warning{margin:8px 0;padding:10px 12px;border:1px solid #efc98f;border-radius:9px;background:#fff7e8;color:#82551d;font-size:11px}.planner-unscheduled{margin-top:14px;padding-top:10px;border-top:1px solid #eef1f6}.planner-unscheduled h3{margin:0 0 4px;font-size:12px;color:#53627a}.planner-mode{background:#e8f4f2;color:#27766c}
"""
STYLE += """
.stat-preview{display:inline-block;margin-top:4px;padding:2px 6px;border-radius:5px;background:#edf0ff;color:#5968b8;font-size:9px;font-weight:800;letter-spacing:.08em}
"""
STYLE += """
/* Ask the Card: an editorial paper panel beside a small celestial observatory. */
.ask-card-section{margin:31px 0 14px;--ask-ink:#28372d;--ask-gold:#a47d45;--ask-display:"Didot","Bodoni MT","Baskerville","Palatino Linotype",Georgia,serif}
.ask-card-rule{display:flex;align-items:center;gap:11px;margin:0 2px 13px;color:#8c7392;font-size:9px;font-weight:800;letter-spacing:.2em;white-space:nowrap}
.ask-card-rule>span:first-child{font-size:18px;color:#b79461;line-height:1}
.ask-card-rule-line{height:1px;flex:1;background:linear-gradient(90deg,#ceb993,#e6dfd3)}
.ask-card-rule>span:last-child{color:#a898a7;font-size:9px;letter-spacing:.14em}
.ask-card-shell{position:relative;display:grid;grid-template-columns:minmax(0,1.12fr) minmax(300px,.88fr);min-height:410px;overflow:hidden;border:1px solid #d9c7a9;border-radius:24px;background:radial-gradient(circle at 7% 0,#fffaf0 0,transparent 42%),linear-gradient(140deg,#f6efe3,#eee3d1);box-shadow:0 18px 48px #38263b19,0 2px 8px #63443d0d}
.ask-card-shell:before{content:'';position:absolute;inset:10px;border:1px solid #c9b18a70;border-radius:17px;pointer-events:none;z-index:3}
.ask-card-content{position:relative;z-index:4;min-width:0;padding:35px clamp(25px,3.5vw,48px) 36px;color:var(--ask-ink)}
.ask-card-eyebrow{display:block;color:#927454;font-size:10px;font-weight:800;letter-spacing:.23em}
.ask-card-content h2{max-width:600px;margin:10px 0 8px;color:#2d3b32;font:500 clamp(31px,3.5vw,46px)/1.04 var(--ask-display);letter-spacing:-.025em}
.ask-card-intro{max-width:510px;margin:0 0 20px;color:#68736b;font-size:12px;line-height:1.65}
.ask-card-current{display:inline-flex;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:15px;padding:7px 11px;border:1px solid #d9c7a8;border-radius:100px;background:#fff9edb8;color:#886e4e;font-size:9px;font-weight:800;letter-spacing:.1em}
.ask-card-current span{color:#aa8656;font-size:15px;line-height:.6}.ask-card-current strong{color:#57463e;font-size:10px;letter-spacing:.02em}
.ask-card-chips{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:12px}
.ask-card-chip{padding:7px 11px;border:1px solid #d4c5aa;border-radius:100px;background:#f8f2e8;color:#68594e;font-size:10px;font-weight:650;line-height:1.25;transition:background .2s,border-color .2s,transform .2s,box-shadow .2s}
.ask-card-chip:hover{transform:translateY(-2px);border-color:#b38c5a;background:#fffaf0;box-shadow:0 5px 12px #7c644019}.ask-card-chip:focus-visible,.ask-card-submit:focus-visible,.ask-card-unlock:focus-visible,.ask-card-form textarea:focus-visible{outline:3px solid #b99d6d;outline-offset:3px}
.ask-card-form{display:grid;gap:7px;max-width:590px}.ask-card-form label{color:#786c5c;font-size:9px;font-weight:800;letter-spacing:.17em}
.ask-card-form textarea{display:block;width:100%;min-height:83px;max-height:170px;resize:vertical;padding:13px 15px;border:1px solid #cdbd9e;border-radius:12px;background:#fffcf6;color:#2d3b32;font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;box-shadow:inset 0 1px 3px #6a53300a;transition:border-color .2s,box-shadow .2s}
.ask-card-form textarea::placeholder{color:#a69b8d}.ask-card-form textarea:focus{outline:none;border-color:#9d784a;box-shadow:0 0 0 3px #b79b6b2a}
.ask-card-form-bottom{display:flex;align-items:center;justify-content:space-between;gap:12px}.ask-card-count{color:#948b80;font-size:10px;font-variant-numeric:tabular-nums}
.ask-card-submit,.ask-card-unlock{display:inline-flex;align-items:center;justify-content:center;gap:10px;min-height:42px;padding:9px 17px;border:1px solid #263f35;border-radius:100px;background:#263f35;color:#f8efd7;font-size:11px;font-weight:750;letter-spacing:.01em;text-decoration:none;box-shadow:0 8px 18px #172f2740;transition:transform .2s,background .2s,box-shadow .2s}
.ask-card-submit:hover,.ask-card-unlock:hover{transform:translateY(-2px);background:#345347;box-shadow:0 12px 22px #172f2742;text-decoration:none}.ask-card-submit:disabled{cursor:wait;opacity:.8;transform:none}.ask-card-submit-star{color:#d9bc80;font-size:17px;line-height:.7}
.ask-card-status{min-height:16px;margin:0;color:#786a72;font-size:10px;font-style:italic}.ask-card-status.is-error{color:#9a4e51;font-style:normal}
.ask-card-locked{display:flex;align-items:center;gap:11px;max-width:420px;margin:24px 0 17px;padding:13px 15px;border:1px solid #dccba9;border-radius:12px;background:#fff9edd9;color:#74685a;font-size:11px;line-height:1.5}.ask-card-lock-icon{display:grid;place-items:center;flex:none;width:29px;height:29px;border-radius:50%;background:#eee0c4;color:#99784f;font-size:17px}
.ask-card-visual{position:relative;isolation:isolate;display:grid;place-items:center;min-width:0;overflow:hidden;background:radial-gradient(circle at 50% 45%,#594967 0,#342a45 47%,#221d34 90%);color:#f9edd5}
.ask-card-visual:before{content:'';position:absolute;inset:0;background:radial-gradient(circle at 88% 17%,#fff8cf82 0 1px,transparent 2px),radial-gradient(circle at 16% 33%,#fff8cf80 0 1px,transparent 2px),radial-gradient(circle at 78% 79%,#fff8cf83 0 1px,transparent 2px),radial-gradient(circle at 26% 81%,#fff8cf80 0 1px,transparent 2px);opacity:.8;pointer-events:none}
.ask-card-visual:after{content:'';position:absolute;inset:22px;border:1px solid #d5bb8c45;border-radius:11px;pointer-events:none}
.ask-card-awaiting{position:relative;display:grid;place-items:center;width:min(90%,350px);height:310px}.ask-card-orbit{position:absolute;border:1px solid #c5ac8080;border-radius:50%}.ask-card-orbit.orbit-one{width:238px;height:238px;box-shadow:0 0 0 28px #d5bd8a0a,0 0 0 56px #d5bd8a08}.ask-card-orbit.orbit-two{width:178px;height:178px;border-style:dashed;border-color:#d8c29b76;transform:rotate(24deg)}
.ask-card-constellation{position:relative;z-index:1;color:#f6dba4;font-size:88px;line-height:1;text-shadow:0 0 24px #dfc1838c;animation:ask-star-breathe 4s ease-in-out infinite}.ask-card-spark{position:absolute;color:#ead6ab;font-size:19px;animation:ask-spark-drift 5s ease-in-out infinite alternate}.ask-card-spark.spark-one{top:18px;right:49px}.ask-card-spark.spark-two{left:42px;bottom:82px;animation-delay:-2s}.ask-card-spark.spark-three{right:37px;bottom:68px;animation-delay:-3s}
.ask-card-awaiting-label{position:absolute;bottom:10px;color:#d8c5a5;font-size:9px;font-weight:750;letter-spacing:.24em;white-space:nowrap}
.ask-card-reply{position:relative;z-index:1;width:min(100% - 68px,440px);margin:36px 0;animation:ask-answer-arrive .5s ease-out both}.ask-card-reply-top{display:flex;align-items:center;gap:10px;color:#d9bf8e;font-size:10px;font-weight:800;letter-spacing:.18em}.ask-card-reply-mark{display:grid;place-items:center;width:30px;height:30px;border:1px solid #d7bd8b70;border-radius:50%;font-size:18px;letter-spacing:0}
.ask-card-asked{margin:23px 0 14px;color:#d8c6d8;font:italic 17px/1.35 "Baskerville","Palatino Linotype",Georgia,serif;white-space:pre-wrap}.ask-card-reply blockquote{margin:0;color:#fff6e8;font:400 clamp(20px,2vw,27px)/1.36 var(--ask-display);letter-spacing:.005em;overflow-wrap:anywhere}.ask-card-reply-footer{display:flex;align-items:center;gap:10px;margin-top:23px;padding-top:14px;border-top:1px solid #d6c09b4d;color:#cfb98e;font-size:9px;font-weight:750;letter-spacing:.17em}.ask-card-reply-footer span{font-size:16px;line-height:.5}
.ask-card-privacy{margin:10px 4px 0;color:#8b8890;font-size:10px;line-height:1.5}
.ask-card-section.is-listening .ask-card-submit-star{animation:ask-star-breathe 1.1s ease-in-out infinite}.ask-card-section.is-listening .ask-card-visual{background:radial-gradient(circle at 50% 45%,#6a526e 0,#382b48 48%,#221d34 90%)}.ask-card-section.is-listening .ask-card-constellation{animation-duration:1.6s}
@keyframes ask-star-breathe{50%{transform:scale(1.14) rotate(12deg);opacity:.72;text-shadow:0 0 35px #f0d399}}@keyframes ask-spark-drift{to{transform:translateY(-12px) rotate(20deg);opacity:.45}}@keyframes ask-answer-arrive{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:translateY(0)}}
@media(max-width:800px){.ask-card-shell{grid-template-columns:minmax(0,1fr) minmax(250px,.85fr)}.ask-card-content{padding:31px 27px}.ask-card-reply{width:min(100% - 46px,440px)}}
@media(max-width:650px){.ask-card-shell{grid-template-columns:1fr}.ask-card-content{padding:28px 25px 29px}.ask-card-content h2{font-size:clamp(31px,8vw,39px)}.ask-card-visual{min-height:255px}.ask-card-awaiting{height:220px}.ask-card-orbit.orbit-one{width:174px;height:174px}.ask-card-orbit.orbit-two{width:130px;height:130px}.ask-card-constellation{font-size:65px}.ask-card-awaiting-label{bottom:18px}.ask-card-reply{margin:31px 0}.ask-card-privacy{font-size:9px}}
@media(max-width:390px){.ask-card-rule{font-size:8px;letter-spacing:.13em}.ask-card-rule>span:last-child{display:none}.ask-card-content{padding:25px 22px}.ask-card-chip{font-size:9px}.ask-card-reply blockquote{font-size:21px}}
@media(prefers-reduced-motion:reduce){.ask-card-constellation,.ask-card-spark,.ask-card-reply,.ask-card-section.is-listening .ask-card-submit-star{animation:none!important}.ask-card-chip,.ask-card-submit,.ask-card-unlock{transition:none}}
"""

PAGES = {"/": ("Overview", "▦"), "/calendar": ("Calendar", "◫"), "/inbox": ("Inbox & deadlines", "✉"),
         "/discover": ("Discover", "◇"), "/learning": ("Learning radar", "✦"),
         "/life-admin": ("Life admin", "☼")}


def tarot_panel(day):
    esc = html.escape
    saved = get_daily_tarot(day)
    heading = "<div class='tarot-heading'><div><span class='eyebrow'>A MOMENT OF WONDER</span><h2>Daily Tarot</h2></div><small>Draw again whenever you like</small></div>"
    if saved:
        number, english, _, _, symbol = saved["card"]
        reading = saved["reading"]
        body = ("<div class='tarot-stage tarot-reading-card'><form class='tarot-form tarot-redraw-form' method='post' action='/draw-tarot'>"
                f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='/calendar'>"
                "<span class='tarot-ghost tarot-ghost-one' aria-hidden='true'></span><span class='tarot-ghost tarot-ghost-two' aria-hidden='true'></span>"
                f"<button class='tarot-card tarot-front' type='submit' aria-label='Draw another tarot card; current card: {esc(english, quote=True)}'>"
                f"<span class='tarot-number'>{number}</span><span class='tarot-symbol' aria-hidden='true'>{esc(symbol)}</span>"
                f"<span class='tarot-card-name'>{esc(english)}</span><span class='tarot-card-subtitle'>MAJOR ARCANA</span></button>"
                "<span class='tarot-card tarot-back tarot-redraw-back' aria-hidden='true'><span class='tarot-seal'>✦</span>"
                "<small>DAYBOOK</small></span><span class='tarot-form-caption'>✧ &nbsp; Tap the card to draw again</span>"
                "<span class='tarot-loading-label' role='status' aria-live='polite'></span></form>"
                f"<div class='tarot-reading'><span class='tarot-kicker'>TODAY'S CARD · {esc(day.isoformat())}</span>"
                f"<h3>{esc(english)}</h3><p class='tarot-overview'>{esc(reading['energy'])}</p>"
                f"<div class='tarot-reading-grid'><div><strong>STUDY &amp; WORK</strong><p>{esc(reading['study'])}</p></div>"
                f"<div><strong>CONNECTIONS</strong><p>{esc(reading['connection'])}</p></div>"
                f"<div><strong>A QUESTION FOR TODAY</strong><p>{esc(reading['reflection'])}</p></div>"
                f"<div><strong>CARD THEMES</strong><p>{esc(saved['card'][3])}</p></div></div></div></div>")
    else:
        setup = "<div class='tarot-setup'>Add your complete key to API.txt beside personal_agent.py, then restart the app.</div>" if not os.environ.get("OPENAI_API_KEY") else ""
        body = ("<div class='tarot-stage'><div class='tarot-copy'><span class='tarot-kicker'>THE CARD AWAITS</span>"
                "<h3>Draw a card for today.</h3><p>Tap the card to reveal a short AI reading inspired by its symbolism.</p>"
                "<span class='tarot-meta'>Redraw anytime · Each draw asks the AI · Latest reading only</span>" + setup + "</div>"
                "<form class='tarot-form' method='post' action='/draw-tarot'>"
                f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='/calendar'>"
                "<span class='tarot-ghost tarot-ghost-one' aria-hidden='true'></span><span class='tarot-ghost tarot-ghost-two' aria-hidden='true'></span>"
                "<button class='tarot-card tarot-back' type='submit' aria-label='Draw a tarot card for today'><span class='tarot-seal' aria-hidden='true'>✦</span>"
                "<small>DAYBOOK</small></button><span class='tarot-form-caption'>✧ &nbsp; Tap to draw</span>"
                "<span class='tarot-loading-label' role='status' aria-live='polite'></span></form></div>")
    return f"<section class='tarot-section' id='daily-tarot' aria-label='Daily Tarot'>{heading}{body}<p class='tarot-disclaimer'>For entertainment and reflection only. This reading does not predict real events or replace professional advice. Only the date and card themes are sent to the AI.</p></section>"


def ask_card_panel(day):
    """A companion panel for one private, in-memory follow-up to the drawn card."""
    esc = html.escape
    saved = get_daily_tarot(day)
    examples = ("What should I focus on?", "What can I let go of?", "What small step comes next?")
    if saved:
        card_name = esc(saved["card"][1])
        chips = "".join(
            f"<button class='ask-card-chip' type='button' data-card-question='{esc(item, quote=True)}'>{esc(item)}</button>"
            for item in examples)
        controls = (
            f"<div class='ask-card-current'><span aria-hidden='true'>✧</span> IN CONVERSATION WITH <strong>{card_name}</strong></div>"
            f"<div class='ask-card-chips' aria-label='Suggested questions'>{chips}</div>"
            "<form class='ask-card-form' method='post' action='/ask-card'>"
            f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='/calendar'>"
            "<label for='card-question'>YOUR QUESTION</label>"
            "<textarea id='card-question' name='question' rows='3' minlength='3' maxlength='220' required "
            "placeholder='What is on your mind?'></textarea>"
            "<div class='ask-card-form-bottom'><span class='ask-card-count'><span data-card-count>0</span> / 220</span>"
            "<button class='ask-card-submit' type='submit'><span class='ask-card-submit-star' aria-hidden='true'>✦</span>"
            "<span>Ask the card</span><span aria-hidden='true'>↗</span></button></div>"
            "<p class='ask-card-status' role='status' aria-live='polite'></p></form>")
        title = "A question for your card."
        description = "Follow the thread that caught your attention. Your card offers a fresh way to see it."
    else:
        controls = ("<div class='ask-card-locked'><span class='ask-card-lock-icon' aria-hidden='true'>✦</span>"
                    "<span>Draw today's card above to begin the conversation.</span></div>"
                    "<a class='ask-card-unlock' href='#daily-tarot'>Draw a card <span aria-hidden='true'>↗</span></a>")
        title = "Every card has another story."
        description = "Draw a card, then bring it the question that is on your mind."
    if saved and saved.get("answer"):
        reply = ("<div class='ask-card-reply' aria-live='polite'>"
                 "<div class='ask-card-reply-top'><span class='ask-card-reply-mark' aria-hidden='true'>✦</span>"
                 "<span>A NOTE FROM YOUR CARD</span></div>"
                 f"<p class='ask-card-asked'>“{esc(saved['question'])}”</p>"
                 f"<blockquote>{esc(saved['answer'])}</blockquote>"
                 f"<div class='ask-card-reply-footer'><span>✧</span> {card_name.upper()} <span>✧</span></div></div>")
    else:
        reply = ("<div class='ask-card-awaiting' aria-hidden='true'>"
                 "<span class='ask-card-orbit orbit-one'></span><span class='ask-card-orbit orbit-two'></span>"
                 "<span class='ask-card-constellation'>✦</span><span class='ask-card-spark spark-one'>✧</span>"
                 "<span class='ask-card-spark spark-two'>✦</span><span class='ask-card-spark spark-three'>✧</span>"
                 "<span class='ask-card-awaiting-label'>A SPACE FOR POSSIBILITY</span></div>")
    return ("<section class='ask-card-section' id='ask-card' aria-labelledby='ask-card-heading'>"
            "<div class='ask-card-rule'><span aria-hidden='true'>✧</span><span>BEYOND THE FIRST READING</span>"
            "<span class='ask-card-rule-line'></span><span>02 / 02</span></div>"
            "<div class='ask-card-shell'><div class='ask-card-content'>"
            "<span class='ask-card-eyebrow'>THE CONVERSATION CONTINUES</span>"
            f"<h2 id='ask-card-heading'>{title}</h2><p class='ask-card-intro'>{description}</p>{controls}"
            "</div><div class='ask-card-visual'>" + reply + "</div></div>"
            "<p class='ask-card-privacy'>Only your question and this card's name and themes are sent to OpenAI. "
            "The latest answer lives in memory until you draw again or restart the app.</p></section>")


CLOCK_SCRIPT = """<script>
(() => {
  const clock = document.getElementById('overview-clock');
  if (!clock) return;
  const zone = clock.dataset.timezone;
  const timeFormat = new Intl.DateTimeFormat('en-GB', {
    timeZone: zone, hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'
  });
  const dateFormat = new Intl.DateTimeFormat('en-GB', {
    timeZone: zone, weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'
  });
  const dayFormat = new Intl.DateTimeFormat('en-GB', {
    timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit'
  });
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  function update() {
    const current = new Date();
    const time = Object.fromEntries(timeFormat.formatToParts(current).map(part => [part.type, part.value]));
    const day = Object.fromEntries(dayFormat.formatToParts(current).map(part => [part.type, part.value]));
    const dateKey = `${day.year}-${day.month}-${day.day}`;
    if (dateKey !== clock.dataset.day) { window.location.reload(); return; }
    for (const field of ['hour', 'minute', 'second']) {
      const el = clock.querySelector(`[data-${field}]`);
      if (el.textContent !== time[field]) {
        el.textContent = time[field];
        if (!reducedMotion.matches) {
          el.classList.remove('clock-bump');
          void el.offsetWidth;
          el.classList.add('clock-bump');
        }
      }
    }
    clock.querySelector('[data-date]').textContent = dateFormat.format(current);
    clock.querySelector('time').dateTime = `${dateKey}T${time.hour}:${time.minute}:${time.second}`;
    clock.style.setProperty('--clock-progress', `${((Number(time.second) + current.getMilliseconds() / 1000) / 60) * 100}%`);
  }
  update();
  window.setInterval(update, 250);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) update(); });
})();
</script>"""


TAROT_SCRIPT = """<script>
(() => {
  const pause = ms => new Promise(resolve => window.setTimeout(resolve, ms));
  document.addEventListener('submit', async event => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.matches('.tarot-form')) return;
    event.preventDefault();
    if (form.dataset.busy === 'true') return;
    const section = form.closest('.tarot-section');
    const button = form.querySelector('button');
    const status = form.querySelector('.tarot-loading-label');
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    form.dataset.busy = 'true';
    button.disabled = true;
    section.classList.add('tarot-shuffling');
    status.textContent = 'Shuffling the cards…';
    const progress = [
      window.setTimeout(() => { status.textContent = 'Reading the card’s story…'; }, 8000),
      window.setTimeout(() => { status.textContent = 'Still working with your card…'; }, 25000),
    ];
    const started = Date.now();
    try {
      const response = await fetch(form.action, {method: 'POST', body: new URLSearchParams(new FormData(form)), credentials: 'same-origin'});
      if (!response.ok) throw new Error('Request failed');
      const documentNext = new DOMParser().parseFromString(await response.text(), 'text/html');
      const next = documentNext.querySelector('.tarot-section');
      if (!next) throw new Error('Reading missing');
      const noticeNext = documentNext.querySelector('.notice');
      const notice = document.querySelector('.notice');
      if (notice && noticeNext) {
        notice.className = noticeNext.className;
        notice.textContent = noticeNext.textContent;
      }
      if (noticeNext && noticeNext.classList.contains('error')) {
        section.classList.remove('tarot-shuffling');
        form.dataset.busy = 'false';
        button.disabled = false;
        status.textContent = '';
        return;
      }
      const success = Boolean(next.querySelector('.tarot-front'));
      if (success) {
        status.textContent = 'Revealing your card…';
        if (!reduced) await pause(Math.max(0, 950 - (Date.now() - started)));
        section.classList.remove('tarot-shuffling');
        section.classList.add('tarot-revealing');
        if (!reduced) await pause(420);
      }
      section.replaceWith(document.importNode(next, true));
      const nextAsk = documentNext.querySelector('.ask-card-section');
      const currentAsk = document.querySelector('.ask-card-section');
      if (nextAsk && currentAsk) currentAsk.replaceWith(document.importNode(nextAsk, true));
      if (success) {
        const heading = document.querySelector('.tarot-reading h3');
        heading.tabIndex = -1;
        heading.focus({preventScroll: true});
      }
    } catch (error) {
      console.error('Tarot draw failed', error);
      section.classList.remove('tarot-shuffling', 'tarot-revealing');
      form.dataset.busy = 'false';
      button.disabled = false;
      status.textContent = '';
      const notice = document.querySelector('.notice');
      if (notice) {
        notice.className = 'notice error';
        notice.textContent = 'The card could not be drawn. Please try again.';
      }
    } finally {
      progress.forEach(window.clearTimeout);
    }
  });
  document.addEventListener('click', event => {
    const chip = event.target.closest('[data-card-question]');
    if (!chip) return;
    const area = chip.closest('.ask-card-section')?.querySelector('.ask-card-form textarea');
    if (!area) return;
    area.value = chip.dataset.cardQuestion;
    area.dispatchEvent(new Event('input', {bubbles: true}));
    area.focus();
  });
  document.addEventListener('input', event => {
    if (!event.target.matches('.ask-card-form textarea')) return;
    const count = event.target.closest('.ask-card-form').querySelector('[data-card-count]');
    count.textContent = event.target.value.length;
  });
  document.addEventListener('submit', async event => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.matches('.ask-card-form')) return;
    event.preventDefault();
    if (form.dataset.busy === 'true') return;
    const section = form.closest('.ask-card-section');
    const button = form.querySelector('.ask-card-submit');
    const status = form.querySelector('.ask-card-status');
    form.dataset.busy = 'true';
    button.disabled = true;
    section.classList.add('is-listening');
    section.setAttribute('aria-busy', 'true');
    status.classList.remove('is-error');
    status.textContent = 'Listening to the card…';
    const slowTimer = window.setTimeout(() => { status.textContent = 'Finding the right words…'; }, 6500);
    try {
      const response = await fetch(form.action, {method: 'POST', body: new URLSearchParams(new FormData(form)), credentials: 'same-origin'});
      if (!response.ok) throw new Error('Request failed');
      const documentNext = new DOMParser().parseFromString(await response.text(), 'text/html');
      const next = documentNext.querySelector('.ask-card-section');
      if (!next) throw new Error('Answer missing');
      const noticeNext = documentNext.querySelector('.notice');
      if (noticeNext?.classList.contains('error')) throw new Error(noticeNext.textContent.trim());
      if (!next.querySelector('.ask-card-reply')) throw new Error('The card did not answer. Please try again.');
      section.replaceWith(document.importNode(next, true));
      const reply = document.querySelector('.ask-card-reply');
      reply.tabIndex = -1;
      reply.focus({preventScroll: true});
    } catch (error) {
      section.classList.remove('is-listening');
      section.setAttribute('aria-busy', 'false');
      form.dataset.busy = 'false';
      button.disabled = false;
      status.classList.add('is-error');
      status.textContent = error.message === 'Request failed'
        ? 'The connection was interrupted. Please try again.' : error.message;
    } finally {
      window.clearTimeout(slowTimer);
    }
  });
})();
</script>"""


def overview_clock(day):
    current = now()
    zone = config()["timezone"]
    esc = html.escape
    return (f"<div class='live-clock' id='overview-clock' data-timezone='{esc(zone, quote=True)}' data-day='{esc(day, quote=True)}' aria-label='Current time in {esc(zone, quote=True)}'>"
            f"<div class='clock-top'><span>LOCAL TIME</span><span class='clock-live'>NOW</span></div>"
            f"<div class='clock-face'><time class='clock-digits' datetime='{current.isoformat()}' aria-live='off'>"
            f"<span data-hour>{current:%H}</span><span class='clock-colon'>:</span><span data-minute>{current:%M}</span>"
            f"<span class='clock-seconds' data-second>{current:%S}</span></time><span class='clock-orbit' aria-hidden='true'></span></div>"
            f"<div class='clock-date' data-date>{esc(current.strftime('%A, %d %B %Y'))}</div>"
            f"<div class='clock-zone'>{esc(zone)}</div></div>")


def pet_panel(notice="", page="/"):
    esc = html.escape
    pet, history = get_pet()
    species = pet["species"] if pet else "cat"
    illustration = (f"<div class='pet-illustration {species}' id='pet-illustration' aria-hidden='true'>"
                    "<i class='pet-tail'></i><div class='pet-body'><i class='pet-belly'></i></div>"
                    "<i class='pet-paw left'></i><i class='pet-paw right'></i>"
                    "<div class='pet-ear left'></div><div class='pet-ear right'></div><div class='pet-face'>"
                    "<i class='pet-eye left'></i><i class='pet-eye right'></i><i class='pet-nose'></i>"
                    "<i class='pet-cheek left'></i><i class='pet-cheek right'></i><i class='pet-mouth'>ω</i>"
                    "</div></div>")
    notice_text = notice.removeprefix("Pet: ").removeprefix("Pet failed: ")
    local_notice = (f"<p class='pet-local-notice{' error' if notice.startswith('Pet failed:') else ''}' role='status'>{esc(notice_text)}</p>"
                    if notice else "")
    if pet:
        bubbles = "".join(f"<div class='pet-bubble {item['role']}'>{esc(item['body'])}</div>" for item in history)
        if not bubbles: bubbles = f"<div class='pet-bubble pet'>Hi, I'm {esc(pet['name'])}. What shall we talk about?</div>"
        inner = (f"<span class='pet-kicker'>YOUR COMPANION · {esc(PET_TYPES[species][0].upper())}</span>"
                 f"<h3>{esc(pet['name'])}</h3><p>A small pause in your day, whenever you need one.</p>"
                 f"<div class='pet-history' aria-label='Recent pet conversation'>{bubbles}</div>"
                 "<form class='pet-message-form' method='post' action='/pet-chat'>"
                 f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='{page}'>"
                 "<label for='pet-message'>Say something</label><div class='pet-input-row'>"
                 "<input id='pet-message' name='message' maxlength='500' required autocomplete='off' placeholder='How was your day?'>"
                 "<button class='pet-submit' type='submit'>Send ↗</button></div></form>"
                 "<div class='pet-quick' aria-label='Quick messages'><button type='button' data-pet-prompt='Tell me a little joke.'>Tell a joke</button>"
                 "<button type='button' data-pet-prompt='Could you cheer me on?'>Cheer me up</button>"
                 "<button type='button' data-pet-prompt='What should we talk about today?'>Let's chat</button></div>"
                 + local_notice + "<p class='pet-privacy'>Only your message and recent pet chat go to the AI. Calendar and email stay out of this chat.</p>")
        scene_label = "AT HOME · READY TO CHAT"
    else:
        choices = "".join(f"<label class='pet-choice'><input type='radio' name='species' value='{key}'{' checked' if key == 'cat' else ''}><span>{icon} {label}</span></label>"
                          for key, icon, label in (("cat", "✦", "Cat"), ("fox", "◇", "Fox"), ("bunny", "✿", "Bunny")))
        inner = ("<span class='pet-kicker'>A LITTLE COMPANY</span><h3>Someone to come home to</h3>"
                 "<p>Choose a companion, give them a name, and start a conversation.</p>"
                 "<form class='pet-adopt-form' method='post' action='/adopt-pet'>"
                 f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='{page}'>"
                 f"<label>Choose your pet</label><div class='pet-choices'>{choices}</div>"
                 "<label for='pet-name'>Give them a name</label><div class='pet-input-row'>"
                 "<input id='pet-name' name='name' maxlength='24' required autocomplete='off' placeholder='A name you like'>"
                 "<button class='pet-submit' type='submit'>Adopt pet ↗</button></div></form>"
                 + local_notice + "<p class='pet-privacy'>Your companion resets when the app restarts. Talking uses your saved API key.</p>")
        scene_label = "PICK YOUR NEW FRIEND"
    last_role = history[-1]["role"] if history else ""
    return ("<section class='pet-section' id='pet' aria-label='Pet companion'>"
            "<div class='pet-heading'><div><span class='eyebrow'>A QUIET CORNER</span><h2>Your little companion</h2></div>"
            f"<small>One friend, many conversations.</small></div><div class='pet-card' data-last-role='{last_role}'>"
            f"<div class='pet-scene'><span class='pet-sparkle one' aria-hidden='true'>✦</span>"
            "<span class='pet-sparkle two' aria-hidden='true'>✧</span><span class='pet-sparkle three' aria-hidden='true'>✦</span>"
            "<span class='pet-thought' aria-hidden='true'>thinking<span>·</span><span>·</span><span>·</span></span>"
            f"<button type='button' class='pet-play-button' aria-label='Pet the companion'>{illustration}"
            "<span class='pet-shadow' aria-hidden='true'></span></button>"
            f"<span class='pet-scene-label' id='pet-scene-label'>{scene_label}</span>"
            "<span class='pet-tap-hint'>Tap your friend to say hello</span></div>"
            f"<div class='pet-content'>{inner}</div></div></section>")


PET_SCRIPT = """<script>
const petCard = document.querySelector('.pet-card');
const petPlay = document.querySelector('.pet-play-button');
const petLabel = document.getElementById('pet-scene-label');
const restingLabel = petLabel.textContent;
petPlay.addEventListener('click', () => {
  petCard.classList.remove('is-petted'); void petCard.offsetWidth;
  petCard.classList.add('is-petted');
  petLabel.textContent = '♥  HELLO, FRIEND!';
  window.setTimeout(() => { petCard.classList.remove('is-petted'); petLabel.textContent = restingLabel; }, 1700);
});
if (location.hash === '#pet' && petCard.dataset.lastRole === 'pet') {
  petCard.classList.add('is-waving');
  window.setTimeout(() => petCard.classList.remove('is-waving'), 1700);
}
document.querySelectorAll('.pet-choice input').forEach(input => input.addEventListener('change', () => {
  const art = document.getElementById('pet-illustration');
  art.className = 'pet-illustration ' + input.value;
}));
document.querySelectorAll('[data-pet-prompt]').forEach(button => button.addEventListener('click', () => {
  const input = document.getElementById('pet-message'); input.value = button.dataset.petPrompt; input.focus();
}));
document.querySelectorAll('.pet-adopt-form,.pet-message-form').forEach(form => form.addEventListener('submit', () => {
  const button = form.querySelector('.pet-submit'); button.disabled = true;
  button.textContent = form.classList.contains('pet-message-form') ? 'Thinking…' : 'Coming home…';
  document.querySelector('.pet-card').classList.add('is-thinking');
}));
const petHistory = document.querySelector('.pet-history'); if (petHistory) petHistory.scrollTop = petHistory.scrollHeight;
</script>"""


REMINDER_FILTER_SCRIPT = """<script>
(() => {
  const filters = document.querySelector('[data-reminder-filters]');
  const list = document.querySelector('[data-reminder-list]');
  if (!filters || !list) return;

  const items = [...list.querySelectorAll('[data-reminder-row]')];
  const selects = [...filters.querySelectorAll('select')];
  const placeholder = list.querySelector('.empty');
  const noMatch = document.querySelector('[data-reminder-no-match]');
  const count = filters.querySelector('[data-reminder-count]');
  const storageKey = 'daybook.reminderFilters';
  let savedFilters = {};
  const storedFilters = window.localStorage.getItem(storageKey);
  if (storedFilters) {
    try {
      const parsedFilters = JSON.parse(storedFilters);
      savedFilters = parsedFilters && typeof parsedFilters === 'object' && !Array.isArray(parsedFilters)
        ? parsedFilters
        : {};
    } catch (error) {
      console.warn('Ignoring invalid saved reminder filters.', error);
      window.localStorage.removeItem(storageKey);
    }
  }
  for (const select of selects) {
    const savedValue = savedFilters[select.dataset.filter];
    if ([...select.options].some(option => option.value === savedValue)) {
      select.value = savedValue;
    }
  }

  function update() {
    const selected = Object.fromEntries(selects.map(select => [select.dataset.filter, select.value]));
    window.localStorage.setItem(storageKey, JSON.stringify(selected));
    let visible = 0;
    for (const item of items) {
      const matches = Object.entries(selected).every(([key, value]) =>
        value === 'all' || item.dataset[key] === value);
      item.closest('li').hidden = !matches;
      if (matches) visible += 1;
    }
    if (placeholder) placeholder.hidden = items.length > 0;
    noMatch.hidden = items.length === 0 || visible > 0;
    count.textContent = `Showing ${visible} of ${items.length} reminders`;
  }

  filters.addEventListener('change', update);
  filters.querySelector('[data-reminder-clear]').addEventListener('click', () => {
    for (const select of selects) select.value = 'all';
    update();
  });
  update();
})();
</script>"""


QUICK_ADD_SCRIPT = """<script>
(() => {
  const advanced = document.querySelector('.quick-add-advanced');
  if (!advanced) return;
  const controls = [...advanced.querySelectorAll('input, select, textarea')];
  const syncDisabledState = () => {
    for (const control of controls) control.disabled = !advanced.open;
  };
  advanced.addEventListener('toggle', syncDisabledState);
  syncDisabledState();
})();
</script>"""

def calendar_month_view(today, month=None, day=None):
    """Render a month grid from imported events; highlight today and the chosen day."""
    try:
        first = calendar_month_start(month)
    except ValueError:
        first = today.replace(day=1)
    next_first = next_calendar_month(first)
    previous = first - dt.timedelta(days=1)
    selected = today if first.year == today.year and first.month == today.month else first
    if day:
        try:
            choice = dt.date.fromisoformat(day)
            if choice.year == first.year and choice.month == first.month:
                selected = choice
        except ValueError:
            pass
    month_key = first.strftime("%Y-%m")
    con = db()
    stored = [dict(row) for row in con.execute("select * from events where source!='demo'")]
    synced = con.execute("select synced_at from calendar_syncs where month=?", (month_key,)).fetchone()
    con.close()
    by_day = {}
    month_end = next_first - dt.timedelta(days=1)
    for item in stored:
        try:
            starts, ends = iso(item["start"]), iso(item["end"])
        except (ValueError, TypeError):
            continue
        if ends <= starts:
            continue
        current = max(starts.date(), first)
        last = min((ends - dt.timedelta(microseconds=1)).date(), month_end)
        while current <= last:
            by_day.setdefault(current, []).append(item)
            current += dt.timedelta(days=1)
    for items in by_day.values():
        items.sort(key=lambda item: iso(item["start"]))
    esc = html.escape
    weekdays = "".join(f"<span>{label}</span>" for label in ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"))
    cells = []
    for week in month_calendar.Calendar(firstweekday=0).monthdatescalendar(first.year, first.month):
        for date in week:
            inside = date.month == first.month
            items = by_day.get(date, []) if inside else []
            classes = "calendar-day"
            if not inside: classes += " is-outside"
            if date == today: classes += " is-today"
            if date == selected: classes += " is-selected"
            target = f"/calendar?month={date:%Y-%m}&day={date.isoformat()}"
            label = f"{date:%A}, {date.day} {date:%B %Y}; {len(items)} {'event' if len(items) == 1 else 'events'}"
            preview = f"<span class='calendar-event'>{esc(items[0]['title'])}</span>" if items else "<span class='calendar-day-quiet' aria-hidden='true'>·</span>"
            more = f"<span class='calendar-more'>+{len(items)-1} more</span>" if len(items) > 1 else ""
            cells.append(f"<a class='{classes}' href='{target}' aria-label='{esc(label, quote=True)}'"
                         + (" aria-current='date'" if date == today else "")
                         + f"><span class='calendar-day-number'>{date.day}</span>{preview}{more}</a>")
    sync_text = ("Updated " + iso(synced["synced_at"]).strftime("%d %b, %H:%M")
                 if synced else "Select Update calendar to load this month from Apple Calendar")
    month_html = ("<section class='month-card' aria-label='Month calendar'><div class='month-toolbar'>"
                  f"<div><span class='eyebrow'>MONTH VIEW</span><h2>{first:%B %Y}</h2><p>{sync_text}</p></div>"
                  "<div class='month-controls'>"
                  f"<a href='/calendar?month={previous:%Y-%m}' aria-label='Previous month'>←</a>"
                  "<a class='month-today-link' href='/calendar'>Today</a>"
                  f"<a href='/calendar?month={next_first:%Y-%m}' aria-label='Next month'>→</a></div></div>"
                  f"<div class='calendar-weekdays'>{weekdays}</div><div class='calendar-grid'>{''.join(cells)}</div>"
                  "<div class='calendar-legend'><span><i class='today-swatch'></i> Today</span><span><i class='event-swatch'></i> Event</span></div></section>")
    unique_ids = {item["id"] for items in by_day.values() for item in items}
    return month_html, by_day.get(selected, []), selected, month_key, len(unique_ids), bool(synced)


def render(brief, notice="", page="/", calendar_month=None, calendar_day=None, shelf="1", preview=False):
    esc = html.escape
    day = brief["day"]
    demo_preview = page == "/" and preview and not any(brief[key] for key in ("events", "due", "news"))
    agent = brief.get("agent", {})
    if agent.get("status") == "ready":
        agent_html = (f"<h2>Today's focus: {esc(agent['priority_title'])}</h2>"
                      f"<p>{esc(agent['reason'])}</p><p class='priority-step'>↗ {esc(agent['next_step'])}</p>"
                      f"<p class='priority-meta'>From <strong>{esc(agent['source'])}</strong> · Check the source before acting</p>")
    else:
        messages = {"needs_update": "Select Update to check your calendar and due dates.",
                    "not_configured": "AI suggestions need an API key in API.txt.",
                    "no_data": "No events or deadlines to rank today.",
                    "unavailable": "Couldn't load a suggestion. Your calendar and due dates are still available."}
        agent_html = f"<h2>Today's focus</h2><p class='hero-empty'>{esc(messages.get(agent.get('status'), messages['needs_update']))}</p>"
    def rows(items, fmt):
        return "".join(f"<li>{fmt(x)}</li>" for x in items) or "<li class='empty'>Nothing to show yet.</li>"
    def card_head(title, subtitle, count):
        return f"<div class='card-head'><div><h2>{title}</h2><p>{subtitle}</p></div><span class='card-kicker'>{count}</span></div>"
    events = rows(brief["events"], lambda x: f"<div class='event-row'><time class='event-time'>{esc(iso(x['start']).strftime('%H:%M'))}</time><span class='timeline-dot'></span><div><div class='row-title'>{esc(x['title'])}</div><div class='row-meta'>{esc(x['source'])}</div></div></div>")
    due = rows(brief["due"], lambda x: f"<div class='simple-row'><span class='row-badge amber'>↗</span><div class='row-body'><div class='row-title'>{esc(x['title'])}</div><div class='row-meta'>{esc(x['date'])} · {esc(x['source'])}</div></div></div>")
    news = rows(brief["news"], lambda x: f"<div class='simple-row'><span class='row-badge'>↗</span><div class='row-body'><a href='{esc(x['url'],quote=True)}' target='_blank' rel='noopener noreferrer'>{esc(x['title'])}</a><small>{'New since yesterday · ' if x['new_since_yesterday'] else ''}{esc(x['source'])}</small><form class='tiny-actions' method='post' action='/feedback'><input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='/discover'><input type='hidden' name='id' value='{esc(x['id'],quote=True)}'><button name='choice' value='open'>Useful</button><button name='choice' value='skip'>Skip</button></form></div></div>")
    learning = rows(brief["learning"], lambda x: f"<div class='simple-row'><span class='row-badge green'>✦</span><div class='row-body'><a href='{esc(x['url'],quote=True)}' target='_blank' rel='noopener noreferrer'>{esc(x['title'])}</a><small>Read abstract → reproduce one idea → note a limitation</small></div></div>")
    def admin_edit_panel(entry, due_date=None, amount=None, status=None, snoozed_until=None):
        mail_id = entry["mail_id"]
        item_id = entry.get("item_id", "")
        current_date = _resolved_deadline(due_date if due_date is not None else entry.get("date"))
        current_type = entry.get("email_type", entry.get("category", "others"))
        current_status = status or entry.get("status", "open")
        current_amount = (entry.get("amount") or "") if amount is None else (amount or "")
        current_snooze = snoozed_until or entry.get("snoozed_until") or ""
        current_duration = int(entry.get("duration_mins") or 0)
        if current_duration < 15:
            current_duration = (
                BILL_DEFAULT_DURATION_MINS
                if current_type == "bill"
                else REMINDER_DEFAULT_DURATION_MINS)
        fields = (
            ("bill", "Bill"), ("renewal", "Renewal"), ("appointment", "Appointment"),
            ("others", "Other actionable"), ("ignored", "Ignored"),
        )
        type_options = "".join(
            f"<option value='{value}'{' selected' if current_type == value else ''}>{label}</option>"
            for value, label in fields)
        status_options = "".join(
            f"<option value='{value}'{' selected' if current_status == value else ''}>{value.title()}</option>"
            for value in ("open", "done", "snoozed"))
        form_id = hashlib.sha256(
            f"{mail_id}:{item_id}:{current_date.isoformat() if current_date else ''}".encode()).hexdigest()[:12]
        item_id_input = (
            f"<input type='hidden' name='item_id' value='{esc(item_id, quote=True)}'>"
            if item_id else "")
        return (
            f"<details class='admin-edit'><summary class='admin-edit-toggle' aria-label='Edit reminder'>"
            "<span aria-hidden='true'>✎</span><span class='admin-edit-label'>Edit</span></summary>"
            f"<form class='admin-reminder-form' method='post' action='/edit-admin-reminder' id='admin-edit-{form_id}'>"
            f"<input type='hidden' name='csrf' value='{CSRF}'>"
            "<input type='hidden' name='page' value='/life-admin'>"
            f"<input type='hidden' name='mail_id' value='{esc(mail_id, quote=True)}'>"
            f"{item_id_input}"
            "<label>Reminder title<input name='title' maxlength='160' required "
            f"value='{esc(entry.get('title', ''), quote=True)}'></label>"
            "<div class='field-row'>"
            f"<label>Type<select name='email_type'>{type_options}</select></label>"
            f"<label>Deadline<input type='date' name='due_date' value='{current_date.isoformat() if current_date else ''}'></label>"
            f"<label>Amount / currency<input name='amount' maxlength='80' value='{esc(current_amount, quote=True)}'></label>"
            f"<label>Duration (minutes)<input type='number' name='duration_mins' min='15' max='480' required value='{current_duration}'></label>"
            f"<label>Status<select name='status'>{status_options}</select></label>"
            f"<label>Snoozed until<input type='date' name='snoozed_until' value='{esc(current_snooze, quote=True)}'></label>"
            "</div><label>Notes<textarea name='notes' maxlength='1000' rows='3'>"
            f"{esc(entry.get('manual_notes', entry.get('reason', '')))}</textarea></label>"
            "<small class='admin-edit-hint'>The time tag is recalculated from the deadline and your configured timezone. "
            "The original email subject and message are not changed.</small>"
            "<button class='button button-primary' type='submit'>Save reminder</button></form></details>"
        )
    def reminder_row(x):
        state = x["status"]
        time_group = urgency_time_tag(x.get("date"), dt.date.fromisoformat(brief["day"]), state)
        if state == "done":
            controls = [("reopen", "Reopen")]
        else:
            controls = [("done", "Done"), ("snooze_3d", "Snooze 3d"), ("snooze_before_due", "Snooze until before due")]
            if state == "snoozed":
                controls.append(("reopen", "Reopen"))
        forms = "".join(
            f"<form method='post' action='/reminder-action'><input type='hidden' name='csrf' value='{CSRF}'>"
            f"<input type='hidden' name='page' value='/life-admin'><input type='hidden' name='id' value='{esc(x['id'], quote=True)}'>"
            f"<button name='action' value='{action}'>{label}</button></form>"
            for action, label in controls)
        details = (f"<details class='admin-details'><summary>Review source · {esc(x['sender'])} · {esc(x['source'])}</summary>"
                   f"<pre>{esc(x['body'][:6000])}</pre></details>")
        amount = f" · {esc(x['amount'])}" if x.get("amount") else ""
        countdown = f"{abs(x['days_until_due'])} days overdue" if x["days_until_due"] < 0 else (
            "Due today" if x["days_until_due"] == 0 else f"Due in {x['days_until_due']} days")
        ambiguity = f" · Date may be ambiguous ({', '.join(esc(value) for value in x['alternate_dates'])})" if x["date_ambiguous"] else ""
        status = f"<span class='admin-badge {esc(state)}'>{esc(state)}</span>"
        verification_class = " human-edited-tag" if x["verification_status"] == "human edited" else ""
        verification = (
            f"<span class='verification-tag{verification_class}'>{esc(x['verification_status'])}</span>")
        time_label = {
            "today": "Today", "overdue": "Overdue",
            "due_soon": "Due soon", "prepare": "Prepare",
        }.get(time_group, "")
        time_badge = (
            f"<span class='admin-badge time-tag {esc(time_group)}'>{time_label}</span>"
            if time_label else "")
        verification_reason = (
            f"<div class='row-meta verification-reason'>{esc(x['verification_reason'])}</div>"
            if x.get("verification_reason") else "")
        edit_entry = {
            "mail_id": x.get("mail_id", x["id"]), "title": x["title"],
            "item_id": x.get("item_id", ""),
            "email_type": x["category"], "amount": x.get("amount", ""),
            "duration_mins": x.get("duration_mins", 0),
            "manual_notes": x.get("manual_notes", ""), "status": state,
        }
        edit_panel = admin_edit_panel(
            edit_entry, x["date"], x.get("amount", ""),
            state, x.get("snoozed_until"))
        return (f"<div class='simple-row' data-reminder-row data-type='{esc(x['category'], quote=True)}' "
                f"data-time='{time_group}' data-status='{esc(state, quote=True)}'>"
                f"<span class='row-badge amber'>!</span><div class='row-body'>"
                f"<div class='reminder-card-header'>"
                f"<div class='reminder-card-content'><div class='row-title'>{esc(x['title'])}</div>"
                f"<div class='reminder-card-tags'><span class='admin-badge'>{esc(ADMIN_LABELS.get(x['category'], 'Reminder'))}</span>"
                f"{time_badge}{status}{verification}</div>"
                f"<div class='row-meta'>{esc(x['date'])} · {countdown}{amount}{ambiguity}</div></div>"
                f"{edit_panel}</div>"
                f"<div class='row-meta'>{esc(x['sender'])} · {esc(x['source'])}"
                f"{' · ' + esc(x['extraction_warning']) if x['extraction_warning'] else ''}</div>"
                f"{verification_reason}"
                f"{'<blockquote>' + esc(x['evidence_quote']) + '</blockquote>' if x['evidence_quote'] else ''}"
                f"<div class='admin-actions'>{forms}</div>{details}</div></div>")
    def admin_entry_row(entry):
        date_label = ""
        category = entry.get("email_type", entry["category"])
        row_status = entry.get("status", "open")
        time_group = (
            "not_applicable" if category == "ignored"
            else urgency_time_tag(
                entry.get("date"), dt.date.fromisoformat(brief["day"]), row_status))
        if entry.get("date") and _resolved_deadline(entry["date"]):
            date_label = f" · {esc(entry['date'])}"
        category_label = ADMIN_LABELS.get(category, "Other actionable")
        time_label = {
            "today": "Today", "overdue": "Overdue",
            "due_soon": "Due soon", "prepare": "Prepare",
        }.get(time_group, "")
        time_badge = (
            f"<span class='admin-badge time-tag {esc(time_group)}'>{time_label}</span>"
            if time_label else "")
        reason = f"<div class='row-meta verification-reason'>{esc(entry['reason'])}</div>" if entry["reason"] else ""
        status_badge = (
            f"<span class='admin-badge {esc(row_status)}'>{esc(row_status)}</span>"
            if entry.get("manual_edited") else "")
        verification_class = " human-edited-tag" if entry["verification_status"] == "human edited" else ""
        details = (
            f"<details class='admin-details'><summary>Review source · {esc(entry['sender'])} · {esc(entry['source'])}</summary>"
            f"<pre>{esc(entry['body'][:6000])}</pre></details>")
        return (f"<div class='simple-row' data-reminder-row data-type='{esc(category, quote=True)}' "
                f"data-time='{time_group}' data-status='{esc(row_status, quote=True)}'>"
                f"<span class='row-badge amber'>{'?' if entry['classification'] == 'ambiguous' else '✉'}</span>"
                f"<div class='row-body'><div class='reminder-card-header'>"
                f"<div class='reminder-card-content'><div class='row-title'>{esc(entry['title'])}</div>"
                f"<div class='reminder-card-tags'><span class='admin-badge'>{esc(category_label)}</span>"
                f"{time_badge}{status_badge}<span class='verification-tag{verification_class}'>{esc(entry['verification_status'])}</span></div>"
                f"<div class='row-meta'>{date_label.lstrip(' · ')}</div></div>"
                f"{admin_edit_panel(entry)}</div>"
                f"<div class='row-meta'>{esc(entry['sender'])} · {esc(entry['source'])}</div>"
                f"{reason}{details}</div></div>")
    admin_items = []
    for entry in brief.get("admin_entries", []):
        if entry.get("reminders"):
            for reminder in entry["reminders"]:
                deadline = (
                    None if entry.get("classification") == "ambiguous"
                    else _resolved_deadline(reminder.get("date")))
                admin_items.append((deadline, reminder.get("id", ""), reminder.get("title", ""),
                                    reminder_row(reminder)))
        else:
            deadline = (
                None if entry.get("classification") == "ambiguous"
                else _resolved_deadline(entry.get("date")))
            admin_items.append((deadline, entry.get("mail_id", ""), entry.get("title", ""),
                                admin_entry_row(entry)))
    admin_items.sort(key=lambda item: (
        item[0] is None, item[0] or dt.date.max, item[1], item[2].casefold()))
    admin_rows = "".join(f"<li>{item[3]}</li>" for item in admin_items)
    admin_rows = admin_rows or "<li class='empty'>No email entries to show yet.</li>"
    reminder_filters = (
        "<div class='reminder-filters' data-reminder-filters>"
        "<label>Type<select data-filter='type'><option value='all'>All types</option>"
        "<option value='bill'>Bill</option><option value='renewal'>Renewal</option>"
        "<option value='appointment'>Appointment</option><option value='others'>Other actionable</option>"
        "<option value='ignored'>Ignored</option></select></label>"
        "<label>Time<select data-filter='time'><option value='all'>All times</option>"
        "<option value='today'>Today</option><option value='overdue'>Overdue</option>"
        "<option value='due_soon'>Due soon (1–7 days)</option>"
        "<option value='prepare'>Prepare (8+ days or no fixed date)</option></select></label>"
        "<label>Status<select data-filter='status'><option value='all'>All statuses</option>"
        "<option value='open'>Open</option><option value='done'>Done</option>"
        "<option value='snoozed'>Snoozed</option></select></label>"
        "<button type='button' data-reminder-clear>Clear filters</button>"
        "<span class='reminder-filter-count' data-reminder-count role='status' aria-live='polite'></span></div>")
    reminder_list = (
        f"<div class='reminder-scroll' role='region' aria-label='Scrollable life admin reminders' tabindex='0'>"
        f"<ul class='list' data-reminder-list>{admin_rows}</ul></div>"
        "<p class='reminder-no-match' data-reminder-no-match hidden>No reminders match these filters.</p>")
    clashes = rows(brief["clashes"], lambda x: f"<div class='simple-row'><span class='row-badge amber'>!</span><div class='row-body'><div class='row-title'>{esc(x)}</div><div class='row-meta'>Deadline falls on a busy day</div></div></div>")
    display_date = dt.date.fromisoformat(day).strftime("%a, %d %b %Y")
    name_raw = config()["name"]
    name = esc(name_raw)
    page = page if page in PAGES else "/"
    page_name = PAGES[page][0]
    def active_attr(path):
        return " class='active' aria-current='page'" if page == path else ""
    tab_labels = {"/inbox": "Inbox", "/learning": "Learning", "/life-admin": "Life admin"}
    nav = "".join(f"<a href='{path}' aria-label='{esc(label, quote=True)}'{active_attr(path)}><span class='bookmark-no' aria-hidden='true'>{index:02d}</span><span class='nav-icon' aria-hidden='true'>{icon}</span><span class='nav-text'>{esc(tab_labels.get(path, label))}</span></a>"
                  for index, (path, (label, icon)) in enumerate(PAGES.items(), 1))

    def action_form(action, label, primary=False, extra=""):
        loading = " onsubmit=\"const b=this.querySelector('button');b.disabled=true;b.classList.add('is-loading');b.querySelector('.button-label').textContent='Updating…'\"" if action == "/update" else ""
        icon = "<span class='button-icon' aria-hidden='true'>↻</span><span class='spinner' aria-hidden='true'></span>" if action == "/update" else ""
        return (f"<form method='post' action='{action}'{loading}><input type='hidden' name='csrf' value='{CSRF}'>"
                f"<input type='hidden' name='page' value='{page}'>{extra}<button class='button{' button-primary' if primary else ''}' type='submit'>"
                f"{icon}<span class='button-label'>{label}</span></button></form>")

    def qq_dialog():
        saved = qq_connection()
        account = saved.get("email", "")
        code_required = "" if saved.get("authorization_code") else " required"
        return ("<dialog id='mail-dialog' class='mail-dialog' aria-labelledby='mail-dialog-title'><div class='mail-dialog-inner'>"
                "<div class='mail-dialog-head'><div><span class='eyebrow'>QQ MAIL</span><h2 id='mail-dialog-title'>Sync inbox</h2></div>"
                "<form method='dialog'><button class='dialog-close' aria-label='Close'>×</button></form></div>"
                "<p>Connect your QQ inbox to find dates and reminders. Daybook only reads recent messages.</p>"
                "<form method='post' action='/sync-qq-mail' onsubmit=\"const b=this.querySelector('button[type=submit]');b.disabled=true;b.textContent='Syncing…'\"><input type='hidden' name='csrf' value='" + CSRF + "'>"
                "<input type='hidden' name='page' value='" + page + "'>"
                "<label for='qq-email'>QQ email address</label><input id='qq-email' name='email' type='email' autocomplete='email' required value='" + esc(account, quote=True) + "' placeholder='you@qq.com'>"
                "<label for='qq-code'>QQ Mail authorization code</label><input id='qq-code' name='authorization_code' type='password' autocomplete='off' inputmode='text'" + code_required + " placeholder='" + ("Leave blank to use saved code" if account else "16-character code") + "'>"
                "<p class='dialog-hint'>Use the 16-character code from QQ Mail settings, not your QQ password. "
                "<a href='https://help.mail.qq.com/detail/106/985' target='_blank' rel='noopener noreferrer'>How to get it ↗</a> "
                "The code is saved only on this Mac after a successful sync.</p>"
                "<div class='dialog-actions'><button class='button button-primary' type='submit'>Sync mail →</button></div></form></div></dialog>")

    mail_sync_button = "<button class='button button-primary' type='button' onclick=\"document.getElementById('mail-dialog').showModal()\">Sync QQ Mail</button>"

    event_count, due_count, story_count = (2, 3, 4) if demo_preview else (
        len(brief["events"]), len(brief["due"]), len(brief["news"]))
    sample_label = " sample" if demo_preview else ""
    preview_tag = "<small class='stat-preview'>SAMPLE</small>" if demo_preview else ""
    hero = (f"<section class='hero hero-clock-layout' aria-labelledby='agent-heading'><div class='hero-content'><div class='hero-head'>"
            f"<span class='eyebrow' id='agent-heading'>TODAY'S NOTE</span>"
            f"</div>{agent_html}<div class='hero-bottom'><span class='hero-pill'>◫ &nbsp; {event_count}{sample_label} calendar events</span>"
            f"<span class='hero-pill'>↗ &nbsp; {due_count}{sample_label} deadlines</span></div></div>"
            f"{overview_clock(day)}</section>")
    stats = (f"<div class='stats' aria-label='Today at a glance'><div class='stat'><span class='stat-icon blue' aria-hidden='true'>◫</span><div><strong>{event_count}</strong><span>Events today</span>{preview_tag}</div></div>"
             f"<div class='stat'><span class='stat-icon amber' aria-hidden='true'>↗</span><div><strong>{due_count}</strong><span>Upcoming deadlines</span>{preview_tag}</div></div>"
             f"<div class='stat'><span class='stat-icon green' aria-hidden='true'>◇</span><div><strong>{story_count}</strong><span>Stories for you</span>{preview_tag}</div></div></div>")
    def section(title, subtitle, count, content):
        return f"<section class='card'>{card_head(title, subtitle, count)}{content}</section>"
    def banner(title, description, symbol):
        return f"<div class='page-banner'><div><strong>{title}</strong><p>{description}</p></div><span class='banner-mark' aria-hidden='true'>{symbol}</span></div>"
    def note(title, text, link=None, link_text=None):
        return (f"<div class='page-note'><strong>{title}</strong><br>{text}"
                + (f"<br><a class='side-action' href='{link}'>{link_text} →</a>" if link else "") + "</div>")
    links = (("/calendar", "◫", "Calendar", "See today's events"), ("/inbox", "✉", "Inbox & deadlines", "Review what is due"),
             ("/discover", "◇", "Discover", "Read your digest"), ("/learning", "✦", "Learning radar", "Explore papers"),
             ("/life-admin", "☼", "Life admin", "Check reminders"))
    link_grid = "<h2 class='section-label'>Notebook index</h2><div class='overview-links'>" + "".join(
        f"<a class='workspace-link' href='{path}'><span class='link-icon' aria-hidden='true'>{icon}</span><span class='arrow' aria-hidden='true'>↗</span><strong>{esc(label)}</strong><small>{description}</small></a>"
        for path, icon, label, description in links) + "</div>"

    if page == "/":
        today = dt.date.fromisoformat(day)
        title, subtitle, eyebrow = f"{today:%A}, {today.day} {today:%B}", "Calendar, deadlines, and reading for today.", "TODAY"
        actions = action_form("/update", "Update", True)
        content = hero + stats + link_grid + pet_panel(notice if notice.startswith(("Pet failed:", "Pet:")) else "")
    elif page == "/calendar":
        title, subtitle, eyebrow = "Calendar", "Events from your Apple Calendar.", "CALENDAR"
        month_html, selected_events, selected_date, month_key, month_count, synced = calendar_month_view(
            dt.date.fromisoformat(day), calendar_month, calendar_day)
        actions = action_form("/update", "Update calendar", True,
                              f"<input type='hidden' name='month' value='{month_key}'>"
                              f"<input type='hidden' name='day' value='{selected_date.isoformat()}'>")
        content = banner("Your calendar", "Choose a day to see its events. Today is marked in gold.", "◫") + month_html
        selected_rows = rows(selected_events, lambda x: (
            f"<div class='event-row'><time class='event-time'>{'All day' if iso(x['start']).time() == dt.time.min and iso(x['end']).time() == dt.time.min else 'Continues' if iso(x['start']).date() < selected_date else iso(x['start']).strftime('%H:%M')}</time>"
            f"<span class='timeline-dot'></span><div><div class='row-title'>{esc(x['title'])}</div><div class='row-meta'>{esc(x['source'])}</div></div></div>"))
        selected_label = f"{selected_date:%A}, {selected_date.day} {selected_date:%B}"
        content += "<div class='page-layout'>" + section(selected_label, "Events in local time", f"{len(selected_events)} {'event' if len(selected_events) == 1 else 'events'}", f"<ul class='list selected-day-list'>{selected_rows}</ul>")
        content += "<div class='page-stack'>" + section("Month at a glance", "From your saved calendar events", month_key.upper(),
            f"<div class='mini-stat'><span>Events this month</span><strong>{month_count}</strong></div>"
            f"<div class='mini-stat'><span>Selected day</span><strong>{len(selected_events)} {'event' if len(selected_events) == 1 else 'events'}</strong></div>"
            f"<div class='mini-stat'><span>Calendar status</span><strong>{'Updated' if synced else 'Update needed'}</strong></div>"
            "<a class='side-action' href='/inbox'>Review deadlines →</a>")
        content += note("Read-only", "Events come from calendars visible in the macOS Calendar app. Daybook does not change them.") + "</div></div>"
        content += tarot_panel(dt.date.fromisoformat(day)) + ask_card_panel(dt.date.fromisoformat(day))
    elif page == "/inbox":
        title, subtitle, eyebrow = "Inbox & deadlines", "Dates found in your email.", "INBOX"
        actions = mail_sync_button
        content = banner("Dates from email", "Check the original message before you act on a date.", "✉")
        content += "<div class='page-layout'>" + section("Upcoming deadlines", "Within the next seven days", f"{len(brief['due'])} items", f"<ul class='list'>{due}</ul>")
        content += "<div class='page-stack'>" + section("Mail triage", "Latest imported messages", f"{brief['counts']['mail']} total", mail_table())
        content += note("About QQ Mail", "Sync reads recent Inbox messages. You can also import EML files locally.") + "</div></div>" + qq_dialog()
    elif page == "/discover":
        from discover.ui import render_discover_content
        from discover.integration import get_bridge
        title, subtitle, eyebrow = "Discover", "Your daily reading, with sources and context.", "FEEDS"
        actions = ""
        view = brief.get("_discover_view")
        content = render_discover_content(view if view is not None else get_bridge(ROOT).view(), CSRF)
    elif page == "/learning":
        import learning_radar
        title, subtitle, eyebrow = "Learning radar", "Resources for your interests and reading level.", "LEARNING"
        actions = action_form("/learning/refresh", "Refresh arXiv papers", True)
        content = learning_radar.render(db, config(), action_form, shelf)
    else:
        title, subtitle, eyebrow = "Life admin", "Reminders and a realistic weekly plan, grounded in your sources.", "LIFE ADMIN · MODULES D & E"
        actions = mail_sync_button
        today = dt.date.fromisoformat(day)
        settings = config()
        plan = plan_blocks_for(today)
        planner_run = planner_run_for(today)
        tasks = planner_tasks()
        health = planner_health(
            plan, tasks, events_for_period(today), settings,
            planner_run["unplanned"] if planner_run else [])
        def block_row(block):
            forms = []
            if block["status"] == "proposed":
                forms.append(("accept", "Accept"))
            if block["status"] in ("proposed", "accepted"):
                forms.append(("done", "Done"))
            if block["status"] == "accepted":
                forms.append(("slipped", "Slipped → re-plan"))
            controls = "".join(
                f"<form method='post' action='/plan-action'><input type='hidden' name='csrf' value='{CSRF}'>"
                f"<input type='hidden' name='page' value='/life-admin'><input type='hidden' name='id' value='{esc(block['id'], quote=True)}'>"
                f"<button name='action' value='{action}'>{label}</button></form>"
                for action, label in forms)
            mode = block.get("detail_mode") or "asap"
            planner_mode = block.get("planner_mode") or "legacy"
            block_type = block.get("block_type") or "main"
            badges = (
                f"<span class='admin-badge'>{esc(mode.replace('_', ' '))}</span>"
                + (f" <span class='admin-badge planner-mode'>{esc(planner_mode)} plan</span>"
                   if planner_mode in ("ai", "code") else "")
                + (" <span class='admin-badge'>Preparation</span>" if block_type == "prep" else ""))
            before = int(block.get("buffer_before_minutes") or 0)
            after = int(block.get("buffer_after_minutes") or 0)
            buffer_label = (
                f"<small class='block-buffer'>Reserved buffer: {before}m before · {after}m after</small>"
                if before or after else "")
            return (f"<li><div class='planner-block'><div class='planner-block-head'><div class='row-title'>"
                    f"{esc(block['title'])} <span class='admin-badge'>{esc(block['category'])}</span> "
                    f"{badges} "
                    f"<span class='admin-badge {esc(block['status'])}'>{esc(block['status'])}</span></div>"
                    f"<time>{esc(block['day'])} · {esc(iso(block['start']).strftime('%H:%M'))}–{esc(iso(block['end']).strftime('%H:%M'))}</time></div>"
                    f"<small>{esc(block['rationale'] or 'Deterministic schedule')}</small>"
                    f"{buffer_label}"
                    f"<div class='admin-actions'>{controls}</div></div></li>")
        plan_list = "".join(block_row(item) for item in plan) or "<li class='empty'>No plan yet. Add tasks or generate a weekly plan.</li>"
        def unscheduled_row(item):
            level = item.get("priority_level") or _priority_level(item.get("priority", 3))
            scheduled = int(item.get("scheduled_minutes", 0))
            total = int(item.get("duration_mins", 0))
            if level == "low" and scheduled == 0:
                status = "Skipped"
            elif scheduled:
                status = "Partially scheduled"
            else:
                status = "Unscheduled"
            label = f"{level.title()} priority · {status}"
            if scheduled:
                label += f" · {scheduled}/{total} min scheduled"
            return (f"<li><div class='simple-row'><span class='row-badge amber'>!</span>"
                    f"<div class='row-body'><div class='row-title'>{esc(item['title'])} "
                    f"<span class='admin-badge'>{esc(label)}</span></div>"
                    f"<small>{esc(item.get('reason', 'No valid slot was available.'))}</small></div></div></li>")
        run_status = ""
        if planner_run:
            requested = planner_run["requested_mode"]
            effective = planner_run["effective_mode"]
            if requested == effective == "ai":
                mode_label = "AI-assisted plan"
            elif requested == effective == "code":
                mode_label = "Deterministic code plan"
            else:
                mode_label = "AI requested · deterministic code fallback"
            run_status = (
                f"<div class='planner-run-summary'><strong>{mode_label}</strong>"
                f"<small>Generated {esc(planner_run['generated_at'])}</small></div>")
            if planner_run.get("warning"):
                run_status += (
                    f"<div class='planner-warning' role='alert'>{esc(planner_run['warning'])}</div>")
            if planner_run.get("ai_rationale"):
                run_status += (
                    f"<p class='row-meta'>AI prioritization: {esc(planner_run['ai_rationale'])}</p>")
            if planner_run["unplanned"]:
                unscheduled = "".join(
                    unscheduled_row(item) for item in planner_run["unplanned"])
                run_status += (
                    "<div class='planner-unscheduled'><h3>Skipped / Unscheduled</h3>"
                    f"<ul class='list'>{unscheduled}</ul></div>")
        def duration_label(minutes):
            hours, remaining = divmod(minutes, 60)
            return f"{hours}h {remaining:02d}m"
        daily_health = "".join(
            f"<div class='mini-stat'><span>{(today + dt.timedelta(days=offset)).strftime('%a %d %b')}</span>"
            f"<strong>{duration_label(health['deep_work_minutes'].get((today + dt.timedelta(days=offset)).isoformat(), 0))} / "
            f"{duration_label(health['deep_work_cap_minutes'])}</strong></div>"
            for offset in range(7))
        def health_warning(item, index):
            details = health.get("warning_details", {}).get(item, "")
            if not details:
                return f"<li>{esc(item)}</li>"
            tooltip_id = f"health-warning-tooltip-{index}"
            return (f"<li class='health-warning' tabindex='0' aria-describedby='{tooltip_id}'>"
                    f"{esc(item)}<span class='health-tooltip' id='{tooltip_id}' role='tooltip'>"
                    f"{esc(details)}</span></li>")
        health_html = (
            f"<div class='mini-stat'><span>Exercise sessions</span><strong>{health['exercise_sessions']} / {health['exercise_target']}</strong></div>"
            f"<div class='mini-stat'><span>Skipped exercise blocks</span><strong>{health['skipped_exercise_blocks']}</strong></div>"
            f"<div class='mini-stat'><span>Overloaded days</span><strong>{len(health['overloaded_days'])}</strong></div>"
            f"<div class='mini-stat'><span>Work blocks after deadline</span><strong>{health['work_after_deadline']}</strong></div>"
            f"<div class='mini-stat'><span>Deadline-buffer violations</span><strong>{health['deadline_buffer_violations']}</strong></div>"
            f"<div class='mini-stat'><span>Calendar conflicts</span><strong>{health['calendar_conflicts']}</strong></div>"
            f"<div class='mini-stat'><span>Open unscheduled tasks</span><strong>{health['unscheduled_tasks']}</strong></div>"
            f"{daily_health}"
            + (f"<ul class='health-list'>" + "".join(
                health_warning(item, index) for index, item in enumerate(health["warnings"])) + "</ul>"
               if health["warnings"] else "<p class='row-meta'>No detected conflicts. Proposed blocks still need your approval.</p>"))
        settings_form = (
            f"<form class='admin-form' method='post' action='/planner-settings'><input type='hidden' name='csrf' value='{CSRF}'>"
            "<input type='hidden' name='page' value='/life-admin'>"
            f"<div class='field-row'><label>Sleep starts<input type='time' name='sleep_start' required value='{esc(settings.get('sleep_start', '23:30'), quote=True)}'></label>"
            f"<label>Sleep ends<input type='time' name='sleep_end' required value='{esc(settings.get('sleep_end', '07:30'), quote=True)}'></label></div>"
            f"<label>Deep-work cap (hours/day)<input type='number' name='max_deep_work_hours_per_day' min='0.5' max='12' step='0.5' required value='{settings.get('max_deep_work_hours_per_day', 4.0)}'></label>"
            f"<div class='field-row'><label>Exercise sessions/week<input type='number' name='exercise_sessions_per_week' min='0' max='7' required value='{settings.get('exercise_sessions_per_week', 3)}'></label>"
            f"<label>Exercise length (minutes)<input type='number' name='exercise_duration_mins' min='15' max='180' required value='{settings.get('exercise_duration_mins', 45)}'></label></div>"
            f"<label>Deadline buffer (hours)<input type='number' name='deadline_buffer_hours' min='0' max='72' required value='{settings.get('deadline_buffer_hours', 12)}'></label>"
            f"<label class='check-row'><input type='hidden' name='planner_use_ai' value='false'><input type='checkbox' name='planner_use_ai' value='true'{' checked' if settings.get('planner_use_ai', True) else ''}> Use AI planner when an API key is configured</label>"
            f"<label class='check-row'><input type='hidden' name='life_admin_use_ai' value='false'><input type='checkbox' name='life_admin_use_ai' value='true'{' checked' if settings.get('life_admin_use_ai', False) else ''}> Allow AI extraction of ambiguous notices</label>"
            "<p class='upload-hint'>When enabled, planner task details and free-time slots go to OpenAI. AI extraction is separate and sends source text only when opted in. Both can be disabled.</p>"
            "<button class='button' type='submit'>Save planner settings</button></form>")
        def task_schedule_form(action, item=None):
            item = item or {}
            task_id = item.get("id")
            quick_add = task_id is None
            disabled = " disabled" if quick_add else ""
            def value(key, default=""):
                return esc(str(item.get(key, default) if item.get(key) is not None else default), quote=True)
            def datetime_value(key):
                raw = item.get(key)
                return iso(raw).strftime("%Y-%m-%dT%H:%M") if raw else ""
            mode = item.get("scheduling_mode", "beforehand")
            modes = "".join(
                f"<option value='{candidate}'{' selected' if mode == candidate else ''}>"
                f"{candidate.replace('_', ' ').title()}</option>"
                for candidate in SCHEDULING_MODES)
            category = item.get("category", "study")
            categories = "".join(
                f"<option value='{candidate}'{' selected' if category == candidate else ''}>"
                f"{candidate.title()}</option>"
                for candidate in ("study", "work", "exercise"))
            day_options = "".join(
                f"<option value='{index}'{' selected' if str(index) in item.get('allowed_days', []) else ''}>{name}</option>"
                for index, name in enumerate(DAY_NAMES))
            blocked_options = "".join(
                f"<option value='{index}'{' selected' if str(index) in item.get('blocked_days', []) else ''}>{name}</option>"
                for index, name in enumerate(DAY_NAMES))
            dependencies = "".join(
                f"<option value='{esc(other['id'], quote=True)}'"
                f"{' selected' if other['id'] in item.get('depends_on', []) else ''}>"
                f"{esc(other['title'])}</option>"
                for other in tasks if other["id"] != task_id)
            hidden_id = (
                f"<input type='hidden' name='id' value='{esc(task_id, quote=True)}'>"
                if task_id else "")
            basic_fields = (
                f"<label>Task title<input name='title' maxlength='160' required value='{value('title')}'></label>"
                f"<div class='field-row'><label>Category<select name='category'>{categories}</select></label>"
                f"<label>Duration (minutes)<input type='number' name='duration_mins' min='15' max='480' value='{value('duration_mins', 60)}' required></label></div>"
                f"<div class='field-row'><label>Deadline<input type='date' name='deadline' value='{value('deadline')}'></label>"
                f"<label>Priority (1–2 low · 3 medium · 4–5 high)<input type='number' name='priority' min='1' max='5' value='{value('priority', 3)}'></label></div>"
                f"<label>{'Schedule mode' if quick_add else 'Scheduling mode'}<select name='scheduling_mode'>{modes}</select></label>")
            advanced_fields = (
                f"<div class='field-row'><label>Earliest start<input type='datetime-local' name='earliest_start' value='{esc(datetime_value('earliest_start'), quote=True)}'{disabled}></label>"
                f"<label>Latest start<input type='datetime-local' name='latest_start' value='{esc(datetime_value('latest_start'), quote=True)}'{disabled}></label></div>"
                f"<label>Fixed start (on-the-dot / prep-and-fixed)<input type='datetime-local' name='fixed_start' value='{esc(datetime_value('fixed_start'), quote=True)}'{disabled}></label>"
                f"<div class='field-row'><label>Target lead before deadline (days)<input type='number' name='min_lead_days' min='0' max='365' value='{value('min_lead_days', 2)}'{disabled}></label>"
                f"<label>Preferred time<select name='preferred_time_of_day'{disabled}><option value=''>Any time</option>"
                + "".join(
                    f"<option value='{candidate}'{' selected' if item.get('preferred_time_of_day') == candidate else ''}>"
                    f"{candidate.title()}</option>" for candidate in TIME_OF_DAY_WINDOWS)
                + "</select></label></div>"
                + f"<div class='field-row'><label>Preparation (minutes)<input type='number' name='prep_minutes' min='0' max='480' value='{value('prep_minutes', 30)}'{disabled}></label>"
                f"<label>Prepare this many days before fixed start<input type='number' name='prep_days_before' min='0' max='30' value='{value('prep_days_before', 1)}'{disabled}></label></div>"
                f"<div class='field-row'><label>Buffer before (minutes)<input type='number' name='buffer_before_minutes' min='0' max='720' value='{value('buffer_before_minutes', 0)}'{disabled}></label>"
                f"<label>Buffer after (minutes)<input type='number' name='buffer_after_minutes' min='0' max='720' value='{value('buffer_after_minutes', 0)}'{disabled}></label></div>"
                f"<div class='field-row'><label>Maximum chunk (minutes)<input type='number' name='max_chunk_minutes' min='15' max='480' value='{value('max_chunk_minutes')}'{disabled}></label>"
                f"<label>Minimum chunk (minutes)<input type='number' name='min_chunk_minutes' min='15' max='480' value='{value('min_chunk_minutes')}'{disabled}></label></div>"
                "<details><summary>Day restrictions and prerequisites</summary>"
                f"<div class='field-row'><label>Allowed weekdays (empty means any)<select name='allowed_days' multiple size='4'{disabled}>{day_options}</select></label>"
                f"<label>Blocked weekdays<select name='blocked_days' multiple size='4'{disabled}>{blocked_options}</select></label></div>"
                f"<label>Depends on<select name='depends_on' multiple size='4'{disabled}>{dependencies}</select></label></details>")
            advanced_section = (
                f"<details class='quick-add-advanced'><summary>Advanced</summary>{advanced_fields}</details>"
                if quick_add else advanced_fields)
            form_class = "admin-form quick-add-form" if quick_add else "admin-form"
            return (
                f"<form class='{form_class}' method='post' action='{action}'>"
                f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='/life-admin'>{hidden_id}"
                f"{basic_fields}{advanced_section}"
                f"<button class='button' type='submit'>{'Save task changes' if task_id else 'Add task'}</button></form>")
        task_form = task_schedule_form("/add-task")
        def open_task_row(item):
            cancel_form = (
                "<form method='post' action='/task-action'><input type='hidden' name='csrf' value='" + CSRF + "'>"
                "<input type='hidden' name='page' value='/life-admin'>"
                f"<input type='hidden' name='id' value='{esc(item['id'], quote=True)}'>"
                f"<button name='action' value='cancel' aria-label='Cancel task {esc(item['title'], quote=True)}'>Cancel</button></form>")
            mode = item.get("scheduling_mode", "asap").replace("_", " ")
            extra = []
            if item.get("min_lead_days"):
                extra.append(f"{item['min_lead_days']}d advance")
            if item.get("prep_minutes"):
                extra.append(f"{item['prep_minutes']}m prep")
            if item.get("buffer_before_minutes") or item.get("buffer_after_minutes"):
                extra.append(
                    f"buffer {item.get('buffer_before_minutes', 0)}m before / "
                    f"{item.get('buffer_after_minutes', 0)}m after")
            if item.get("max_chunk_minutes"):
                extra.append(f"chunks ≤{item['max_chunk_minutes']}m")
            schedule_meta = " · ".join([mode] + extra)
            edit_form = (
                f"<details class='task-edit'><summary>Edit scheduling details</summary>"
                f"{task_schedule_form('/edit-task', item)}</details>")
            return (f"<li><div class='simple-row'><span class='row-badge'>◷</span><div class='row-body'>"
                    f"<div class='row-title'>{esc(item['title'])}</div>"
                    f"<small>{esc(item['category'])} · {item['duration_mins']} min"
                    f"{' · due ' + esc(item['deadline']) if item['deadline'] else ''} · priority {item['priority']} ({_priority_level(item['priority'])})</small>"
                    f"<small class='row-meta'>{esc(schedule_meta)}</small>{edit_form}"
                    f"<div class='admin-actions'>{cancel_form}</div></div></div></li>")
        open_task_rows = "".join(open_task_row(item) for item in tasks) or "<li class='empty'>No open manual tasks.</li>"
        admin_entries = brief.get("admin_entries", [])
        ambiguous_count = sum(item.get("classification") == "ambiguous" for item in admin_entries)
        ambiguous_ai_recheck = any(
            item.get("classification") == "ambiguous" and item.get("method") != "human"
            for item in admin_entries)
        code_checked = any(item.get("method") == "code" for item in admin_entries)
        def recheck_form(scope, label):
            return (
                "<form method='post' action='/recheck-mail-ai'><input type='hidden' name='csrf' value='" + CSRF + "'>"
                f"<input type='hidden' name='page' value='/life-admin'><input type='hidden' name='scope' value='{scope}'>"
                f"<button class='button' type='submit'>{label}</button></form>")
        recheck_actions = ""
        if ambiguous_ai_recheck:
            recheck_actions += recheck_form("ambiguous", "Recheck ambiguous by AI")
        if code_checked:
            recheck_actions += recheck_form("code", "Recheck code-checked by AI")
        recheck_actions += recheck_form("all", "Recheck all by AI")
        ambiguity_warning = (
            f"<div class='ambiguous-warning' role='alert'><strong>Ambiguous emails need attention.</strong> "
            f"{ambiguous_count} item(s) are classified as ambiguous.</div>"
            if ambiguous_count else "")
        content = banner("Life admin, made actionable", "Review the original notice, then plan the week around sleep, events, and deadlines.", "☼")
        content += "<div class='page-layout'><div class='page-stack'>"
        content += section("Admin reminders", "Email subject and body only · verification status and actionable reminders", f"{len(admin_entries)} emails", ambiguity_warning + f"<div class='admin-actions recheck-actions'>{recheck_actions}</div>" + reminder_filters + reminder_list)
        content += section("Weekly time plan", "Proposals use the next seven days; accept before treating them as commitments.", f"{len(plan)} blocks",
                           "<div class='admin-actions'><div class='planner-generate-actions'>"
                           "<form method='post' action='/replan'><input type='hidden' name='csrf' value='" + CSRF + "'><input type='hidden' name='page' value='/life-admin'><input type='hidden' name='mode' value='ai'><button class='button button-primary' type='submit'>Plan with AI</button></form>"
                           "<form method='post' action='/replan'><input type='hidden' name='csrf' value='" + CSRF + "'><input type='hidden' name='page' value='/life-admin'><input type='hidden' name='mode' value='code'><button class='button button-compact' type='submit'>Plan with Code</button></form></div>"
                           "<form method='post' action='/plan-accept-all'><input type='hidden' name='csrf' value='" + CSRF + "'><input type='hidden' name='page' value='/life-admin'><button class='button' type='submit'>Accept all proposals</button></form></div>"
                           + run_status + f"<ul class='list'>{plan_list}</ul>")
        content += "</div><div class='page-stack'>"
        content += section("Constraint health", "Live checks for saved weekly blocks", "HEALTH", health_html)
        content += section("Quick add task", "Study, work, or exercise", "TASK", task_form + f"<ul class='list'>{open_task_rows}</ul>")
        content += section("Planner limits & AI", "Settings are stored locally", "SETTINGS", settings_form)
        content += section("Overlapping dates", "Deadlines on calendar event days", f"{len(brief['clashes'])} overlaps", f"<ul class='list'>{clashes}</ul>")
        content += note("Human review", "Daybook only suggests reminders and schedule blocks. It does not pay bills, book appointments, send mail, or modify calendars.")
        content += "</div></div>" + qq_dialog()

    if page == "/" and notice.startswith(("Pet failed:", "Pet:")):
        notice = ""
    notice_class = "notice error" if notice.startswith(("Action failed:", "Tarot draw failed:", "Card question failed:")) else "notice"
    top_date = "" if page == "/" else f"<span class='date-chip'>{esc(display_date)}</span>"
    page_script = CLOCK_SCRIPT + PET_SCRIPT if page == "/" else TAROT_SCRIPT if page == "/calendar" else ""
    heading_html = esc(title)
    folio = f"{list(PAGES).index(page) + 1:02d} / {len(PAGES):02d}"
    return f"""<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><meta name='theme-color' content='#315d57'><title>{esc(page_name)} · Daybook</title><style>{STYLE}</style></head><body>
<div class='app'><aside class='sidebar' aria-label='Notebook bookmarks'><div class='bookmark-nav'><p class='nav-label'>BOOKMARKS</p><nav class='nav' aria-label='Notebook pages'>{nav}</nav></div></aside>
<main class='main'><header class='topbar'><a class='brand' href='/'><span class='brand-mark' aria-hidden='true'>✎</span><span class='brand-name'>day<span class='brand-accent'>book</span></span></a><div class='breadcrumb'><span class='folio'>PAGE {folio}</span><span aria-hidden='true'>·</span><strong>{esc(page_name)}</strong></div><div class='top-actions'>{top_date}<span class='avatar' aria-label='User {name}'>{name[:1].upper()}</span></div></header>
<div class='intro'><div><div class='eyebrow'>{eyebrow}</div><h1>{heading_html}</h1><p>{subtitle}</p></div><div class='button-row'>{actions}</div></div>
<p class='{notice_class}' role='status' aria-live='polite'>{esc(notice)}</p>{content}
<footer class='footer'><span>Daybook · Your notes for today</span><span>Daybook reads calendar and mail · Check dates against their source</span></footer></main></div>{page_script}</body></html>"""


def mail_table():
    con = db()
    rows = con.execute("select * from mail order by received desc limit 30").fetchall()
    con.close()
    items = []
    for row in rows:
        analysis = mail_analysis(row)
        details = [row["sender"], analysis["category"]]
        if analysis["dates"]:
            dates = ", ".join(date.isoformat() for date in analysis["dates"])
            details.append(f"Deadline: {dates}")
        elif analysis["uncertain"]:
            details.append("Date needs review")
        metadata = html.escape(" · ".join(details))
        items.append(
            "<li class='simple-row'><span class='row-badge'>✉</span><span class='row-body'>"
            f"<span class='row-title'>{html.escape(row['subject'])}</span><small>{metadata}</small></span></li>"
        )
    return "<ul class='list'>" + ("".join(items) or "<li class='empty'>No mail imported yet.</li>") + "</ul>"


def serve(port):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, code, body):
            raw=body.encode(); self.send_response(code); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(raw))); self.send_header("Cache-Control","no-store"); self.end_headers(); self.wfile.write(raw)
        def redirect_with_notice(self, page, note, month=None, day=None, shelf=None, preview=False):
            token = secrets.token_urlsafe(12)
            with FLASH_LOCK:
                if len(FLASH) >= 64: FLASH.clear()
                FLASH[token] = (page, note)
            self.send_response(303)
            query = {"notice": token}
            if preview and page == "/": query["preview"] = "1"
            if page == "/learning" and shelf: query["shelf"] = shelf
            if page == "/calendar" and month:
                query["month"] = month
                if day: query["day"] = day
            fragment = "#pet" if page == "/" and note.startswith(("Pet failed:", "Pet:")) else ""
            self.send_header("Location", page + "?" + urllib.parse.urlencode(query) + fragment)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            page = url.path
            if handle_host_get(self, ROOT, render):
                return
            if page not in PAGES: return self.respond(404,"Not found")
            token = urllib.parse.parse_qs(url.query).get("notice", [""])[0]
            with FLASH_LOCK: saved = FLASH.pop(token, None) if token else None
            notice = saved[1] if saved and saved[0] == page else ""
            query = urllib.parse.parse_qs(url.query)
            self.respond(200,render(build_brief(), notice, page,
                                    query.get("month", [None])[0], query.get("day", [None])[0],
                                    query.get("shelf", ["1"])[0], query.get("preview", [""])[0] == "1"))
        def do_POST(self):
            if handle_host_post(self, ROOT, CSRF):
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length > 10000: return self.respond(413,"Too large")
            form=urllib.parse.parse_qs(self.rfile.read(length).decode())
            if form.get("csrf", [""])[0] != CSRF: return self.respond(403,"Invalid request token")
            page = form.get("page", ["/"])[0]
            if page not in PAGES: page = "/"
            path = urllib.parse.urlsplit(self.path).path
            try:
                if self.path == "/sync-qq-mail":
                    note = sync_qq_mail(form.get("email", [""])[0], form.get("authorization_code", [""])[0])
                elif self.path.startswith("/learning/") and page == "/learning":
                    import learning_radar
                    note = learning_radar.action(self.path, form, db, config(), load_openai_key, openai_text)
                elif self.path == "/refresh":
                    result=fetch_feeds(); note=f"Feeds checked: {result['items_seen']} items; {len(result['feed_errors'])} source errors"
                elif path in ("/update", "/sync-calendar"):
                    requested_month = form.get("month", [None])[-1] if page == "/calendar" else None
                    note = sync_apple_calendar(requested_month)
                    replanned = replan_calendar_conflicts()
                    if replanned:
                        note += f" · Replanned after {replanned['slipped']} accepted block(s) conflicted with calendar events."
                elif path == "/sync-gmail": note=sync_gmail()
                elif path == "/reminder-action":
                    if page != "/life-admin": return self.respond(400, "Reminder actions belong to Life admin")
                    action = form.get("action", [""])[-1]
                    action = "snooze_3d" if action == "snooze" else action
                    set_reminder_state(form.get("id", [""])[-1], action)
                    note = "Reminder updated."
                elif path == "/edit-admin-reminder":
                    if page != "/life-admin": return self.respond(400, "Reminder editing belongs to Life admin")
                    save_admin_manual_edit(
                        form.get("mail_id", [""])[-1],
                        form.get("title", [""])[-1],
                        form.get("email_type", [""])[-1],
                        form.get("due_date", [""])[-1],
                        form.get("amount", [""])[-1],
                        form.get("notes", [""])[-1],
                        form.get("status", ["open"])[-1],
                        form.get("snoozed_until", [""])[-1],
                        form.get("item_id", [""])[-1],
                        form.get("duration_mins", ["0"])[-1],
                    )
                    note = "Reminder saved; the human edit now takes precedence over code and AI checks."
                elif path in ("/recheck-mail-ai", "/extract-life-admin"):
                    if page != "/life-admin": return self.respond(400, "AI email checks belong to Life admin")
                    scope = "ambiguous" if path == "/extract-life-admin" else form.get("scope", [""])[-1]
                    note = recheck_admin_mail_with_ai(scope)
                elif path == "/planner-settings":
                    if page != "/life-admin": return self.respond(400, "Planner settings belong to Life admin")
                    settings = {key: values[-1] for key, values in form.items()}
                    save_planner_settings(settings)
                    note = "Planner settings saved locally."
                elif path == "/add-task":
                    if page != "/life-admin": return self.respond(400, "Task intake belongs to Life admin")
                    add_task(
                        form.get("title", [""])[-1], form.get("category", [""])[-1],
                        form.get("duration_mins", [""])[-1], form.get("deadline", [""])[-1],
                        form.get("priority", ["3"])[-1],
                        scheduling_mode=form.get("scheduling_mode", ["beforehand"])[-1],
                        earliest_start=form.get("earliest_start", [""])[-1],
                        latest_start=form.get("latest_start", [""])[-1],
                        fixed_start=form.get("fixed_start", [""])[-1],
                        min_lead_days=form.get("min_lead_days", ["2"])[-1],
                        prep_minutes=form.get("prep_minutes", ["0"])[-1],
                        prep_days_before=form.get("prep_days_before", ["1"])[-1],
                        buffer_before_minutes=form.get("buffer_before_minutes", ["0"])[-1],
                        buffer_after_minutes=form.get("buffer_after_minutes", ["0"])[-1],
                        max_chunk_minutes=form.get("max_chunk_minutes", [""])[-1],
                        min_chunk_minutes=form.get("min_chunk_minutes", [""])[-1],
                        preferred_time_of_day=form.get("preferred_time_of_day", [""])[-1],
                        allowed_days=form.get("allowed_days", []),
                        blocked_days=form.get("blocked_days", []),
                        depends_on=form.get("depends_on", []))
                    note = "Task added."
                elif path == "/edit-task":
                    if page != "/life-admin": return self.respond(400, "Task editing belongs to Life admin")
                    edit_task(
                        form.get("id", [""])[-1], form.get("title", [""])[-1],
                        form.get("category", [""])[-1], form.get("duration_mins", [""])[-1],
                        form.get("deadline", [""])[-1], form.get("priority", ["3"])[-1],
                        scheduling_mode=form.get("scheduling_mode", ["beforehand"])[-1],
                        earliest_start=form.get("earliest_start", [""])[-1],
                        latest_start=form.get("latest_start", [""])[-1],
                        fixed_start=form.get("fixed_start", [""])[-1],
                        min_lead_days=form.get("min_lead_days", ["2"])[-1],
                        prep_minutes=form.get("prep_minutes", ["0"])[-1],
                        prep_days_before=form.get("prep_days_before", ["1"])[-1],
                        buffer_before_minutes=form.get("buffer_before_minutes", ["0"])[-1],
                        buffer_after_minutes=form.get("buffer_after_minutes", ["0"])[-1],
                        max_chunk_minutes=form.get("max_chunk_minutes", [""])[-1],
                        min_chunk_minutes=form.get("min_chunk_minutes", [""])[-1],
                        preferred_time_of_day=form.get("preferred_time_of_day", [""])[-1],
                        allowed_days=form.get("allowed_days", []),
                        blocked_days=form.get("blocked_days", []),
                        depends_on=form.get("depends_on", []))
                    note = "Task and scheduling constraints updated; generate the plan again."
                elif path == "/task-action":
                    if page != "/life-admin": return self.respond(400, "Task actions belong to Life admin")
                    if form.get("action", [""])[-1] != "cancel":
                        raise ValueError("Invalid task action.")
                    removed_blocks = cancel_task(form.get("id", [""])[-1])
                    note = "Task cancelled."
                    if removed_blocks:
                        note += f" Removed {removed_blocks} active plan block(s)."
                elif path == "/replan":
                    if page != "/life-admin": return self.respond(400, "Planning belongs to Life admin")
                    requested_mode = form.get("mode", ["ai"])[-1]
                    result = build_time_plan(mode=requested_mode)
                    mode_label = (
                        "AI-assisted" if result["effective_mode"] == "ai"
                        else "deterministic code")
                    note = f"Generated {len(result['blocks'])} proposed blocks with the {mode_label} planner."
                    if result["warning"]:
                        note += " " + result["warning"]
                    if result.get("ai_rationale"):
                        note += " AI prioritization: " + result["ai_rationale"][:240]
                    if result["unplanned"]:
                        note += " Could not fully schedule: " + "; ".join(
                            f"{item['title']} — {item.get('reason', 'review its constraints')}"
                            for item in result["unplanned"][:3]) + "."
                elif path == "/plan-action":
                    if page != "/life-admin": return self.respond(400, "Plan actions belong to Life admin")
                    action = form.get("action", [""])[-1]
                    update_plan_block(form.get("id", [""])[-1], action)
                    note = {"accept": "Plan block accepted.", "done": "Plan block marked done.", "slipped": "Block marked slipped."}[action]
                    if action == "slipped":
                        active_run = planner_run_for()
                        result = build_time_plan(
                            mode=active_run["requested_mode"] if active_run else None)
                        note += f" Generated {len(result['blocks'])} replacement proposal(s)."
                        if result["warning"]:
                            note += " " + result["warning"]
                        if result.get("ai_rationale"):
                            note += " AI prioritization: " + result["ai_rationale"][:240]
                        if result["unplanned"]:
                            note += " Could not fully schedule: " + "; ".join(
                                f"{item['title']} — {item.get('reason', 'review its constraints')}"
                                for item in result["unplanned"][:3]) + "."
                elif path == "/plan-accept-all":
                    if page != "/life-admin": return self.respond(400, "Plan actions belong to Life admin")
                    count = accept_proposed_blocks(now().date())
                    note = f"Accepted {count} proposed blocks."
                elif path == "/draw-tarot":
                    if page != "/calendar": return self.respond(400, "Tarot draw belongs to Calendar")
                    draw_daily_tarot()
                    note = "Your tarot card is ready."
                elif path == "/ask-card":
                    if page != "/calendar": return self.respond(400, "Card questions belong to Calendar")
                    ask_current_card(form.get("question", [""])[0])
                    note = "The card has answered."
                elif self.path == "/adopt-pet":
                    if page != "/": return self.respond(400, "Invalid pet page")
                    note = "Pet: " + adopt_pet(form.get("species", [""])[0], form.get("name", [""])[0])
                elif self.path == "/pet-chat":
                    if page != "/": return self.respond(400, "Invalid pet page")
                    note = "Pet: " + talk_to_pet(form.get("message", [""])[0])
                elif self.path == "/feedback":
                    con=db(); sid=form.get("id",[""])[0]; choice=form.get("choice",[""])[0]
                    if choice not in ("open","skip") or not con.execute("select 1 from stories where id=?",(sid,)).fetchone(): raise ValueError("Invalid feedback")
                    con.execute("insert or replace into feedback values(?,?,?)",(sid,choice,now().isoformat())); con.commit(); con.close(); note="Feedback saved"
                else: return self.respond(404,"Not found")
            except Exception as exc:
                note = (f"Tarot draw failed: {exc}" if self.path == "/draw-tarot" else
                        f"Card question failed: {exc}" if self.path == "/ask-card" else
                        f"Pet failed: {exc}" if self.path in ("/adopt-pet", "/pet-chat") else f"Action failed: {exc}")
            updated_brief = build_brief(
                use_ai=path in ("/update", "/sync-calendar"),
                use_ai_extract=path in ("/sync-qq-mail", "/sync-gmail")
            )
            self.redirect_with_notice(page, note,
                                      form.get("month", [None])[0] if page == "/calendar" else None,
                                      form.get("day", [None])[0] if page == "/calendar" else None,
                                      form.get("shelf", [None])[0],
                                      path == "/update" and page == "/" and
                                      not any(updated_brief[key] for key in ("events", "due", "news")))
        def log_message(self, fmt,*args): print(fmt%args)
    server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    try:
        reset_companion_session(clear_legacy=True)
    except Exception:
        server.server_close()
        raise
    print(f"Open http://127.0.0.1:{port}")
    try: server.serve_forever()
    except KeyboardInterrupt: pass


def scheduler():
    print("Scheduler running. Keep this process open for local daily generation.")
    while True:
        stamp=now(); target=config()["brief_time"]
        con=db(); exists=con.execute("select 1 from briefs where day=?",(stamp.date().isoformat(),)).fetchone(); con.close()
        if stamp.strftime("%H:%M") >= target and not exists:
            try:
                if sys.platform == "darwin":
                    try: sync_apple_calendar()
                    except Exception as exc: print("Apple Calendar sync failed:", exc)
                if TOKEN.exists():
                    try: sync_gmail()
                    except Exception as exc: print("Gmail sync failed:", exc)
                if QQ_AUTH.exists():
                    try: sync_qq_mail(qq_connection().get("email", ""))
                    except Exception as exc: print("QQ Mail sync failed:", exc)
                fetch_feeds(); build_brief(use_ai=True); print("Generated",stamp.date())
            except Exception as exc: print("Brief generation failed:",exc)
        time.sleep(30)


def seed_demo():
    con=db(); d=now().date(); tz=ZoneInfo(config()["timezone"])
    if any(con.execute(f"select 1 from {table} where source!='demo' limit 1").fetchone()
           for table in ("events", "mail", "stories")):
        con.close()
        raise RuntimeError("Demo data cannot be mixed with real data. Use a fresh data directory for the demo.")
    for i,(title,hour) in enumerate((("AI seminar",10),("Project meeting",15))):
        start=dt.datetime.combine(d,dt.time(hour),tz)
        con.execute("insert or replace into events values(?,?,?,?,?)",(f"demo-event-{i}",title,start.isoformat(),(start+dt.timedelta(hours=1)).isoformat(),"demo"))
    for i,(subject,body) in enumerate((("Capstone report deadline",f"Submit the final report by {(d+dt.timedelta(days=3)).isoformat()}."),("Insurance renewal",f"Renew the policy by {(d+dt.timedelta(days=6)).isoformat()}."),("Please confirm meeting", "Could you reply to confirm the agenda?"))):
        con.execute("insert or replace into mail values(?,?,?,?,?,?)",(f"demo-mail-{i}","demo@example.org",subject,body,now().isoformat(),"demo"))
    for i,(title,kind) in enumerate((("New agent evaluation benchmark","news"),("A paper on reliable AI agents","paper"))):
        con.execute("insert or replace into stories values(?,?,?,?,?,?,?)",(f"demo-story-{i}",title,"https://arxiv.org/","2026-12-04","demo","Demo data; replace with live feeds",kind))
    con.commit(); con.close(); print("Demo data loaded")


def main():
    parser=argparse.ArgumentParser(); sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("connect-gmail"); sub.add_parser("sync-gmail"); sub.add_parser("sync-apple-calendar"); sub.add_parser("refresh"); sub.add_parser("daily-brief"); sub.add_parser("seed-demo")
    b=sub.add_parser("brief"); b.add_argument("--ai", action="store_true", help="Generate a grounded AI priority when OPENAI_API_KEY is configured")
    b.add_argument("--ai-extract", action="store_true", help="Use optional grounded life-admin extraction when enabled in config")
    s=sub.add_parser("serve"); s.add_argument("--port",type=int,default=8765)
    p=sub.add_parser("import-ics"); p.add_argument("path")
    p=sub.add_parser("import-eml"); p.add_argument("path")
    p=sub.add_parser("draft-email"); p.add_argument("mail_id")
    args=parser.parse_args()
    if args.command in ("serve", "daily-brief", "brief", "draft-email", "sync-apple-calendar"):
        load_openai_key()
    if args.command=="connect-gmail": connect_gmail()
    elif args.command=="sync-gmail": print(sync_gmail())
    elif args.command=="sync-apple-calendar": print(sync_apple_calendar())
    elif args.command=="refresh": print(fetch_feeds())
    elif args.command=="brief":
        if args.ai_extract and not config().get("life_admin_use_ai"):
            parser.error("--ai-extract requires life_admin_use_ai=true in data/config.json")
        if args.ai_extract and not os.environ.get("OPENAI_API_KEY"):
            parser.error("--ai-extract requires an OpenAI API key in API.txt or OPENAI_API_KEY")
        print(json.dumps(build_brief(use_ai=args.ai, use_ai_extract=args.ai_extract),ensure_ascii=False,indent=2))
    elif args.command=="daily-brief": scheduler()
    elif args.command=="serve": serve(args.port)
    elif args.command=="seed-demo": seed_demo()
    elif args.command=="import-ics": print(import_ics(args.path),"events imported")
    elif args.command=="import-eml": print(import_eml(args.path),"messages imported")
    elif args.command=="draft-email":
        con=db(); msg=con.execute("select * from mail where id=? and source != 'PDF'",(args.mail_id,)).fetchone(); con.close()
        if not msg: parser.error("Mail ID not found")
        print(suggest_reply(msg["subject"],msg["body"]))


if __name__=="__main__": main()
