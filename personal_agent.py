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
import imaplib
import io
import json
import os
import re
import secrets
import ssl
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.error
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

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
TAROT_LOCK = threading.Lock()
PET_LOCK = threading.Lock()
PET_TYPES = {"cat": ("Cat", "curious and cozy"), "fox": ("Fox", "playful and clever"), "bunny": ("Bunny", "gentle and bright")}
SCOPES = "https://www.googleapis.com/auth/gmail.readonly"
DATE_RE = re.compile(r"\b(20\d{2}[-/](?:0?[1-9]|1[0-2])[-/](?:[0-2]?\d|3[01]))\b")
KEYWORDS = (
    "deadline", "due", "submit", "payment", "renew", "expiry", "expire", "appointment",
    "invoice", "statement", "auto-debit", "giro", "booking confirmed", "clinic", "consultation",
    "interview", "reservation", "截止", "到期", "缴费", "提交", "账单", "还款", "预约", "门诊",
)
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
    create table if not exists pdf_imports(mail_id text primary key,filename text not null,page_count integer not null,scan_required integer not null check(scan_required in (0,1)));
    create table if not exists stories(id text primary key,title text,url text,published text,source text,summary text,kind text);
    create table if not exists feedback(id text primary key,choice text,at text);
    create table if not exists briefs(day text primary key,body text,created text);
    create table if not exists proposals(id text primary key,kind text,payload text,status text);
    create table if not exists reminder_states(reminder_id text primary key,status text not null check(status in ('open','done','snoozed')),snoozed_until text,updated_at text not null);
    create table if not exists reminder_extractions(mail_id text primary key,source_hash text not null,category text not null,title text not null,due_date text,amount text,confidence real,evidence_quote text,updated_at text not null);
    create table if not exists tasks(id text primary key,title text not null,category text not null,duration_mins integer not null,deadline text,priority integer not null default 3,status text not null default 'open');
    create table if not exists plan_blocks(id text primary key,day text not null,start text not null,end text not null,category text not null,title text not null,source_ref text,rationale text,status text not null default 'proposed');
    create table if not exists tarot_readings(day text primary key,card_id text not null,reading text not null,created text not null);
    create table if not exists pet(id integer primary key check(id=1),species text not null,name text not null,adopted_at text not null);
    create table if not exists pet_messages(id integer primary key autoincrement,role text not null,body text not null,created_at text not null);
    """)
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
    if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
        raw = payload["body"]["data"]
        return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode(errors="replace")
    return "\n".join(filter(None, (mail_body(p) for p in payload.get("parts", []))))


def sync_gmail():
    con = db(); nmail = 0
    pdf_attachments = []
    ids = google_get("gmail/v1/users/me/messages", {"maxResults": 100, "q": "newer_than:30d"}).get("messages", [])
    for item in ids:
        msg = google_get(f"gmail/v1/users/me/messages/{item['id']}", {"format": "full"})
        heads = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
        body = mail_body(msg.get("payload", {})) or msg.get("snippet", "")
        received = dt.datetime.fromtimestamp(int(msg["internalDate"])/1000, dt.timezone.utc).isoformat()
        con.execute("insert or replace into mail values(?,?,?,?,?,?)", (item["id"], heads.get("from", ""), heads.get("subject", ""), body[:20000], received, "Gmail")); nmail += 1
        for attachment in gmail_pdf_attachments(msg.get("payload", {})):
            check_gmail_pdf_size(attachment["size"], attachment["filename"])
            if attachment.get("data"):
                raw = base64.urlsafe_b64decode(attachment["data"] + "=" * (-len(attachment["data"]) % 4))
            else:
                if not attachment["attachment_id"]:
                    raise ValueError(f"Gmail returned no download data for PDF attachment {attachment['filename']!r}.")
                details = google_get(
                    f"gmail/v1/users/me/messages/{item['id']}/attachments/{attachment['attachment_id']}")
                check_gmail_pdf_size(details.get("size", 0), attachment["filename"])
                encoded = details.get("data", "")
                raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
            pdf_attachments.append((
                raw, attachment["filename"], heads.get("from", ""), received,
                f"gmail:{item['id']}:{attachment['attachment_id'] or attachment['filename']}",
            ))
    con.execute("delete from mail where source='demo'")
    con.commit(); con.close()
    for raw, filename, sender, received, source_ref in pdf_attachments:
        import_pdf_bytes(raw, filename, "Gmail", sender, received, source_ref)
    return f"Synced {nmail} recent emails (read-only)."


def gmail_pdf_attachments(payload):
    if not isinstance(payload, dict):
        return []
    attachments = []
    filename = payload.get("filename", "")
    if isinstance(filename, str) and filename.lower().endswith(".pdf"):
        body = payload.get("body", {})
        attachments.append({
            "filename": filename,
            "attachment_id": body.get("attachmentId", ""),
            "data": body.get("data", ""),
            "size": body.get("size", 0),
        })
    for part in payload.get("parts", []):
        attachments.extend(gmail_pdf_attachments(part))
    return attachments


def check_gmail_pdf_size(size, filename):
    try:
        size = int(size or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Gmail returned an invalid size for PDF attachment {filename!r}.") from exc
    if size < 0:
        raise ValueError(f"Gmail returned an invalid size for PDF attachment {filename!r}.")
    if size > 10_000_000:
        raise ValueError(f"Gmail PDF attachment {filename!r} exceeds the 10 MB import limit.")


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
    pdf_attachments = []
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
            for part in msg.iter_attachments():
                filename = part.get_filename() or ""
                if filename.lower().endswith(".pdf"):
                    pdf_attachments.append((
                        part.get_payload(decode=True) or b"", filename,
                        str(msg.get("From", ""))[:500], received.isoformat(),
                        f"qq:{mid}:{filename}",
                    ))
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
    for raw, filename, sender, received, source_ref in pdf_attachments:
        import_pdf_bytes(raw, filename, "QQ Mail", sender, received, source_ref)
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
    pdf_attachments = []
    for file in paths:
        msg = email.message_from_bytes(file.read_bytes(), policy=policy.default)
        body = msg.get_body(preferencelist=("plain",))
        content = body.get_content() if body else ""
        mid = msg.get("Message-ID") or hashlib.sha256(file.read_bytes()).hexdigest()
        con.execute("insert or replace into mail values(?,?,?,?,?,?)", (mid, str(msg.get("From", "")), str(msg.get("Subject", "")), content[:20000], str(msg.get("Date", now().isoformat())), "EML"))
        for part in msg.iter_attachments():
            filename = part.get_filename() or ""
            if filename.lower().endswith(".pdf"):
                pdf_attachments.append((
                    part.get_payload(decode=True) or b"", filename,
                    str(msg.get("From", "")), str(msg.get("Date", now().isoformat())),
                    f"eml:{mid}:{filename}",
                ))
    con.commit(); con.close()
    for raw, filename, sender, received, source_ref in pdf_attachments:
        import_pdf_bytes(raw, filename, "EML", sender, received, source_ref)
    return len(paths)


def import_pdf_bytes(content, filename, source="PDF", sender="", received=None, source_ref=""):
    if not filename.lower().endswith(".pdf"):
        raise ValueError("Choose a PDF file.")
    if not content or len(content) > 10_000_000:
        raise ValueError("PDF files must be between 1 byte and 10 MB.")
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:
        raise RuntimeError("PDF import requires pypdf. Install the project dependencies and retry.") from exc
    try:
        reader = PdfReader(io.BytesIO(content), strict=False)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs cannot be imported.")
        if len(reader.pages) > 100:
            raise ValueError("PDFs are limited to 100 pages.")
        extracted = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
    except (ValueError, OSError, PdfReadError) as exc:
        raise ValueError(f"Could not read PDF: {exc}") from exc
    scan_required = not extracted
    source_label = f"[PDF imported from {source}]\n"
    scan_label = "[scan_required: this PDF has no selectable text; manual review or OCR is required.]\n" if scan_required else ""
    body = source_label + scan_label + ("" if scan_required else extracted[:20000])
    digest = hashlib.sha256(content).hexdigest()
    mail_id = "pdf:" + hashlib.sha256(f"{source_ref}\0{digest}".encode()).hexdigest()
    con = db()
    try:
        with con:
            con.execute(
                "insert or replace into mail values(?,?,?,?,?,?)",
                (mail_id, sender or filename[:500], filename[:1000], body,
                 received or now().isoformat(), "PDF"))
            con.execute(
                "insert or replace into pdf_imports values(?,?,?,?)",
                (mail_id, filename[:1000], len(reader.pages), int(scan_required)))
    finally:
        con.close()
    return {"id": mail_id, "pages": len(reader.pages), "scan_required": scan_required, "filename": filename}


def import_pdf(path):
    file = Path(path)
    if not file.is_file():
        raise ValueError("PDF path must point to a file.")
    return import_pdf_bytes(file.read_bytes(), file.name, source_ref=str(file.resolve()))


def parse_notice_dates(text):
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
    dates = [item["date"] for item in date_matches]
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
}


def life_admin_category(row):
    text = row["subject"] + " " + row["body"]
    for category, pattern in ADMIN_PATTERNS:
        if pattern.search(text):
            return category
    return ""


def reminder_id(mail_id, due_date, category=""):
    raw = f"{mail_id}\0{due_date.isoformat()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def extract_admin_with_ai(row, analysis):
    """Resolve date/category ambiguity only to dates supported by quoted source text."""
    if not os.environ.get("OPENAI_API_KEY"):
        return None
    source = f"Subject: {row['subject']}\n{row['body'][:8000]}"
    schema = {
        "type": "object",
        "properties": {
            "category": {"type": "string", "enum": ["bill", "renewal", "appointment", "none"]},
            "title": {"type": "string"},
            "due_date": {"type": "string"},
            "amount": {"type": "string"},
            "confidence": {"type": "number"},
            "evidence_quote": {"type": "string"},
        },
        "required": ["category", "title", "due_date", "amount", "confidence", "evidence_quote"],
        "additionalProperties": False,
    }
    payload = {
        "model": os.environ.get("OPENAI_MODEL", "gpt-6.2-sol"),
        "instructions": (
            "Extract one actionable personal bill, renewal, or appointment from the supplied source. "
            "Use only explicit source text; do not infer relative dates or invent a date or amount. "
            "Choose due_date only from supplied candidate dates. Quote the exact evidence supporting "
            "the selected category and date. If the source is not an upcoming actionable notice, use "
            "category none and empty due_date, amount, and evidence_quote. Return schema-conforming JSON."
        ),
        "input": json.dumps({
            "source": source,
            "candidate_dates": [value.isoformat() for value in analysis["possible_dates"]],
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
    if not isinstance(result, dict):
        raise ValueError("Invalid life-admin extraction")
    category = result.get("category")
    title = result.get("title")
    due_date = result.get("due_date")
    evidence = result.get("evidence_quote")
    amount = result.get("amount")
    confidence = result.get("confidence")
    if category not in ("bill", "renewal", "appointment", "none"):
        raise ValueError("Invalid life-admin category")
    if category == "none":
        if title or due_date or amount or evidence:
            raise ValueError("Non-actionable extraction included reminder evidence")
        return {"category": "none"}
    try:
        chosen = dt.date.fromisoformat(due_date)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid extracted reminder date") from exc
    if chosen not in analysis["possible_dates"] or not isinstance(evidence, str) or not evidence or evidence not in source:
        raise ValueError("AI extraction was not grounded in the source")
    evidence_dates = {
        possible
        for item in parse_notice_dates(evidence)
        for possible in (item["date"], item["alternate_date"])
        if possible is not None
    }
    if chosen not in evidence_dates:
        raise ValueError("AI date is not present in its evidence quote")
    if (not isinstance(amount, str) or (amount and amount not in source)
            or isinstance(confidence, bool) or not isinstance(confidence, (int, float))
            or not 0 <= confidence <= 1):
        raise ValueError("Invalid life-admin extraction fields")
    if not isinstance(title, str) or not title.strip() or len(title) > 160:
        raise ValueError("Invalid extracted reminder title")
    return {
        "category": category,
        "title": title.strip(),
        "due_date": chosen,
        "amount": amount[:80],
        "confidence": float(confidence),
        "evidence_quote": evidence[:500],
        "date_ambiguous": chosen in analysis["ambiguous_dates"],
    }


def set_reminder_state(reminder_identifier, action, day=None):
    if action not in ("done", "reopen", "snooze_3d", "snooze_before_due"):
        raise ValueError("Invalid reminder action.")
    day = day or now().date()
    con = db()
    try:
        mails = [dict(row) for row in con.execute("select * from mail")]
        target = None
        for mail in mails:
            analysis = mail_analysis(mail)
            for candidate in analysis["possible_dates"]:
                if reminder_id(mail["id"], candidate) == reminder_identifier:
                    target = mail, candidate
                    break
            if target:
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


def add_task(title, category, duration_mins, deadline="", priority=3):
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
    task_id = secrets.token_hex(12)
    con = db()
    try:
        with con:
            con.execute(
                "insert into tasks(id,title,category,duration_mins,deadline,priority,status) values(?,?,?,?,?,?,'open')",
                (task_id, title, category, duration_mins, deadline or None, priority))
    finally:
        con.close()
    return task_id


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


def validate_and_repair_plan(proposed, tasks, free_slots, constraints):
    tasks_by_id = {task["id"]: task for task in tasks}
    accepted = []
    seen = set()
    work_minutes = {}
    exercise_days = set(constraints.get("existing_exercise_days", []))
    free_by_day = {}
    for slot in free_slots:
        free_by_day.setdefault(slot["day"], []).append((iso(slot["start"]), iso(slot["end"])))
    for block in proposed:
        if not isinstance(block, dict):
            continue
        task = tasks_by_id.get(block.get("task_id"))
        if task is None or task["id"] in seen:
            continue
        try:
            day = dt.date.fromisoformat(block["day"])
            start, end = iso(block["start"]), iso(block["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if day.isoformat() != block["day"] or start.date() != day or end.date() != day or end <= start:
            continue
        if (end - start).total_seconds() != task["duration_mins"] * 60:
            continue
        if not any(start >= slot_start and end <= slot_end for slot_start, slot_end in free_by_day.get(block["day"], [])):
            continue
        if task.get("deadline"):
            cutoff = dt.datetime.combine(
                dt.date.fromisoformat(task["deadline"]), dt.time.min, start.tzinfo
            ) - dt.timedelta(hours=constraints["deadline_buffer_hours"])
            if end > cutoff:
                continue
        if task["category"] == "exercise":
            preferred_day = task.get("preferred_day")
            if preferred_day and block["day"] != preferred_day:
                continue
            if day in exercise_days:
                continue
        deep_work = task["category"] in ("study", "work")
        used = work_minutes.get(block["day"], constraints.get("existing_deep_work_minutes", {}).get(block["day"], 0))
        if deep_work and used + task["duration_mins"] > constraints["max_deep_work_minutes"]:
            continue
        if any(start < iso(item["end"]) and end > iso(item["start"]) for item in accepted if item["day"] == block["day"]):
            continue
        accepted.append({
            "day": block["day"], "start": start.isoformat(), "end": end.isoformat(),
            "category": task["category"], "title": task["title"], "source_ref": task.get("source_ref", task["id"]),
            "rationale": str(block.get("rationale", ""))[:240], "task_id": task["id"],
        })
        seen.add(task["id"])
        if task["category"] == "exercise":
            exercise_days.add(day)
        if deep_work:
            work_minutes[block["day"]] = used + task["duration_mins"]
    return accepted


def subtract_planned_slots(free_slots, blocks):
    result = []
    for slot in free_slots:
        intervals = [(iso(slot["start"]), iso(slot["end"]))]
        for block in blocks:
            if block["day"] != slot["day"]:
                continue
            block_start, block_end = iso(block["start"]), iso(block["end"])
            updated = []
            for start, end in intervals:
                if block_end <= start or block_start >= end:
                    updated.append((start, end))
                else:
                    if start < block_start:
                        updated.append((start, block_start))
                    if block_end < end:
                        updated.append((block_end, end))
            intervals = updated
        result.extend({"day": slot["day"], "start": start.isoformat(), "end": end.isoformat()} for start, end in intervals if end > start)
    return result


def plan_with_ai(tasks, free_slots, constraints):
    schema = {
        "type": "object",
        "properties": {
            "blocks": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "task_id": {"type": "string"}, "day": {"type": "string"},
                        "start": {"type": "string"}, "end": {"type": "string"},
                        "category": {"type": "string"}, "title": {"type": "string"},
                        "rationale": {"type": "string"},
                    },
                    "required": ["task_id", "day", "start", "end", "category", "title", "rationale"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["blocks"],
        "additionalProperties": False,
    }
    model_tasks = []
    for task in tasks:
        entry = {
            key: task[key] for key in ("id", "category", "duration_mins", "deadline", "priority")
            if key in task
        }
        source_ref = task.get("source_ref", "")
        entry["title"] = "Personal admin reminder" if source_ref.startswith(("reminder:", "deadline:")) else task["title"]
        if task.get("preferred_day"):
            entry["preferred_day"] = task["preferred_day"]
        model_tasks.append(entry)
    payload = {
        "model": os.environ.get("OPENAI_MODEL", "gpt-6.2-sol"),
        "instructions": (
            "Assign tasks to the exact supplied free slots. Do not invent, split, or change task IDs, "
            "dates, durations, categories, or slot boundaries. Keep each block wholly inside one free slot. "
            "Respect deadlines and deep-work limits. Prioritize urgent/high-priority tasks and distribute "
            "exercise across the week. Give a brief rationale. Return only schema-conforming JSON."
        ),
        "input": json.dumps({"tasks": model_tasks, "free_slots": free_slots, "constraints": constraints}, ensure_ascii=False),
        "text": {"format": {"type": "json_schema", "name": "time_plan", "strict": True, "schema": schema}},
    }
    result = json.loads(openai_text(payload))
    if not isinstance(result, dict) or not isinstance(result.get("blocks"), list):
        raise ValueError("AI returned an invalid time plan.")
    return result["blocks"]


def deterministic_plan(tasks, free_slots, constraints):
    result = []
    work_minutes = dict(constraints.get("existing_deep_work_minutes", {}))
    ordered = sorted(
        tasks,
        key=lambda task: (task.get("deadline") or "9999-12-31", -task.get("priority", 3), task["id"]),
    )
    remaining = list(free_slots)
    for task in ordered:
        allocated = False
        task_slots = remaining
        preferred_day = task.get("preferred_day")
        if preferred_day:
            task_slots = sorted(remaining, key=lambda slot: slot["day"] != preferred_day)
        for slot in task_slots:
            if task.get("category") == "exercise" and slot["day"] in constraints.get("existing_exercise_days", []):
                continue
            start, end = iso(slot["start"]), iso(slot["end"])
            if task.get("deadline"):
                cutoff = dt.datetime.combine(
                    dt.date.fromisoformat(task["deadline"]), dt.time.min, start.tzinfo
                ) - dt.timedelta(hours=constraints["deadline_buffer_hours"])
                end = min(end, cutoff)
            duration = dt.timedelta(minutes=task["duration_mins"])
            deep_work = task["category"] in ("study", "work")
            used = work_minutes.get(slot["day"], 0)
            if deep_work:
                cap = constraints["max_deep_work_minutes"]
                if used + task["duration_mins"] > cap:
                    continue
            if end - start < duration:
                continue
            block_end = start + duration
            block = {
                "day": slot["day"], "start": start.isoformat(), "end": block_end.isoformat(),
                "category": task["category"], "title": task["title"],
                "source_ref": task.get("source_ref", task["id"]),
                "rationale": "Scheduled in the earliest available slot before its deadline.",
                "task_id": task["id"],
            }
            result.append(block)
            if task["category"] == "exercise":
                constraints.setdefault("existing_exercise_days", []).append(slot["day"])
            if deep_work:
                work_minutes[slot["day"]] = used + task["duration_mins"]
            remaining = subtract_planned_slots(remaining, [block])
            allocated = True
            break
        if not allocated:
            continue
    return result


def build_time_plan(day=None, use_ai=None):
    day = day or now().date()
    settings = config()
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
        stored = [dict(row) for row in con.execute("select * from plan_blocks where day between ? and ?", (day.isoformat(), week_end.isoformat()))]
        accepted = [item for item in stored if item["status"] == "accepted"]
        slipped = [
            item for item in stored
            if item["status"] == "slipped" and iso(item["end"]) > now()
        ]
        counted = [item for item in stored if item["status"] in ("accepted", "done")]
        accepted_work = {}
        accepted_exercise = 0
        accepted_exercise_days = []
        for block in counted:
            if block["category"] in ("study", "work"):
                accepted_work[block["day"]] = accepted_work.get(block["day"], 0) + int(
                    (iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
            if block["category"] == "exercise":
                accepted_exercise += 1
                accepted_exercise_days.append(block["day"])
        constraints["existing_deep_work_minutes"] = accepted_work
        constraints["existing_exercise_days"] = accepted_exercise_days
        events = [dict(row) for row in con.execute("select start,end,title from events")]
        events.extend({"start": item["start"], "end": item["end"], "title": item["title"]} for item in accepted)
        events.extend({"start": item["start"], "end": item["end"], "title": item["title"]} for item in slipped)
        free_slots = compute_free_slots(
            day, events, sleep_start=settings.get("sleep_start", "23:30"),
            sleep_end=settings.get("sleep_end", "07:30"))
        done_refs = {
            row["source_ref"] for row in con.execute(
                "select source_ref from plan_blocks where status in ('accepted','done') and source_ref is not null")
        }
        tasks = [
            dict(row) for row in con.execute("select * from tasks where status='open'")
            if row["id"] not in done_refs
        ]
        mails = [dict(row) for row in con.execute("select * from mail")]
        for mail in mails:
            category = life_admin_category(mail)
            analysis = mail_analysis(mail)
            extraction = con.execute(
                "select * from reminder_extractions where mail_id=?", (mail["id"],)).fetchone()
            source_hash = hashlib.sha256((mail["subject"] + "\0" + mail["body"]).encode()).hexdigest()
            if (settings.get("life_admin_use_ai") is True and extraction
                    and extraction["source_hash"] == source_hash):
                if extraction["category"] == "none":
                    continue
                category = extraction["category"]
                dates = [dt.date.fromisoformat(extraction["due_date"])] if extraction["due_date"] else []
                task_title = extraction["title"]
            else:
                dates = analysis["dates"]
                task_title = mail["subject"] or "Review email notice"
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
                    "category": "work", "duration_mins": 30 if category == "bill" else 45,
                    "deadline": due_date.isoformat(), "priority": 5 if due_date <= day + dt.timedelta(days=2) else 3,
                    "source_ref": source_ref,
                })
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
                "priority": 2, "source_ref": task_id,
            })
        seen_refs = set()
        unique_tasks = []
        for task in tasks:
            ref = task.get("source_ref", task["id"])
            if ref not in seen_refs:
                seen_refs.add(ref)
                unique_tasks.append(task)
        tasks = unique_tasks
        con.execute(
            "delete from plan_blocks where day between ? and ? and status='proposed'",
            (day.isoformat(), week_end.isoformat()))
        con.commit()
    finally:
        con.close()

    use_ai = settings.get("planner_use_ai", True) if use_ai is None else use_ai
    if not isinstance(use_ai, bool):
        raise ValueError("planner_use_ai must be true or false.")
    warning = ""
    proposed = []
    if use_ai and os.environ.get("OPENAI_API_KEY") and tasks:
        try:
            proposed = plan_with_ai(tasks, free_slots, constraints)
        except (OSError, ValueError, KeyError, TypeError, urllib.error.HTTPError):
            warning = "AI planner unavailable; used deterministic scheduling."
    accepted_ai = validate_and_repair_plan(proposed, tasks, free_slots, constraints)
    remaining_tasks = [task for task in tasks if task["id"] not in {block["task_id"] for block in accepted_ai}]
    remaining_slots = subtract_planned_slots(free_slots, accepted_ai)
    repaired_constraints = dict(constraints)
    repaired_work = dict(constraints["existing_deep_work_minutes"])
    repaired_exercise_days = list(constraints["existing_exercise_days"])
    for block in accepted_ai:
        if block["category"] in ("study", "work"):
            repaired_work[block["day"]] = repaired_work.get(block["day"], 0) + int(
                (iso(block["end"]) - iso(block["start"])).total_seconds() // 60)
        if block["category"] == "exercise":
            repaired_exercise_days.append(block["day"])
    repaired_constraints["existing_deep_work_minutes"] = repaired_work
    repaired_constraints["existing_exercise_days"] = repaired_exercise_days
    repaired = deterministic_plan(remaining_tasks, remaining_slots, repaired_constraints)
    blocks = accepted_ai + repaired
    if use_ai and not os.environ.get("OPENAI_API_KEY"):
        warning = "API key unavailable; used deterministic scheduling."
    planned_task_ids = {block["task_id"] for block in blocks}
    unplanned = [task for task in tasks if task["id"] not in planned_task_ids]
    con = db()
    try:
        with con:
            for block in blocks:
                block_id = hashlib.sha256(
                    f"{block['source_ref']}\0{block['day']}\0{block['start']}".encode()
                ).hexdigest()
                con.execute(
                    "insert or replace into plan_blocks values(?,?,?,?,?,?,?,?,?)",
                    (block_id, block["day"], block["start"], block["end"], block["category"],
                     block["title"], block["source_ref"], block["rationale"], "proposed"))
    finally:
        con.close()
    return {"blocks": blocks, "unplanned": unplanned, "warning": warning}


def plan_blocks_for(start_day, days=7):
    end_day = start_day + dt.timedelta(days=days - 1)
    con = db()
    try:
        return [dict(row) for row in con.execute(
            "select * from plan_blocks where day between ? and ? order by day,start",
            (start_day.isoformat(), end_day.isoformat()))]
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
        block = con.execute("select * from plan_blocks where id=?", (block_id,)).fetchone()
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
                con.execute("update tasks set status='done' where id=?", (block["source_ref"],))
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
            "select * from plan_blocks where status in ('proposed','accepted') and day between ? and ?",
            (start_day.isoformat(), end_day.isoformat()))]
        events = [dict(row) for row in con.execute("select start,end from events")]
        conflicted_accepted = []
        has_conflicts = False
        for block in blocks:
            start, end = iso(block["start"]), iso(block["end"])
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
    result = build_time_plan(start_day)
    return {"slipped": len(conflicted_accepted), **result}


def planner_tasks():
    con = db()
    try:
        return [dict(row) for row in con.execute(
            "select * from tasks where status='open' order by deadline,priority desc,title")]
    finally:
        con.close()


def planner_health(blocks, tasks, events, settings):
    warnings = []
    active = [block for block in blocks if block["status"] in ("proposed", "accepted")]
    counted = [block for block in blocks if block["status"] in ("proposed", "accepted", "done")]
    deep_work = {}
    exercise_days = set()
    scheduled_sources = {block["source_ref"] for block in active}
    task_by_id = {task["id"]: task for task in tasks}
    calendar_conflicts = 0
    deadline_violations = 0
    for block in counted:
        start, end = iso(block["start"]), iso(block["end"])
        if block["category"] in ("study", "work"):
            deep_work[block["day"]] = deep_work.get(block["day"], 0) + int(
                (end - start).total_seconds() // 60)
        if block["category"] == "exercise":
            exercise_days.add(block["day"])
        if block["status"] not in ("proposed", "accepted"):
            continue
        if any(start < iso(event["end"]) and end > iso(event["start"]) for event in events):
            calendar_conflicts += 1
            warnings.append(f"Calendar conflict: {block['title']} on {block['day']}.")
        task = task_by_id.get(block["source_ref"])
        if task and task.get("deadline"):
            cutoff = dt.datetime.combine(
                dt.date.fromisoformat(task["deadline"]), dt.time.min, end.tzinfo
            ) - dt.timedelta(hours=int(settings.get("deadline_buffer_hours", 12)))
            if end > cutoff:
                deadline_violations += 1
                warnings.append(f"Deadline buffer violated by {block['title']} on {block['day']}.")
    cap = int(float(settings.get("max_deep_work_hours_per_day", 4)) * 60)
    for work_day, minutes in deep_work.items():
        if minutes > cap:
            warnings.append(f"Deep-work limit exceeded on {work_day} ({minutes // 60}h {minutes % 60}m).")
    target = int(settings.get("exercise_sessions_per_week", 3))
    if len(exercise_days) < target:
        warnings.append(f"Exercise target shortfall: {len(exercise_days)} of {target} sessions planned.")
    unscheduled = [task for task in tasks if task["id"] not in scheduled_sources]
    if unscheduled:
        warnings.append(f"{len(unscheduled)} open task(s) have no active plan block.")
    return {
        "warnings": warnings,
        "deep_work_minutes": deep_work,
        "deep_work_cap_minutes": cap,
        "exercise_sessions": len(exercise_days),
        "exercise_target": target,
        "calendar_conflicts": calendar_conflicts,
        "deadline_buffer_violations": deadline_violations,
        "unscheduled_tasks": len(unscheduled),
    }


def parse_multipart_form(content_type, body):
    envelope = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body)
    if not envelope.is_multipart():
        raise ValueError("Expected a multipart form upload.")
    form, upload = {}, None
    for part in envelope.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        content = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename is not None:
            upload = (filename, content)
        else:
            charset = part.get_content_charset() or "utf-8"
            form.setdefault(name, []).append(content.decode(charset))
    return form, upload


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
    mails = [dict(x) for x in con.execute("select * from mail")]
    pdf_imports = {
        row["mail_id"]: dict(row)
        for row in con.execute("select mail_id,filename,page_count,scan_required from pdf_imports")
    }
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
    reminders = []
    ai_extraction_enabled = config().get("life_admin_use_ai") is True
    for row in mails:
        a = mail_analysis(row)
        reminder_category = life_admin_category(row)
        source_hash = hashlib.sha256((row["subject"] + "\0" + row["body"]).encode()).hexdigest()
        stored_extraction = con.execute(
            "select * from reminder_extractions where mail_id=?", (row["id"],)).fetchone()
        extracted = None
        if stored_extraction and stored_extraction["source_hash"] == source_hash and ai_extraction_enabled:
            extracted = dict(stored_extraction)
            if extracted["category"] != "none":
                extracted["due_date"] = dt.date.fromisoformat(extracted["due_date"])
        elif stored_extraction:
            with con:
                con.execute("delete from reminder_extractions where mail_id=?", (row["id"],))
        pdf_info = pdf_imports.get(row["id"], {})
        if pdf_info.get("scan_required"):
            review_needed.append({
                "mail_id": row["id"], "title": row["subject"], "source": row["source"],
                "sender": row["sender"], "body": row["body"],
                "scan_required": True,
                "reason": "Scanned image-only PDF; manual review or OCR is required.",
            })
        if a["uncertain"]:
            review_needed.append({
                "mail_id": row["id"], "title": row["subject"], "source": row["source"],
                "sender": row["sender"], "body": row["body"],
                "reason": "Action keywords found, but no supported date was recognized.",
            })
        extraction_warning = ""
        if ((use_ai or use_ai_extract) and ai_extraction_enabled
                and os.environ.get("OPENAI_API_KEY")
                and (reminder_category or a["uncertain"])
                and (a["uncertain"] or len(a["possible_dates"]) > 1)):
            try:
                fresh_extraction = extract_admin_with_ai(row, a)
                if fresh_extraction is not None:
                    extracted = fresh_extraction
                    with con:
                        con.execute(
                            "insert or replace into reminder_extractions values(?,?,?,?,?,?,?,?,?)",
                            (row["id"], source_hash, extracted["category"],
                             extracted.get("title", ""), extracted.get("due_date").isoformat()
                             if extracted.get("due_date") else None, extracted.get("amount", ""),
                             extracted.get("confidence"), extracted.get("evidence_quote", ""),
                             now().isoformat()))
            except (OSError, ValueError, KeyError, TypeError, urllib.error.HTTPError):
                extraction_warning = "AI date check unavailable; verify the source."
        if extracted and extracted["category"] == "none":
            continue

        for date in a["dates"]:
            if day <= date <= day + dt.timedelta(days=7):
                due.append({"date":date.isoformat(), "title":row["subject"], "source":row["source"], "mail_id":row["id"], "category":a["category"]})
        if not reminder_category:
            continue
        selected_dates = [extracted["due_date"]] if extracted else a["dates"]
        selected_category = extracted["category"] if extracted else reminder_category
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
            lead_days = {"bill": 7, "renewal": 30, "appointment": 3}[selected_category]
            countdown = (date - day).days
            reminders.append({
                "id": identifier,
                "date": date.isoformat(),
                "title": extracted["title"] if extracted else row["subject"],
                "source": row["source"],
                "sender": row["sender"],
                "received": row["received"],
                "scan_required": bool(pdf_info.get("scan_required", False)),
                "mail_id": row["id"],
                "category": selected_category,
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
                "priority": "overdue" if countdown < 0 else "due_soon" if countdown <= 7 else "prepare" if countdown <= lead_days else "upcoming",
                "lead_days": lead_days,
                "event_titles": matching_events,
                "status": status,
                "snoozed_until": snoozed_until,
                "extraction_warning": extraction_warning,
                "body": row["body"],
            })
    due.sort(key=lambda x:x["date"])
    reminders.sort(key=lambda item: (
        item["status"] != "open",
        item["date"],
        item["title"].lower(),
    ))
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
    brief = {"day":day.isoformat(),"events":today_events,"due":due,"news":news,"learning":papers[:3],"clashes":clashes,"reminders":reminders,"review_needed":review_needed,"plan_today":plan_today,"counts":{"mail":len(mails),"calendar":len(events)}}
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


def openai_text(payload):
    key = os.environ.get("OPENAI_API_KEY")
    if not key: raise ValueError("OPENAI_API_KEY is not configured")
    req = urllib.request.Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode(),
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as resp: result = json.load(resp)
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


def get_pet():
    con = db()
    row = con.execute("select species,name,adopted_at from pet where id=1").fetchone()
    messages = [dict(item) for item in con.execute("select role,body,created_at from pet_messages order by id desc limit 8")]
    con.close()
    return (dict(row) if row else None), list(reversed(messages))


def adopt_pet(species, name):
    name = name.strip()
    if species not in PET_TYPES or not 1 <= len(name) <= 24 or any(ord(char) < 32 for char in name):
        raise ValueError("Choose a pet and a name of 1–24 characters.")
    with PET_LOCK:
        con = db()
        try:
            with con:
                if con.execute("select 1 from pet where id=1").fetchone():
                    raise ValueError("You already have a pet.")
                con.execute("insert into pet values(1,?,?,?)", (species, name, now().isoformat()))
        finally:
            con.close()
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
        con = db()
        with con:
            con.execute("insert into pet_messages(role,body,created_at) values(?,?,?)", ("user", message, now().isoformat()))
            con.execute("insert into pet_messages(role,body,created_at) values(?,?,?)", ("pet", answer, now().isoformat()))
            con.execute("delete from pet_messages where id not in (select id from pet_messages order by id desc limit 40)")
        con.close()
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
    """Return the locally saved card and reading for a day, if one exists."""
    day = day or now().date()
    day = day.isoformat() if isinstance(day, dt.date) else day
    con = db()
    row = con.execute("select card_id,reading from tarot_readings where day=?", (day,)).fetchone()
    con.close()
    if not row: return None
    card = next((item for item in TAROT_CARDS if item[0] == row["card_id"]), None)
    if not card: return None
    return {"card": card, "reading": json.loads(row["reading"]), "day": day}


def draw_daily_tarot(day=None):
    """Draw a new card and keep the latest local reading for the day."""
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
            "instructions": ("You write a playful Chinese daily tarot reading for entertainment and reflection. "
                             "Use only the supplied card symbolism and date. Never claim certainty or predict concrete events, "
                             "health outcomes, finances, or another person's actions. Never imply you know the user's calendar. "
                             "If the card is Death, explain transition rather than literal death. "
                             "Return only a JSON object with exactly four Chinese string fields: energy, study, connection, reflection. "
                             "Energy is a short overall outlook; study and connection are gentle possibilities; reflection is one question. "
                             "Each field must be 10 to 110 Chinese characters, with no Markdown."),
            "input": json.dumps({"day": day.isoformat(), "card": card[1], "card_zh": card[2], "themes": card[3]}, ensure_ascii=False),
        }
        try:
            answer = json.loads(openai_text(payload))
            fields = ("energy", "study", "connection", "reflection")
            if not isinstance(answer, dict) or set(answer) != set(fields): raise ValueError("Invalid tarot response")
            reading = {field: answer[field].strip() for field in fields}
            if any(not isinstance(answer[field], str) or not 10 <= len(reading[field]) <= 180 for field in fields):
                raise ValueError("Invalid tarot response")
        except urllib.error.HTTPError as exc:
            raise RuntimeError(openai_error_message(exc)) from exc
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise RuntimeError("AI interpretation is unavailable. Check your API key and network, then try again.") from exc
        con = db()
        con.execute("insert or replace into tarot_readings values(?,?,?,?)", (day.isoformat(), card[0], json.dumps(reading, ensure_ascii=False), now().isoformat()))
        con.commit(); con.close()
        return {"card": card, "reading": reading, "day": day.isoformat()}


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
.admin-form{display:grid;gap:10px}.admin-form label{font-size:11px;color:#596a81;font-weight:700}.admin-form input,.admin-form select{width:100%;min-height:38px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink)}.admin-form .field-row{display:grid;grid-template-columns:1fr 1fr;gap:9px}.admin-form .check-row{display:flex;align-items:center;gap:8px}.admin-form .check-row input{width:auto;min-height:auto}.admin-actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}.admin-actions button{background:#f4f6fb;border:1px solid #e7ebf2;border-radius:7px;color:#53627a;padding:5px 8px;font-size:10px;font-weight:700}.admin-actions button:hover{background:#e8edff;color:#4258e8}.admin-badge{display:inline-block;border-radius:20px;padding:3px 7px;background:#eef1ff;color:#5063ca;font-size:9px;font-weight:800;text-transform:uppercase;letter-spacing:.04em}.admin-badge.overdue,.admin-badge.due_soon{background:#fff0e8;color:#ad5630}.admin-badge.done{background:#e7f8ef;color:#27845e}.admin-badge.snoozed{background:#f2effa;color:#7157a3}.admin-details{margin-top:8px;border-top:1px solid #eef1f6;padding-top:7px}.admin-details summary{font-size:10px}.admin-details pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:180px;overflow:auto;color:#66758a;font-family:inherit;font-size:11px;line-height:1.55;margin:8px 0 0}.planner-block{padding:12px 0;border-bottom:1px solid #eef1f6}.planner-block:last-child{border-bottom:0}.planner-block-head{display:flex;justify-content:space-between;gap:12px}.planner-block time{font-size:11px;font-weight:750;color:#51627a;white-space:nowrap}.planner-block small{display:block;color:#8794a5;font-size:10px;margin-top:4px}.health-list{margin:0;padding-left:17px;color:#8e5c27;font-size:11px}.admin-subheading{font-size:12px;font-weight:750;margin:18px 0 9px}.upload-hint{margin:0;color:#8b98a9;font-size:10px}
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

"""


PAGES = {"/": ("Overview", "▦"), "/calendar": ("Calendar", "◫"), "/inbox": ("Inbox & deadlines", "✉"),
         "/discover": ("Discover", "◇"), "/learning": ("Learning radar", "✦"),
         "/life-admin": ("Life admin", "☼")}


def tarot_panel(day):
    esc = html.escape
    saved = get_daily_tarot(day)
    heading = "<div class='tarot-heading'><div><span class='eyebrow'>JUST FOR FUN</span><h2>Daily Tarot · 今日塔罗</h2></div><small>Draw again whenever you like</small></div>"
    if saved:
        number, english, chinese, _, symbol = saved["card"]
        reading = saved["reading"]
        body = ("<div class='tarot-stage tarot-reading-card'><form class='tarot-form tarot-redraw-form' method='post' action='/draw-tarot'>"
                f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='/calendar'>"
                "<span class='tarot-ghost tarot-ghost-one' aria-hidden='true'></span><span class='tarot-ghost tarot-ghost-two' aria-hidden='true'></span>"
                f"<button class='tarot-card tarot-front' type='submit' aria-label='重新抽取今日塔罗牌；当前是{esc(chinese, quote=True)}'>"
                f"<span class='tarot-number'>{number}</span><span class='tarot-symbol' aria-hidden='true'>{esc(symbol)}</span>"
                f"<span class='tarot-card-name'>{esc(english)}</span><span class='tarot-card-zh'>{esc(chinese)}</span></button>"
                "<span class='tarot-card tarot-back tarot-redraw-back' aria-hidden='true'><span class='tarot-seal'>✦</span>"
                "<small>DAYBOOK</small></span><span class='tarot-form-caption'>✧ &nbsp; 点击牌面再抽一张</span>"
                "<span class='tarot-loading-label' role='status' aria-live='polite'></span></form>"
                f"<div class='tarot-reading'><span class='tarot-kicker'>TODAY'S CARD · {esc(day.isoformat())}</span>"
                f"<h3>{esc(chinese)} · 今日运势</h3><p class='tarot-overview'>{esc(reading['energy'])}</p>"
                f"<div class='tarot-reading-grid'><div><strong>学业与工作</strong><p>{esc(reading['study'])}</p></div>"
                f"<div><strong>人际与连结</strong><p>{esc(reading['connection'])}</p></div>"
                f"<div><strong>今日提问</strong><p>{esc(reading['reflection'])}</p></div>"
                f"<div><strong>牌面关键词</strong><p>{esc(saved['card'][3])}</p></div></div></div></div>")
    else:
        setup = "<div class='tarot-setup'>请把完整密钥放在项目目录的 API.txt 中，再重启服务。</div>" if not os.environ.get("OPENAI_API_KEY") else ""
        body = ("<div class='tarot-stage'><div class='tarot-copy'><span class='tarot-kicker'>THE CARD AWAITS</span>"
                "<h3>抽一张今日塔罗牌。</h3><p>轻点牌背。AI 会根据牌义写一段简短解读，也可以再抽一张。</p>"
                "<span class='tarot-meta'>可重复抽取 · 每次调用 AI · 仅保留最新结果</span>" + setup + "</div>"
                "<form class='tarot-form' method='post' action='/draw-tarot'>"
                f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='/calendar'>"
                "<span class='tarot-ghost tarot-ghost-one' aria-hidden='true'></span><span class='tarot-ghost tarot-ghost-two' aria-hidden='true'></span>"
                "<button class='tarot-card tarot-back' type='submit' aria-label='抽取今日塔罗牌'><span class='tarot-seal' aria-hidden='true'>✦</span>"
                "<small>DAYBOOK</small></button><span class='tarot-form-caption'>✧ &nbsp; 点击牌面抽取</span>"
                "<span class='tarot-loading-label' role='status' aria-live='polite'></span></form></div>")
    return f"<section class='tarot-section' aria-label='Daily Tarot'>{heading}{body}<p class='tarot-disclaimer'>塔罗解读仅供娱乐与自我反思，不是对未来事实的预测，也不构成专业建议。解读只向 AI 发送日期和牌面关键词。</p></section>"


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
    status.textContent = '正在洗牌，聆听今天的讯息…';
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
        status.textContent = '正在翻开你的今日牌…';
        if (!reduced) await pause(Math.max(0, 950 - (Date.now() - started)));
        section.classList.remove('tarot-shuffling');
        section.classList.add('tarot-revealing');
        if (!reduced) await pause(420);
      }
      section.replaceWith(document.importNode(next, true));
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
        notice.textContent = '抽牌暂时不可用，请稍后再试。';
      }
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


def pet_panel(notice=""):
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
                 f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='/'>"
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
                 f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='/'>"
                 f"<label>Choose your pet</label><div class='pet-choices'>{choices}</div>"
                 "<label for='pet-name'>Give them a name</label><div class='pet-input-row'>"
                 "<input id='pet-name' name='name' maxlength='24' required autocomplete='off' placeholder='A name you like'>"
                 "<button class='pet-submit' type='submit'>Adopt pet ↗</button></div></form>"
                 + local_notice + "<p class='pet-privacy'>Adoption stays on this device. Talking uses your saved API key.</p>")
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


def render(brief, notice="", page="/", calendar_month=None, calendar_day=None):
    esc = html.escape
    day = brief["day"]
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
    def reminder_row(x):
        state = x["status"]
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
        priority = f"<span class='admin-badge {esc(x['priority'])}'>{esc(x['priority'].replace('_', ' '))}</span>"
        scan_flag = "<span class='admin-badge overdue'>SCAN REQUIRED</span> " if x.get("scan_required") else ""
        return (f"<div class='simple-row'><span class='row-badge amber'>!</span><div class='row-body'>"
                f"<div class='row-title'>{esc(x['title'])}</div><div class='row-meta'>"
                f"{scan_flag}<span class='admin-badge'>{esc(ADMIN_LABELS.get(x['category'], 'Reminder'))}</span> "
                f"{priority} {status} · {esc(x['date'])} · {countdown}{amount}{ambiguity}</div>"
                f"<div class='row-meta'>{esc(x['sender'])} · {esc(x['source'])}"
                f"{' · ' + esc(x['extraction_warning']) if x['extraction_warning'] else ''}</div>"
                f"{'<blockquote>' + esc(x['evidence_quote']) + '</blockquote>' if x['evidence_quote'] else ''}"
                f"<div class='admin-actions'>{forms}</div>{details}</div></div>")
    reminders = rows(brief["reminders"], reminder_row)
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

    hero = (f"<section class='hero hero-clock-layout' aria-labelledby='agent-heading'><div class='hero-content'><div class='hero-head'>"
            f"<span class='eyebrow' id='agent-heading'>TODAY'S NOTE</span>"
            f"</div>{agent_html}<div class='hero-bottom'><span class='hero-pill'>◫ &nbsp; {len(brief['events'])} calendar events</span>"
            f"<span class='hero-pill'>↗ &nbsp; {len(brief['due'])} deadlines</span></div></div>"
            f"{overview_clock(day)}</section>")
    stats = (f"<div class='stats' aria-label='Today at a glance'><div class='stat'><span class='stat-icon blue' aria-hidden='true'>◫</span><div><strong>{len(brief['events'])}</strong><span>Events today</span></div></div>"
             f"<div class='stat'><span class='stat-icon amber' aria-hidden='true'>↗</span><div><strong>{len(brief['due'])}</strong><span>Upcoming deadlines</span></div></div>"
             f"<div class='stat'><span class='stat-icon green' aria-hidden='true'>◇</span><div><strong>{len(brief['news'])}</strong><span>Stories for you</span></div></div></div>")
    def section(title, subtitle, count, content):
        return f"<section class='card'>{card_head(title, subtitle, count)}{content}</section>"
    def banner(title, description, symbol):
        return f"<div class='page-banner'><div><strong>{title}</strong><p>{description}</p></div><span class='banner-mark' aria-hidden='true'>{symbol}</span></div>"
    def note(title, text, link=None, link_text=None):
        return (f"<div class='page-note'><strong>{title}</strong><br>{text}"
                + (f"<br><a class='side-action' href='{link}'>{link_text} →</a>" if link else "") + "</div>")
    today_plan = rows(brief.get("plan_today", []), lambda item:
        f"<div class='simple-row'><span class='row-badge green'>◷</span><div class='row-body'>"
        f"<div class='row-title'>{esc(iso(item['start']).strftime('%H:%M'))} · {esc(item['title'])}</div>"
        f"<small>{esc(item['category'])} · {esc(item['status'])}</small></div></div>")
    urgent_reminders = rows(
        [item for item in brief.get("reminders", [])
         if item["status"] == "open" and item["priority"] in ("overdue", "due_soon")],
        lambda item: f"<div class='simple-row'><span class='row-badge amber'>!</span><div class='row-body'>"
        f"<div class='row-title'>{esc(item['title'])}</div><small>{esc(item['date'])} · {esc(item['priority'].replace('_', ' '))}</small></div></div>")
    overview_admin = section(
        "Life admin & plan", "Today's local reminders and proposed / accepted blocks.",
        f"{len(brief.get('plan_today', []))} blocks · {len([item for item in brief.get('reminders', []) if item['status'] == 'open' and item['priority'] in ('overdue', 'due_soon')])} urgent reminders",
        f"<div class='page-layout'><div><h3 class='admin-subheading'>Today's plan</h3><ul class='list'>{today_plan}</ul></div>"
        f"<div><h3 class='admin-subheading'>Urgent reminders</h3><ul class='list'>{urgent_reminders}</ul>"
        "<a class='side-action' href='/life-admin'>Review life admin →</a></div></div>")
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
        content = hero + stats + overview_admin + link_grid + pet_panel(notice if notice.startswith(("Pet failed:", "Pet:")) else "")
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
        content += tarot_panel(dt.date.fromisoformat(day))
    elif page == "/inbox":
        title, subtitle, eyebrow = "Inbox & deadlines", "Dates found in your email.", "INBOX"
        actions = mail_sync_button
        content = banner("Dates from email", "Check the original message before you act on a date.", "✉")
        content += "<div class='page-layout'>" + section("Upcoming deadlines", "Within the next seven days", f"{len(brief['due'])} items", f"<ul class='list'>{due}</ul>")
        content += "<div class='page-stack'>" + section("Mail triage", "Latest imported messages", f"{brief['counts']['mail']} total", mail_table())
        content += note("About QQ Mail", "Sync reads recent Inbox messages. You can also import EML files locally.") + "</div></div>" + qq_dialog()
    elif page == "/discover":
        title, subtitle, eyebrow = "Discover", "Recent links from your feeds.", "FEEDS"
        actions = action_form("/refresh", "Refresh feeds", True)
        content = banner("From your feeds", "Mark Useful or Skip as you read.", "◇")
        content += "<div class='page-layout'>" + section("News digest", "Recent stories from configured sources", f"{len(brief['news'])} stories", f"<ul class='list'>{news}</ul>")
        content += "<div class='page-stack'>" + section("Reading queue", "Stories and feedback", "READING", f"<div class='mini-stat'><span>Stories</span><strong>{len(brief['news'])}</strong></div><div class='mini-stat'><span>Feedback</span><strong>Useful / Skip</strong></div><a class='side-action' href='/learning'>View papers →</a>")
        content += note("Sources", "The digest uses configured RSS feeds. Source links open in a new tab; feedback stays local.") + "</div></div>"
    elif page == "/learning":
        title, subtitle, eyebrow = "Learning radar", "Papers from your arXiv feed.", "PAPERS"
        actions = action_form("/refresh", "Refresh papers", True)
        content = banner("Papers to read", "Choose one paper and try an idea from it.", "✦")
        content += "<div class='page-layout'>" + section("Recommended papers", "From the arXiv learning feed", f"{len(brief['learning'])} picks", f"<ul class='list'>{learning}</ul>")
        content += "<div class='page-stack'>" + section("Reading steps", "For a paper you choose", "3 STEPS", "<div class='mini-stat'><span>01</span><strong>Read the abstract</strong></div><div class='mini-stat'><span>02</span><strong>Reproduce one idea</strong></div><div class='mini-stat'><span>03</span><strong>Note a limitation</strong></div>")
        content += note("Your settings", f"Level: {esc(config()['learning_level'])}. Interests come from your local config file.") + "</div></div>"
    else:
        title, subtitle, eyebrow = "Life admin", "Reminders and a realistic weekly plan, grounded in your sources.", "LIFE ADMIN · MODULES D & E"
        actions = mail_sync_button
        today = dt.date.fromisoformat(day)
        settings = config()
        plan = plan_blocks_for(today)
        tasks = planner_tasks()
        health = planner_health(plan, tasks, events_for_period(today), settings)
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
            return (f"<li><div class='planner-block'><div class='planner-block-head'><div class='row-title'>"
                    f"{esc(block['title'])} <span class='admin-badge'>{esc(block['category'])}</span> "
                    f"<span class='admin-badge {esc(block['status'])}'>{esc(block['status'])}</span></div>"
                    f"<time>{esc(block['day'])} · {esc(iso(block['start']).strftime('%H:%M'))}–{esc(iso(block['end']).strftime('%H:%M'))}</time></div>"
                    f"<small>{esc(block['rationale'] or 'Deterministic schedule')}</small>"
                    f"<div class='admin-actions'>{controls}</div></div></li>")
        plan_list = "".join(block_row(item) for item in plan) or "<li class='empty'>No plan yet. Add tasks or generate a weekly plan.</li>"
        daily_health = "".join(
            f"<div class='mini-stat'><span>{(today + dt.timedelta(days=offset)).strftime('%a %d %b')}</span>"
            f"<strong>{health['deep_work_minutes'].get((today + dt.timedelta(days=offset)).isoformat(), 0) // 60}h "
            f"{health['deep_work_minutes'].get((today + dt.timedelta(days=offset)).isoformat(), 0) % 60:02d}m / "
            f"{health['deep_work_cap_minutes'] // 60}h</strong></div>"
            for offset in range(7))
        health_html = (
            f"<div class='mini-stat'><span>Exercise sessions</span><strong>{health['exercise_sessions']} / {health['exercise_target']}</strong></div>"
            f"<div class='mini-stat'><span>Deadline-buffer violations</span><strong>{health['deadline_buffer_violations']}</strong></div>"
            f"<div class='mini-stat'><span>Calendar conflicts</span><strong>{health['calendar_conflicts']}</strong></div>"
            f"<div class='mini-stat'><span>Open unscheduled tasks</span><strong>{health['unscheduled_tasks']}</strong></div>"
            f"{daily_health}"
            + (f"<ul class='health-list'>" + "".join(f"<li>{esc(item)}</li>" for item in health["warnings"]) + "</ul>"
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
        task_form = (
            "<form class='admin-form' method='post' action='/add-task'><input type='hidden' name='csrf' value='" + CSRF + "'>"
            "<input type='hidden' name='page' value='/life-admin'><label>Task title<input name='title' maxlength='160' required></label>"
            "<div class='field-row'><label>Category<select name='category'><option value='study'>Study</option><option value='work'>Work</option><option value='exercise'>Exercise</option></select></label>"
            "<label>Duration (minutes)<input type='number' name='duration_mins' min='15' max='480' value='60' required></label></div>"
            "<div class='field-row'><label>Deadline (optional)<input type='date' name='deadline'></label>"
            "<label>Priority<input type='number' name='priority' min='1' max='5' value='3'></label></div>"
            "<button class='button' type='submit'>Add task</button></form>")
        open_task_rows = "".join(
            f"<li><div class='simple-row'><span class='row-badge'>◷</span><div class='row-body'><div class='row-title'>{esc(item['title'])}</div>"
            f"<small>{esc(item['category'])} · {item['duration_mins']} min"
            f"{' · due ' + esc(item['deadline']) if item['deadline'] else ''} · priority {item['priority']}</small></div></div></li>"
            for item in tasks) or "<li class='empty'>No open manual tasks.</li>"
        upload_form = (
            "<form class='admin-form' method='post' action='/import-pdf' enctype='multipart/form-data'>"
            f"<input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='page' value='/life-admin'>"
            "<label>Import a notice or bill (PDF)<input type='file' name='pdf' accept='application/pdf,.pdf' required></label>"
            "<p class='upload-hint'>Up to 10 MB and 100 pages. Scanned PDFs are saved with a manual-review warning.</p>"
            "<button class='button' type='submit'>Import PDF</button></form>")
        extract_form = (
            "<form method='post' action='/extract-life-admin'><input type='hidden' name='csrf' value='" + CSRF + "'>"
            "<input type='hidden' name='page' value='/life-admin'>"
            "<button class='button' type='submit'>Recheck ambiguous notices with AI</button></form>")
        def review_row(x):
            scan_badge = "<span class='admin-badge overdue'>SCAN REQUIRED</span> " if x.get("scan_required") else ""
            return (f"<div class='simple-row'><span class='row-badge amber'>?</span><div class='row-body'><div class='row-title'>"
                    f"{scan_badge}{esc(x['title'])}</div><small>{esc(x['sender'])} · {esc(x['source'])} · {esc(x['reason'])}</small>"
                    f"<details class='admin-details'><summary>Review source</summary><pre>{esc(x['body'][:6000])}</pre></details></div></div>")
        review_rows = rows(brief.get("review_needed", []), review_row)
        content = banner("Life admin, made actionable", "Review the original notice, then plan the week around sleep, events, and deadlines.", "☼")
        content += "<div class='page-layout'><div class='page-stack'>"
        content += section("Life admin reminders", "Bills, renewals, and appointments · 30-day horizon", f"{len(brief['reminders'])} items", f"<ul class='list'>{reminders}</ul>")
        content += section("Review needed", "Potential actions without a supported date", f"{len(brief.get('review_needed', []))} items", extract_form + f"<ul class='list'>{review_rows}</ul>")
        content += section("Weekly time plan", "Proposals use the next seven days; accept before treating them as commitments.", f"{len(plan)} blocks",
                           "<div class='admin-actions'><form method='post' action='/replan'><input type='hidden' name='csrf' value='" + CSRF + "'><input type='hidden' name='page' value='/life-admin'><button class='button button-primary' type='submit'>Generate / re-plan</button></form>"
                           "<form method='post' action='/plan-accept-all'><input type='hidden' name='csrf' value='" + CSRF + "'><input type='hidden' name='page' value='/life-admin'><button class='button' type='submit'>Accept all proposals</button></form></div>"
                           f"<ul class='list'>{plan_list}</ul>")
        content += "</div><div class='page-stack'>"
        content += section("Constraint health", "Live checks for saved weekly blocks", "HEALTH", health_html)
        content += section("Quick add task", "Study, work, or exercise", "TASK", task_form + f"<ul class='list'>{open_task_rows}</ul>")
        content += section("Planner limits & AI", "Settings are stored locally", "SETTINGS", settings_form)
        content += section("Import PDF", "Text extraction stays on this device", "PDF", upload_form)
        content += section("Overlapping dates", "Deadlines on calendar event days", f"{len(brief['clashes'])} overlaps", f"<ul class='list'>{clashes}</ul>")
        content += note("Human review", "Daybook only suggests reminders and schedule blocks. It does not pay bills, book appointments, send mail, or modify calendars.")
        content += "</div></div>" + qq_dialog()

    if page == "/" and notice.startswith(("Pet failed:", "Pet:")):
        notice = ""
    notice_class = "notice error" if notice.startswith(("Action failed:", "抽牌失败：")) else "notice"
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
    con = db(); rows = con.execute("select * from mail order by received desc limit 30").fetchall(); con.close()
    return "<ul class='list'>" + ("".join(f"<li class='simple-row'><span class='row-badge'>✉</span><span class='row-body'><span class='row-title'>{html.escape(x['subject'])}</span><small>{html.escape(x['sender'])} · {html.escape(mail_analysis(x)['category'])}</small></span></li>" for x in rows) or "<li class='empty'>No mail imported yet.</li>") + "</ul>"


def serve(port):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, code, body):
            raw=body.encode(); self.send_response(code); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(raw))); self.send_header("Cache-Control","no-store"); self.end_headers(); self.wfile.write(raw)
        def redirect_with_notice(self, page, note, month=None, day=None):
            token = secrets.token_urlsafe(12)
            with FLASH_LOCK:
                if len(FLASH) >= 64: FLASH.clear()
                FLASH[token] = (page, note)
            self.send_response(303)
            query = {"notice": token}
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
            if page not in PAGES: return self.respond(404,"Not found")
            token = urllib.parse.parse_qs(url.query).get("notice", [""])[0]
            with FLASH_LOCK: saved = FLASH.pop(token, None) if token else None
            notice = saved[1] if saved and saved[0] == page else ""
            query = urllib.parse.parse_qs(url.query)
            self.respond(200,render(build_brief(), notice, page,
                                    query.get("month", [None])[0], query.get("day", [None])[0]))
        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self.respond(400, "Invalid content length")
            is_upload = urllib.parse.urlsplit(self.path).path == "/import-pdf"
            if length < 0 or length > (10_100_000 if is_upload else 10000):
                return self.respond(413, "Too large")
            body = self.rfile.read(length)
            content_type = self.headers.get("Content-Type", "")
            upload = None
            try:
                if content_type.lower().startswith("multipart/form-data"):
                    form, upload = parse_multipart_form(content_type, body)
                else:
                    form = urllib.parse.parse_qs(body.decode("utf-8"))
            except (UnicodeDecodeError, LookupError, ValueError) as exc:
                return self.respond(400, f"Invalid form: {html.escape(str(exc))}")
            if form.get("csrf", [""])[-1] != CSRF: return self.respond(403,"Invalid request token")
            page = form.get("page", ["/"])[-1]
            if page not in PAGES: page = "/"
            try:
                path = urllib.parse.urlsplit(self.path).path
                if path == "/sync-qq-mail":
                    note = sync_qq_mail(form.get("email", [""])[-1], form.get("authorization_code", [""])[-1])
                elif path == "/refresh":
                    result=fetch_feeds(); note=f"Feeds checked: {result['items_seen']} items; {len(result['feed_errors'])} source errors"
                elif path in ("/update", "/sync-calendar"):
                    requested_month = form.get("month", [None])[-1] if page == "/calendar" else None
                    note = sync_apple_calendar(requested_month)
                    replanned = replan_calendar_conflicts()
                    if replanned:
                        note += f" · Replanned after {replanned['slipped']} accepted block(s) conflicted with calendar events."
                elif path == "/sync-gmail": note=sync_gmail()
                elif path == "/import-pdf":
                    if page != "/life-admin": return self.respond(400, "PDF import belongs to Life admin")
                    if not upload:
                        raise ValueError("Choose a PDF file.")
                    filename, content = upload
                    result = import_pdf_bytes(content, filename, "Upload", source_ref="upload")
                    note = f"Imported {result['filename']} ({result['pages']} pages)."
                    if result["scan_required"]:
                        note += " Scanned PDF: manual review or OCR is required."
                elif path == "/reminder-action":
                    if page != "/life-admin": return self.respond(400, "Reminder actions belong to Life admin")
                    action = form.get("action", [""])[-1]
                    action = "snooze_3d" if action == "snooze" else action
                    set_reminder_state(form.get("id", [""])[-1], action)
                    note = "Reminder updated."
                elif path == "/extract-life-admin":
                    if page != "/life-admin": return self.respond(400, "Extraction belongs to Life admin")
                    if not config().get("life_admin_use_ai"):
                        raise ValueError("Enable AI extraction in Planner limits & AI first.")
                    if not os.environ.get("OPENAI_API_KEY"):
                        raise ValueError("Configure an OpenAI API key before using AI extraction.")
                    note = "Ambiguous notices checked against their source text."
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
                        form.get("priority", ["3"])[-1])
                    note = "Task added."
                elif path == "/replan":
                    if page != "/life-admin": return self.respond(400, "Planning belongs to Life admin")
                    result = build_time_plan()
                    note = f"Generated {len(result['blocks'])} proposed blocks."
                    if result["warning"]:
                        note += " " + result["warning"]
                    if result["unplanned"]:
                        note += " Could not schedule: " + ", ".join(item["title"] for item in result["unplanned"][:5]) + "."
                elif path == "/plan-action":
                    if page != "/life-admin": return self.respond(400, "Plan actions belong to Life admin")
                    action = form.get("action", [""])[-1]
                    update_plan_block(form.get("id", [""])[-1], action)
                    note = {"accept": "Plan block accepted.", "done": "Plan block marked done.", "slipped": "Block marked slipped."}[action]
                    if action == "slipped":
                        result = build_time_plan()
                        note += f" Generated {len(result['blocks'])} replacement proposal(s)."
                        if result["unplanned"]:
                            note += " Could not schedule: " + ", ".join(item["title"] for item in result["unplanned"][:5]) + "."
                elif path == "/plan-accept-all":
                    if page != "/life-admin": return self.respond(400, "Plan actions belong to Life admin")
                    count = accept_proposed_blocks(now().date())
                    note = f"Accepted {count} proposed blocks."
                elif path == "/draw-tarot":
                    if page != "/calendar": return self.respond(400, "Tarot draw belongs to Calendar")
                    draw_daily_tarot()
                    note = "今日塔罗已揭晓。"
                elif path == "/adopt-pet":
                    if page != "/": return self.respond(400, "Pet adoption belongs to Overview")
                    note = "Pet: " + adopt_pet(form.get("species", [""])[-1], form.get("name", [""])[-1])
                elif path == "/pet-chat":
                    if page != "/": return self.respond(400, "Pet chat belongs to Overview")
                    note = "Pet: " + talk_to_pet(form.get("message", [""])[-1])
                elif path == "/feedback":
                    con=db(); sid=form.get("id",[""])[-1]; choice=form.get("choice",[""])[-1]
                    if choice not in ("open","skip") or not con.execute("select 1 from stories where id=?",(sid,)).fetchone(): raise ValueError("Invalid feedback")
                    con.execute("insert or replace into feedback values(?,?,?)",(sid,choice,now().isoformat())); con.commit(); con.close(); note="Feedback saved"
                else: return self.respond(404,"Not found")
            except Exception as exc:
                note = (f"抽牌失败：{exc}" if self.path == "/draw-tarot" else
                        f"Pet failed: {exc}" if self.path in ("/adopt-pet", "/pet-chat") else f"Action failed: {exc}")
            path = urllib.parse.urlsplit(self.path).path
            build_brief(
                use_ai=path in ("/update", "/sync-calendar"),
                use_ai_extract=path in ("/sync-qq-mail", "/sync-gmail", "/import-pdf", "/extract-life-admin")
            )
            self.redirect_with_notice(page, note,
                                      form.get("month", [None])[-1] if page == "/calendar" else None,
                                      form.get("day", [None])[-1] if page == "/calendar" else None)
        def log_message(self, fmt,*args): print(fmt%args)
    server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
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
    p=sub.add_parser("import-pdf"); p.add_argument("path")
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
    elif args.command=="import-pdf":
        result = import_pdf(args.path)
        print(f"Imported {result['filename']} ({result['pages']} pages)")
        if result["scan_required"]:
            print("Warning: this PDF has no selectable text; manual review or OCR is required.")
    elif args.command=="draft-email":
        con=db(); msg=con.execute("select * from mail where id=?",(args.mail_id,)).fetchone(); con.close()
        if not msg: parser.error("Mail ID not found")
        print(suggest_reply(msg["subject"],msg["body"]))


if __name__=="__main__": main()
