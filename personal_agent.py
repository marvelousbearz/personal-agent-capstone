"""Local-first Personal Agent. Calendar sync only reads; proposals remain local."""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import email
import email.utils
import hashlib
import html
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from email import policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DB = DATA / "agent.sqlite3"
TOKEN = DATA / "google_token.json"
CONFIG = DATA / "config.json"
CSRF = secrets.token_urlsafe(32)
SCOPES = "https://www.googleapis.com/auth/gmail.readonly"
DATE_RE = re.compile(r"\b(20\d{2}[-/](?:0?[1-9]|1[0-2])[-/](?:[0-2]?\d|3[01]))\b")
KEYWORDS = ("deadline", "due", "submit", "payment", "renew", "expiry", "expire", "appointment", "截止", "到期", "缴费", "提交")


def config():
    base = json.loads((ROOT / "config.example.json").read_text())
    if CONFIG.exists():
        base.update(json.loads(CONFIG.read_text()))
    return base


def db():
    DATA.mkdir(mode=0o700, exist_ok=True)
    DATA.chmod(0o700)
    con = sqlite3.connect(DB)
    DB.chmod(0o600)
    con.row_factory = sqlite3.Row
    con.executescript("""
    create table if not exists events(id text primary key,title text,start text,end text,source text);
    create table if not exists mail(id text primary key,sender text,subject text,body text,received text,source text);
    create table if not exists stories(id text primary key,title text,url text,published text,source text,summary text,kind text);
    create table if not exists feedback(id text primary key,choice text,at text);
    create table if not exists briefs(day text primary key,body text,created text);
    create table if not exists proposals(id text primary key,kind text,payload text,status text);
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
    ids = google_get("gmail/v1/users/me/messages", {"maxResults": 100, "q": "newer_than:30d"}).get("messages", [])
    for item in ids:
        msg = google_get(f"gmail/v1/users/me/messages/{item['id']}", {"format": "full"})
        heads = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
        body = mail_body(msg.get("payload", {})) or msg.get("snippet", "")
        received = dt.datetime.fromtimestamp(int(msg["internalDate"])/1000, dt.timezone.utc).isoformat()
        con.execute("insert or replace into mail values(?,?,?,?,?,?)", (item["id"], heads.get("from", ""), heads.get("subject", ""), body[:20000], received, "Gmail")); nmail += 1
    con.commit(); con.close()
    return f"Synced {nmail} recent emails (read-only)."


def sync_apple_calendar():
    if sys.platform != "darwin":
        raise RuntimeError("Apple Calendar sync requires macOS; use import-ics elsewhere")
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + dt.timedelta(days=8)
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
        con.execute("delete from events where source like 'Apple Calendar:%'")
        con.executemany("insert into events values(?,?,?,?,?)", prepared)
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
    con.commit(); con.close(); return len(paths)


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
    con.commit(); con.close()
    return {"items_seen": count, "feed_errors": errors}


def mail_analysis(row):
    text = row["subject"] + " " + row["body"]
    dates = []
    for hit in DATE_RE.findall(text):
        try: dates.append(dt.date.fromisoformat(hit.replace("/", "-")))
        except ValueError: pass
    for month, day, year in re.findall(r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+(\d{1,2}),?\s+(20\d{2})\b", text, re.I):
        try: dates.append(dt.datetime.strptime(f"{month[:3]} {day} {year}", "%b %d %Y").date())
        except ValueError: pass
    keyword = any(k in text.lower() for k in KEYWORDS)
    urgent = any(k in text.lower() for k in ("reply", "respond", "confirm", "回复", "确认"))
    category = "reply" if urgent else "action" if keyword or dates else "ignore"
    return {"category": category, "dates": sorted(set(dates)), "uncertain": keyword and not dates}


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


def plan_day(events, deadlines, day):
    tz = ZoneInfo(config()["timezone"])
    busy = []
    for e in events:
        try:
            s, t = iso(e["start"]), iso(e["end"])
            if s.date() <= day < t.date() or s.date() == day:
                busy.append((s, t))
        except (ValueError, TypeError): pass
    busy.sort()
    blocks = []
    def add(kind, hour, duration):
        start = dt.datetime.combine(day, dt.time(hour), tz)
        stop = start + dt.timedelta(hours=duration)
        if any(start < e and stop > s for s,e in busy): return False
        busy.append((start,stop)); blocks.append({"kind":kind,"start":start.isoformat(),"end":stop.isoformat()}); return True
    study_hours = 0
    for hour in (9, 11, 14, 16):
        if study_hours >= int(config()["deep_work_hours_per_day"]): break
        if add("Study / deep work",hour,2): study_hours += 2
    if day.weekday() in config().get("exercise_days", []):
        for hour in (18, 7, 20):
            if add("Exercise", hour, 1): break
    return sorted(blocks,key=lambda b:b["start"])


def build_brief(day=None, use_ai=False):
    day = day or now().date(); con = db()
    old_row = con.execute("select body from briefs where day=?", (day.isoformat(),)).fetchone()
    old = json.loads(old_row["body"]) if old_row else {}
    events = [dict(x) for x in con.execute("select * from events")]
    mails = [dict(x) for x in con.execute("select * from mail")]
    due = []
    for row in mails:
        a = mail_analysis(row)
        for date in a["dates"]:
            if day <= date <= day + dt.timedelta(days=7):
                due.append({"date":date.isoformat(), "title":row["subject"], "source":row["source"], "mail_id":row["id"], "category":a["category"]})
    due.sort(key=lambda x:x["date"])
    today_events = [e for e in events if iso(e["start"]).date() == day]
    news, papers = choose_stories(con,"news"), choose_stories(con,"paper")
    interests = config().get("learning_interests", [])
    papers.sort(key=lambda p: sum(t.lower() in p["title"].lower() for t in interests),reverse=True)
    plan = plan_day(events,due,day)
    clashes = []
    for d in due:
        if any(iso(e["start"]).date().isoformat() == d["date"] for e in events): clashes.append(d["title"])
    reminders = [d for d in due if any(k in d["title"].lower() for k in ("bill","renew","expiry","insurance","passport","subscription","账单","续费","到期"))]
    brief = {"day":day.isoformat(),"events":today_events,"due":due,"news":news,"learning":papers[:3],"plan":plan,"clashes":clashes,"reminders":reminders,"counts":{"mail":len(mails),"calendar":len(events)}}
    evidence = {"events": today_events, "due": due, "learning": papers[:3], "plan": plan}
    brief["evidence_hash"] = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    if old.get("evidence_hash") == brief["evidence_hash"] and old.get("agent", {}).get("status") == "ready":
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
        "input": json.dumps({"day": brief["day"], "items": items, "available_time_blocks": brief["plan"][:4]}, ensure_ascii=False),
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
    if not key: return "Add OPENAI_API_KEY (a newly rotated key) to enable a draft reply."
    payload = {"model":os.environ.get("OPENAI_MODEL","gpt-6.2-sol"),"instructions":f"Draft an email reply in this voice: {config().get('reply_voice','concise and polite')}. Do not invent facts, dates or commitments. Return only the draft. This is a proposal; the app never sends mail.","input":f"Subject: {subject}\nMessage: {body[:4000]}"}
    return openai_text(payload)


STYLE = """body{font:16px system-ui;max-width:900px;margin:32px auto;padding:0 20px;color:#1c2430;background:#f7f9fc}h1{font-size:2rem}h2{font-size:1.2rem;margin-top:30px}.hero,.card{background:white;border:1px solid #dfe5ee;border-radius:14px;padding:20px;margin:12px 0;box-shadow:0 2px 10px #10182808}.hero{background:#eaf3ff}.muted{color:#596579}.tag{display:inline-block;background:#dceaff;border-radius:20px;padding:3px 9px;font-size:.8rem}a{color:#165abc}button{background:#165abc;color:white;border:0;border-radius:8px;padding:8px 12px;cursor:pointer}.update{font-size:1.05rem;padding:12px 22px;background:#0b7051}.update:disabled{opacity:.6;cursor:wait}form{display:inline}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px}details{margin:10px 0}small{color:#596579}li{margin:7px 0}textarea{width:95%;min-height:120px}"""


def render(brief, notice=""):
    esc = html.escape
    day = brief["day"]
    agent = brief.get("agent", {})
    if agent.get("status") == "ready":
        agent_html = (f"<p><strong>Agent priority:</strong> {esc(agent['priority_title'])}</p>"
                      f"<p>{esc(agent['next_step'])}</p><small>{esc(agent['reason'])} · Source: {esc(agent['source'])}</small>")
    elif agent.get("status") == "needs_update":
        agent_html = "<p class='muted'>Click Update to get an AI priority from today's calendar and deadlines.</p>"
    elif agent.get("status") == "not_configured":
        agent_html = "<p class='muted'>AI priority is off. Configure OPENAI_API_KEY to enable it.</p>"
    elif agent.get("status") == "no_data":
        agent_html = "<p class='muted'>No calendar or deadline item is available for the AI to rank.</p>"
    else:
        agent_html = "<p class='muted'>AI priority is temporarily unavailable; source data remains below.</p>"
    lead = f"{len(brief['events'])} calendar events · {len(brief['due'])} upcoming deadlines · {len(brief['news'])} news items"
    def lines(items, fmt): return "".join(f"<li>{fmt(x)}</li>" for x in items) or "<li class='muted'>No items yet</li>"
    events = lines(brief["events"], lambda x: esc(iso(x["start"]).strftime("%H:%M")+" "+x["title"]))
    due = lines(brief["due"], lambda x: esc(x["date"]+" · "+x["title"]+" ("+x["source"]+")"))
    news = lines(brief["news"], lambda x: f"<a href='{esc(x['url'],quote=True)}' target='_blank' rel='noopener'>{esc(x['title'])}</a> <small>{'New since yesterday · ' if x['new_since_yesterday'] else ''}{esc(x['source'])}</small> <form method='post' action='/feedback'><input type='hidden' name='csrf' value='{CSRF}'><input type='hidden' name='id' value='{esc(x['id'])}'><button name='choice' value='open'>Useful</button> <button name='choice' value='skip'>Skip</button></form>")
    learning = lines(brief["learning"], lambda x: f"<a href='{esc(x['url'],quote=True)}' target='_blank' rel='noopener'>{esc(x['title'])}</a><br><small>Read abstract → reproduce one idea → note one limitation</small>")
    plan = lines(brief["plan"], lambda x: esc(x["start"][11:16]+"–"+x["end"][11:16]+" "+x["kind"]))
    return f"""<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Personal Agent</title><style>{STYLE}</style><body><h1>Good morning, {esc(config()['name'])}</h1><div class='hero'><span class='tag'>{esc(day)}</span><h2>Your day at a glance</h2><p>{esc(lead)}</p><p>Next due: {esc(brief['due'][0]['date']+' '+brief['due'][0]['title']) if brief['due'] else 'Nothing detected'}</p><p>Suggested focus: {esc(brief['plan'][0]['start'][11:16]+' '+brief['plan'][0]['kind']) if brief['plan'] else 'No free block found'}</p>{agent_html}</div><p role='status'>{esc(notice)}</p><form method='post' action='/update' onsubmit="const b=this.querySelector('button');b.disabled=true;b.textContent='Updating…'"><input type='hidden' name='csrf' value='{CSRF}'><button class='update' type='submit' title='Read Apple Calendar and refresh the brief'>Update</button></form> <small>Reads Apple Calendar and requests an AI priority when configured</small> <form method='post' action='/refresh'><input type='hidden' name='csrf' value='{CSRF}'><button>Refresh feeds</button></form> <form method='post' action='/sync-gmail'><input type='hidden' name='csrf' value='{CSRF}'><button>Sync Gmail (optional)</button></form><div class='grid'><section class='card'><h2>Calendar</h2><ul>{events}</ul></section><section class='card'><h2>Deadlines & inbox</h2><ul>{due}</ul><details><summary>All mail triage</summary>{mail_table()}</details></section></div><section class='card'><h2>News digest</h2><ul>{news}</ul></section><section class='card'><h2>AI learning radar</h2><p>Suggested path for {esc(config()['learning_level'])}: read a relevant paper, reproduce one idea, note a limitation.</p><ul>{learning}</ul></section><div class='grid'><section class='card'><h2>Suggested time blocks</h2><p class='muted'>Suggestions only. No calendar changes are made.</p><ul>{plan}</ul></section><section class='card'><h2>Life admin</h2><ul>{lines(brief['reminders'],lambda x:esc(x['date']+' '+x['title']))}</ul><h2>Busy deadline days to review</h2><ul>{lines(brief['clashes'],esc)}</ul></section></div><small>Local demo · Calendar sync only reads; Gmail scope is read-only · Dates from mail are candidates for your review.</small></body></html>"""


def mail_table():
    con = db(); rows = con.execute("select * from mail order by received desc limit 30").fetchall(); con.close()
    return "<ul>" + "".join(f"<li><b>{html.escape(mail_analysis(x)['category'])}</b> {html.escape(x['subject'])} <small>{html.escape(x['sender'])}</small></li>" for x in rows) + "</ul>"


def serve(port):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, code, body):
            raw=body.encode(); self.send_response(code); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(raw))); self.send_header("Cache-Control","no-store"); self.end_headers(); self.wfile.write(raw)
        def do_GET(self):
            if self.path != "/": return self.respond(404,"Not found")
            self.respond(200,render(build_brief()))
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length > 10000: return self.respond(413,"Too large")
            form=urllib.parse.parse_qs(self.rfile.read(length).decode())
            if form.get("csrf", [""])[0] != CSRF: return self.respond(403,"Invalid request token")
            try:
                if self.path == "/refresh":
                    result=fetch_feeds(); note=f"Feeds checked: {result['items_seen']} items; {len(result['feed_errors'])} source errors"
                elif self.path in ("/update", "/sync-calendar"): note=sync_apple_calendar()
                elif self.path == "/sync-gmail": note=sync_gmail()
                elif self.path == "/feedback":
                    con=db(); sid=form.get("id",[""])[0]; choice=form.get("choice",[""])[0]
                    if choice not in ("open","skip") or not con.execute("select 1 from stories where id=?",(sid,)).fetchone(): raise ValueError("Invalid feedback")
                    con.execute("insert or replace into feedback values(?,?,?)",(sid,choice,now().isoformat())); con.commit(); con.close(); note="Feedback saved"
                else: return self.respond(404,"Not found")
            except Exception as exc: note=f"Action failed: {exc}"
            self.respond(200,render(build_brief(use_ai=self.path in ("/update", "/sync-calendar")),note))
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
                fetch_feeds(); build_brief(use_ai=True); print("Generated",stamp.date())
            except Exception as exc: print("Brief generation failed:",exc)
        time.sleep(30)


def seed_demo():
    con=db(); d=now().date(); tz=ZoneInfo(config()["timezone"])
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
    sub.add_parser("connect-gmail"); sub.add_parser("sync-gmail"); sub.add_parser("sync-apple-calendar"); sub.add_parser("refresh"); sub.add_parser("schedule"); sub.add_parser("seed-demo")
    b=sub.add_parser("brief"); b.add_argument("--ai", action="store_true", help="Generate a grounded AI priority when OPENAI_API_KEY is configured")
    s=sub.add_parser("serve"); s.add_argument("--port",type=int,default=8765)
    p=sub.add_parser("import-ics"); p.add_argument("path")
    p=sub.add_parser("import-eml"); p.add_argument("path")
    p=sub.add_parser("draft-email"); p.add_argument("mail_id")
    args=parser.parse_args()
    if args.command=="connect-gmail": connect_gmail()
    elif args.command=="sync-gmail": print(sync_gmail())
    elif args.command=="sync-apple-calendar": print(sync_apple_calendar())
    elif args.command=="refresh": print(fetch_feeds())
    elif args.command=="brief": print(json.dumps(build_brief(use_ai=args.ai),ensure_ascii=False,indent=2))
    elif args.command=="schedule": scheduler()
    elif args.command=="serve": serve(args.port)
    elif args.command=="seed-demo": seed_demo()
    elif args.command=="import-ics": print(import_ics(args.path),"events imported")
    elif args.command=="import-eml": print(import_eml(args.path),"messages imported")
    elif args.command=="draft-email":
        con=db(); msg=con.execute("select * from mail where id=?",(args.mail_id,)).fetchone(); con.close()
        if not msg: parser.error("Mail ID not found")
        print(suggest_reply(msg["subject"],msg["body"]))


if __name__=="__main__": main()
