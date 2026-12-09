"""Historical public-input collector and isolated replay; never participant data.

New collection is on hold after source-access review; offline validation remains.
Containment is a Python audit guard, not an operating-system sandbox.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import urllib.parse

RESOURCES = {
    "newsletter": "https://www.eff.org/effector/38/20",
    "newsletter_license": "https://www.eff.org/copyright",
    "lecture": "https://ocw.mit.edu/courses/6-034-artificial-intelligence-fall-2010/resources/lecture-1-introduction-and-scope/",
    "transcript": "https://ocw.mit.edu/courses/6-034-artificial-intelligence-fall-2010/c392f6e074945c7488e5835ed9a74b7d_TjZBTDzGeGg.vtt",
    "bbc": "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "guardian": "https://www.theguardian.com/technology/rss",
}
VIDEO_URL = "https://www.youtube.com/watch?v=TjZBTDzGeGg"
CODE_FILES = ("ingestion.py", "tools/source_input_check.py")


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def save_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=True)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("collect", "validate"))
    parser.add_argument("--profile", type=Path)
    args = parser.parse_args()
    if args.mode == "collect":
        parser.error(
            "Collection is on hold after source-access review. These historical fixed-source "
            "collectors must not fetch new inputs. For current permitted feed checks, use "
            "discover/sources.example.json with discover/tools/live_check.py --sources "
            "discover/sources.example.json. The validate mode remains available for existing "
            "captures. See discover/docs/source_access_decision.md.")
    root = Path(__file__).resolve().parents[2]
    scratch = (root / "data" / "discover-input-checks").resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    if args.mode == "collect":
        if args.profile:
            raise ValueError("Collection always creates a fresh isolated profile.")
        profile = Path(tempfile.mkdtemp(prefix="input-", dir=scratch)).resolve()
    else:
        if args.profile is None:
            raise ValueError("Validation requires a previously collected profile.")
        profile = args.profile.resolve()
        if profile.parent != scratch or not profile.name.startswith("input-") or not profile.is_dir():
            raise ValueError("Use an input profile directly under data/discover-input-checks/.")
    retained = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH") if key in os.environ}
    os.environ.clear()
    os.environ.update(retained)
    os.environ.update(HOME=str(profile), USERPROFILE=str(profile), TEMP=str(profile), TMP=str(profile))
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root))
    import email.policy, html.parser, sqlite3, xml.etree.ElementTree, zoneinfo
    try:
        zoneinfo.ZoneInfo("Asia/Singapore")
    except zoneinfo.ZoneInfoNotFoundError:
        pass
    ssl.create_default_context()
    hosts = {urllib.parse.urlsplit(url).hostname for url in RESOURCES.values()} if args.mode == "collect" else set()
    allowed_reads = (root / "discover", profile, Path(sys.base_prefix), Path(sys.executable).parent)
    approved_addresses, events, canaries = set(), [], []
    journal = profile / ("network-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%f") + ".jsonl")

    def within(path, bases):
        return any(path == base or base in path.parents for base in bases)

    def record(event):
        row = {"at": stamp(), **event}
        events.append(row)
        with journal.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(row) + "\n")

    def guard(event, values):
        if event == "socket.getaddrinfo":
            if values[0] not in hosts or values[1] != 443:
                raise PermissionError("DNS outside the selected public-publisher allowlist.")
            record({"event": "dns_attempt", "host": values[0], "port": values[1]})
        if event == "socket.connect":
            if (values[1][0], values[1][1]) not in approved_addresses:
                raise PermissionError("Connection outside validated public addresses.")
            record({"event": "connect_attempt", "destination": list(values[1])})
        if event in ("socket.bind", "socket.sendto", "socket.gethostbyname", "socket.gethostbyaddr",
                     "subprocess.Popen", "os.system", "ctypes.dlopen", "webbrowser.open"):
            raise PermissionError("Listeners, other networking and external execution are disabled.")
        if event == "open" and isinstance(values[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(values[0])).resolve()
            mode, flags = values[1:3]
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if writing and not within(path, (profile,)):
                raise PermissionError("Writes must stay in the isolated input profile.")
            if not writing and (not within(path, allowed_reads) or path.name.lower() in ("api.txt", ".env", "qq_mail.json", "google_token.json")):
                raise PermissionError("Private and unrelated file reads are disabled.")
        if event in ("os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.chmod", "os.link", "os.symlink"):
            for value in (values[:2] if event in ("os.rename", "os.link", "os.symlink") else values[:1]):
                if isinstance(value, (str, bytes, os.PathLike)) and not within(Path(os.fsdecode(value)).resolve(), (profile,)):
                    raise PermissionError("Mutation outside the input profile is disabled.")

    sys.addaudithook(guard)
    for label, probe in (
        ("unlisted DNS", lambda: socket.getaddrinfo("example.org", 443)),
        ("private connection", lambda: guard("socket.connect", (None, ("127.0.0.1", 1)))),
        ("unrelated read", lambda: (root / "unread_private_probe.txt").read_text()),
        ("outside write", lambda: (root / "blocked_input_probe.txt").write_text("denied")),
    ):
        try:
            probe()
        except PermissionError:
            canaries.append(label)
            continue
        raise RuntimeError("Input-check containment preflight failed.")
    collection_code = {name: digest((root / "discover" / name).read_bytes()) for name in CODE_FILES}
    from discover import ingestion
    from discover.contracts import Source
    original_resolve = ingestion._resolve_public

    def observed_resolve(host, port, timeout=ingestion.FETCH_TIMEOUT):
        if host not in hosts or port != 443:
            raise ingestion.IngestionError("Unlisted publisher or redirect destination.")
        addresses = original_resolve(host, port, timeout)
        approved_addresses.update((row[4][0], row[4][1]) for row in addresses)
        record({"event": "dns_validated", "host": host, "addresses": [row[4][0] for row in addresses]})
        return addresses

    ingestion._resolve_public = observed_resolve
    original_request, original_response = http.client.HTTPConnection.request, http.client.HTTPConnection.getresponse

    def observed_request(connection, method, url, *values, **options):
        if connection.host not in hosts or method != "GET" or connection.port != 443:
            raise PermissionError("Only selected publisher HTTPS GET requests are allowed.")
        record({"event": "http_request", "host": connection.host, "method": method, "path": url})
        return original_request(connection, method, url, *values, **options)

    def observed_response(connection, *values, **options):
        response = original_response(connection, *values, **options)
        record({"event": "http_response", "host": connection.host, "status": response.status,
                "content_type": response.getheader("Content-Type"), "server_date": response.getheader("Date")})
        return response

    http.client.HTTPConnection.request, http.client.HTTPConnection.getresponse = observed_request, observed_response
    if args.mode == "validate":
        return validate(profile, root, canaries, events)
    started, captures = stamp(), []
    print(json.dumps({"phase": "collecting", "profile": str(profile)}), flush=True)
    for name, url in RESOURCES.items():
        try:
            payload = ingestion._fetch_public(Source(name, url, name))
            filename = name + "-" + digest(payload) + ".raw"
            with (profile / filename).open("xb") as stream:
                stream.write(payload)
            row = {"id": name, "url": url, "status": "ok", "file": filename,
                   "bytes": len(payload), "sha256": digest(payload), "retrieved_at": stamp()}
        except ingestion.IngestionError as error:
            row = {"id": name, "url": url, "status": "error", "message": str(error), "checked_at": stamp()}
        captures.append(row)
        with (profile / "captures.jsonl").open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(row) + "\n")
        print(json.dumps({"source": name, "status": row["status"], "bytes": row.get("bytes")}), flush=True)
    if any(digest((root / "discover" / name).read_bytes()) != expected for name, expected in collection_code.items()):
        raise RuntimeError("Source code changed during collection; retain captures but rerun with stable code.")
    report = {"started_at": started, "completed_at": stamp(), "captures": captures,
              "code_sha256": collection_code,
              "network_events": events, "denial_canaries": canaries, "human_observations": 0, "paid_api_calls": 0}
    save_json(profile / "collection.json", report)
    print(json.dumps({"report": str(profile / "collection.json"), "all_sources_available": all(row["status"] == "ok" for row in captures)}), flush=True)
    return 0 if all(row["status"] == "ok" for row in captures) else 1


def validate(profile, root, canaries, events):
    import contextlib
    import html.parser
    import io
    import re
    from discover.__main__ import main as cli
    from discover.contracts import Source
    from discover.ingestion import import_newsletter, import_transcript, parse_feed
    from discover.service import DiscoverService
    from discover.ui import standalone_document

    run = Path(tempfile.mkdtemp(prefix="validation-", dir=profile))
    collection_path = profile / "collection.json"
    if collection_path.stat().st_size > 1_000_000:
        raise ValueError("Collection metadata exceeds the limit.")
    collection = json.loads(collection_path.read_text(encoding="utf-8"))
    rows, payloads = {}, {}
    for row in collection["captures"]:
        name = row["id"]
        if name not in RESOURCES or row["url"] != RESOURCES[name] or row["status"] != "ok":
            raise ValueError("The fixed public-source collection is incomplete.")
        path = (profile / row["file"]).resolve()
        if path.parent != profile or path.stat().st_size > 2_000_000:
            raise ValueError("Capture path or size is outside the recorded boundary.")
        payload = path.read_bytes()
        if digest(payload) != row["sha256"] or len(payload) != row["bytes"] or name in rows:
            raise ValueError("Capture integrity or uniqueness check failed.")
        rows[name], payloads[name] = row, payload
    if set(rows) != set(RESOURCES):
        raise ValueError("Missing required public source capture.")

    class IssueBody(html.parser.HTMLParser):
        """Extract the publisher's issue container, never navigation or scripts."""
        void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.stack, self.parts, self.metadata = [], [], []
            self.depth, self.matches = None, 0

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "meta" and any(attrs.get(key, "").lower() in ("datepublished", "article:published_time") for key in ("property", "name", "itemprop")):
                self.metadata.append(attrs.get("content", ""))
            if tag not in self.void:
                self.stack.append(tag)
            if "pane-effector-legacy-issue-body" in attrs.get("class", "").split():
                self.depth, self.matches = len(self.stack), self.matches + 1
            if self.depth is not None and tag in ("br", "p", "div", "li", "h2", "h3", "h5"):
                self.parts.append("\n")

        def handle_endtag(self, tag):
            if tag in self.stack:
                index = len(self.stack) - 1 - self.stack[::-1].index(tag)
                self.stack = self.stack[:index]
                if self.depth is not None and len(self.stack) < self.depth:
                    self.depth = None
            if self.depth is not None and tag in ("p", "div", "li", "h2", "h3", "h5"):
                self.parts.append("\n")

        def handle_data(self, text):
            if self.depth is not None and not any(tag in self.stack for tag in ("script", "style", "template")):
                self.parts.append(text)

    extraction = IssueBody()
    extraction.feed(payloads["newsletter"].decode("utf-8"))
    body = "\n".join(line for line in (" ".join(line.split()) for line in "".join(extraction.parts).splitlines()) if line)
    if extraction.matches != 1 or "EFFector Volume 38, Issue 20" not in body or "Welcome to EFFector" not in body:
        raise ValueError("The publisher issue-body selector no longer matches the expected issue.")
    # The captured publisher page supplies article:published_time, including offset.
    if len(set(extraction.metadata)) != 1:
        raise ValueError("Expected one unambiguous publisher publication timestamp.")
    newsletter_published = dt.datetime.fromisoformat(extraction.metadata[0])
    if newsletter_published.tzinfo is None:
        raise ValueError("The publisher timestamp must include its actual timezone.")
    newsletter_path = run / "effector-38-20.txt"
    newsletter_path.write_text(body, encoding="utf-8", newline="\n")
    checks = []

    def check(label, passed):
        checks.append({"check": label, "passed": bool(passed)})

    lecture = payloads["lecture"].decode("utf-8")
    check("Publisher links the exact YouTube video and English VTT",
          "https://www.youtube.com/embed/TjZBTDzGeGg" in lecture and
          urllib.parse.urlsplit(RESOURCES["transcript"]).path in lecture and 'srclang="en"' in lecture)
    check("Publisher license notices captured", "creativecommons.org/licenses/by/4.0" in payloads["newsletter_license"].decode("utf-8") and
          "creativecommons.org/licenses/by-nc-sa/4.0" in lecture)
    transcript_source = Source("mit-ocw-lecture-1", VIDEO_URL, "MIT OpenCourseWare", "transcript")
    newsletter_source = Source("effector-38-20", RESOURCES["newsletter"], "EFFector Volume 38, Issue 20: Medicare's AI Experiment", "newsletter")
    transcript = import_transcript(payloads["transcript"].decode("utf-8"), transcript_source,
                                   dt.datetime.fromisoformat(rows["transcript"]["retrieved_at"]), "Lecture 1: Introduction and Scope")[0]
    newsletter = import_newsletter(body.encode("utf-8"), newsletter_source,
                                   dt.datetime.fromisoformat(rows["newsletter"]["retrieved_at"]),
                                   published_at=extraction.metadata[0])[0]
    check("Actual VTT imports as transcript speech", transcript.kind == "transcript" and transcript.evidence_kind == "user_provided_transcript" and
          "WEBVTT" not in transcript.excerpt and "-->" not in transcript.excerpt and not re.search(r"\d\d:\d\d\.\d{3}", transcript.excerpt))
    check("Actual issue imports as a newsletter", newsletter.kind == "newsletter" and newsletter.evidence_kind == "user_provided_newsletter" and "Welcome to EFFector" in newsletter.excerpt)
    check("Verified issue publication time preserved; unverified video time remains unknown",
          transcript.published_at is None and dt.datetime.fromisoformat(newsletter.published_at) == newsletter_published)
    check("Excerpt bounds and original permalinks preserved", len(transcript.excerpt) <= 2400 and len(newsletter.excerpt) <= 2400 and
          transcript.url == VIDEO_URL and newsletter.url == RESOURCES["newsletter"])

    data = run / "database"
    commands = []

    def call(arguments, as_of):
        output = io.StringIO()
        argv = ["--data-dir", str(data), "--interests", "AI,technology,research", "--as-of", as_of, *arguments]
        with contextlib.redirect_stdout(output):
            status = cli(argv)
        if status != 0:
            raise RuntimeError("An actual-input Discover CLI command failed.")
        result = json.loads(output.getvalue())
        commands.append({"arguments": argv, "exit_code": status})
        return result

    for name, args in (
        ("newsletter", ["import-newsletter", str(newsletter_path), "--url", newsletter_source.url,
                        "--source-id", newsletter_source.id, "--name", newsletter_source.name,
                        "--published-at", extraction.metadata[0]]),
        ("transcript", ["import-transcript", str(profile / rows["transcript"]["file"]), "--url", VIDEO_URL,
                        "--source-id", transcript_source.id, "--name", transcript_source.name, "--title", transcript.title]),
    ):
        call(args, rows[name]["retrieved_at"])
        call(args, rows[name]["retrieved_at"])
    service = DiscoverService(data, interests=("AI", "technology", "research"))
    for name in ("bbc", "guardian"):
        call(["import-feed", str(profile / rows[name]["file"]), "--url", RESOURCES[name], "--source-id", name, "--name", name.title()], rows[name]["retrieved_at"])
    captured_refreshes = []
    for name in ("bbc", "guardian"):
        source = Source(name, RESOURCES[name], name.title())
        captured_refreshes.append(service.refresh_sources([source], dt.datetime.fromisoformat(rows[name]["retrieved_at"]),
                                                         fetcher=lambda selected: payloads[selected.id], replay=True))
    reference = dt.datetime.fromisoformat(collection["completed_at"])
    initial = service.generate_digest(reference)
    imported_ids = {newsletter.id, transcript.id}
    all_rows = initial["candidates"] + initial["excluded_candidates"]
    check("Repeated real imports retain exactly one row per item", all(sum(row["id"] == value for row in all_rows) == 1 for value in imported_ids))
    check("RSS imports retain newsletter and transcript provenance", all(service.get_article(item.id)["provenance"] == list(item.provenance) for item in (newsletter, transcript)))
    check("Refresh through captured real feeds preserves imported records", all(row["successful_sources"] == 1 for row in captured_refreshes) and
          all(service.get_article(item.id)["fetched_at"] == item.fetched_at for item in (newsletter, transcript)))
    check("Historical issue and unknown-date transcript are truthfully excluded", all(any(row["id"] == value and row["exclusion_reason"] == reason for row in initial["excluded_candidates"])
          for value, reason in ((newsletter.id, "older_than_14_days"), (transcript.id, "missing_or_invalid_publication_time"))))
    check("Real feed evidence still supplies five recommendations", len(initial["items"]) == 5)
    originals = {initial["snapshot_id"]: service.get_snapshot(initial["snapshot_id"])}

    # Actual source times stay untouched; only the application clock is replayed.
    zone = dt.timezone(dt.timedelta(hours=8))
    day = reference.astimezone(zone).date()
    before = dt.datetime.combine(day, dt.time(23, 59, 59), zone)
    midnight = before + dt.timedelta(seconds=1)
    evening = service.generate_digest(before)
    originals[evening["snapshot_id"]] = service.get_snapshot(evening["snapshot_id"])
    database_hash = digest(service.path.read_bytes())
    stale = service.get_discover_view(midnight)
    check("Midnight read is stale without changing saved bytes", stale["status"] == "stale" and stale["snapshot_day"] == day.isoformat() and digest(service.path.read_bytes()) == database_hash)
    check("Stale comparison names the actual digest date", day.isoformat() in stale["comparison_label"] and "yesterday" not in stale["comparison_label"].lower())
    check("Stale host adapter suppresses yesterday novelty", all(not item["new_since_yesterday"] for item in service.legacy_news(midnight)))
    (run / "midnight-view.html").write_text(standalone_document(stale, "technical-check"), encoding="utf-8", newline="\n")
    next_day = service.generate_digest(midnight)
    check("Next local date compares the prior ordinary digest", next_day["comparison_kind"] == "yesterday" and next_day["previous_items"] == evening["items"])
    check("Unchanged real articles keep unchanged content hashes", all(row["change"] == "unchanged" for row in next_day["items"] if row["id"] in {item["id"] for item in evening["items"]}))
    gap = service.generate_digest(midnight + dt.timedelta(days=2))
    check("Missing local days use an explicit prior date", gap["comparison_kind"] == "previous_available" and "yesterday" not in gap["comparison_label"].lower())
    check("Frozen real snapshots remain immutable", all(service.get_snapshot(key) == value for key, value in originals.items()))
    check("Repeated CLI profile survives restart", DiscoverService(data, interests=("AI", "technology", "research")).get_snapshot()["snapshot_id"] == gap["snapshot_id"])
    check("Replay lineage is permanently excluded from a participant study", all(snapshot["replay"] for snapshot in (initial, evening, next_day, gap)))
    check("Offline validation makes no network requests", not events)
    report = {
        "purpose": "Real public-input imports and controlled-clock date validation; not a user study",
        "completed_at": stamp(), "code_sha256": {name: digest((root / "discover" / name).read_bytes()) for name in
            ("ingestion.py", "service.py", "__main__.py", "ui.py", "tools/source_input_check.py")},
        "collection_sha256": digest(collection_path.read_bytes()), "captures": list(rows.values()),
        "imports": [{"id": item.id, "kind": item.kind, "evidence_kind": item.evidence_kind, "source_url": item.url,
                     "published_at": item.published_at, "fetched_at": item.fetched_at, "content_hash": item.content_hash,
                     "excerpt_characters": len(item.excerpt), "provenance": item.provenance} for item in (newsletter, transcript)],
        "preparation": {"newsletter": "Only the official pane-effector-legacy-issue-body text; whitespace normalized, no invented email headers",
                        "newsletter_publication_evidence": {"field": "article:published_time", "value": extraction.metadata[0]},
                        "newsletter_body_sha256": digest(newsletter_path.read_bytes()), "transcript": "Unmodified publisher VTT passed to the production CLI importer",
                        "newsletter_license": RESOURCES["newsletter_license"], "transcript_license": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
                        "transcript_attribution": "Patrick H. Winston, MIT OpenCourseWare, 6.034 Artificial Intelligence, Fall 2010, Lecture 1"},
        "commands": commands, "captured_feed_refreshes": captured_refreshes,
        "refresh_scope": "Production refresh path using captured real payloads and original retrieval times; no new HTTP request",
        "initial_snapshot": initial, "before_midnight": evening, "stale_view": stale,
        "next_day_snapshot": next_day, "gap_snapshot": gap, "checks": checks,
        "all_checks_passed": all(row["passed"] for row in checks), "denial_canaries": canaries,
        "network_requests_during_validation": len(events), "real_wall_clock_rollover_observed": False,
        "source_dates_changed": False, "human_observations": 0, "paid_api_calls": 0, "study_eligible": False,
        "reddit": "RSS retired; no approved API access; live requirement remains unmet",
    }
    save_json(run / "validation.json", report)
    print(json.dumps({"report": str(run / "validation.json"), "passed": report["all_checks_passed"], "checks": len(checks),
                      "failed_checks": [row["check"] for row in checks if not row["passed"]]}), flush=True)
    return 0 if report["all_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
