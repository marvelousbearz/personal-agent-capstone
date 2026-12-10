"""Opt-in public-feed functional check; automated feedback is not a user study.

Uses the real production fetcher, verified HTTPS and an allowlist derived from
the explicitly selected feed URLs. No credentials, dependencies or team modules.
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

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--interests", nargs="+", default=["AI", "technology", "research"])
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    scratch = root / "data" / "discover-live-checks"
    scratch.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="live-", dir=scratch)).resolve()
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
    source_path = args.sources.resolve()
    if not source_path.is_relative_to((root / "discover").resolve()) or source_path.suffix != ".json" or not source_path.name.startswith("sources") or source_path.stat().st_size > 100000:
        raise ValueError("Use a bounded sources JSON file inside discover/.")
    source_data = json.loads(source_path.read_text(encoding="utf-8-sig"))
    if not isinstance(source_data, list) or not 1 <= len(source_data) <= 12:
        raise ValueError("Configure one to twelve explicit sources.")
    hosts = {urllib.parse.urlsplit(row["url"]).hostname for row in source_data}
    if not hosts or None in hosts or any(urllib.parse.urlsplit(row["url"]).scheme != "https" for row in source_data):
        raise ValueError("Live checks require explicit public HTTPS feed URLs.")
    approved_addresses = set()
    events, canaries, checks, captures = [], [], [], []
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    def record_event(event):
        event = {"at":dt.datetime.now(dt.timezone.utc).isoformat(), **event}
        events.append(event)
        # Flush each metadata record so an abrupt Windows console stop cannot
        # erase observations made after the initial automated report.
        with (profile / "network_events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=True) + "\n")
    allowed_reads = (root / "discover", profile, Path(sys.base_prefix).resolve())
    def within(path, roots):
        return any(path == base or base in path.parents for base in roots)
    def guard(event, values):
        if event == "socket.getaddrinfo":
            host, port = values[:2]
            if (host, port) != ("127.0.0.1", args.port) and (host not in hosts or port != 443):
                raise PermissionError("DNS destination is outside the live-feed allowlist.")
            record_event({"event": "dns_attempt", "host": host, "port": port})
        if event == "socket.connect":
            address = values[1]
            if (address[0], address[1]) not in approved_addresses:
                raise PermissionError("Connection is outside validated live-feed addresses.")
            record_event({"event": "connect_attempt", "destination": list(address)})
        if event == "socket.bind" and values[1] != ("127.0.0.1", args.port):
            raise PermissionError("Only the selected loopback preview port is allowed.")
        if event in ("socket.sendto", "socket.gethostbyname", "socket.gethostbyaddr", "subprocess.Popen", "os.system", "ctypes.dlopen", "webbrowser.open"):
            raise PermissionError("Additional networking and external execution are disabled.")
        if event == "open" and isinstance(values[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(values[0])).resolve()
            mode, flags = values[1:3]
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if writing and not within(path, (profile,)):
                raise PermissionError("Live-check writes must remain in the isolated profile.")
            if not writing and (not within(path, allowed_reads) or path.name.lower() in ("api.txt", ".env", "qq_mail.json", "google_token.json")):
                raise PermissionError("Private and unrelated file reads are disabled.")
        if event in ("os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.chmod", "os.link", "os.symlink"):
            for value in (values[:2] if event in ("os.rename", "os.link", "os.symlink") else values[:1]):
                if isinstance(value, (str, bytes, os.PathLike)) and not within(Path(os.fsdecode(value)).resolve(), (profile,)):
                    raise PermissionError("Mutations outside the isolated profile are disabled.")
    sys.addaudithook(guard)
    for label, probe in (
        ("unlisted DNS", lambda: socket.getaddrinfo("example.org", 443)),
        ("private connection", lambda: guard("socket.connect", (None, ("127.0.0.1", 1)))),
        ("unrelated read", lambda: (root / "unread_private_probe.txt").read_text()),
        ("outside write", lambda: (root / "blocked_live_probe.txt").write_text("denied")),
    ):
        try:
            probe()
        except PermissionError:
            canaries.append(label)
            continue
        raise RuntimeError("Live-check containment preflight failed.")
    from discover import ingestion
    from discover.contracts import Source
    from discover.service import DiscoverService
    from discover.web import DiscoverWeb, make_server
    from dataclasses import asdict
    sources = [ingestion._source(Source(**row)) for row in source_data]
    source_data = [asdict(source) for source in sources]
    original_resolve = ingestion._resolve_public
    def observed_resolve(host, port, timeout=ingestion.FETCH_TIMEOUT):
        if host not in hosts or port != 443:
            raise ingestion.IngestionError("The live check rejected an unlisted redirect destination.")
        addresses = original_resolve(host, port, timeout)
        approved_addresses.update((row[4][0], row[4][1]) for row in addresses)
        record_event({"event":"dns_validated", "host":host, "addresses":[row[4][0] for row in addresses]})
        return addresses
    ingestion._resolve_public = observed_resolve
    original_request = http.client.HTTPConnection.request
    original_response = http.client.HTTPConnection.getresponse
    def observed_request(connection, method, url, *values, **options):
        if connection.host not in hosts or method != "GET" or connection.port != 443:
            raise PermissionError("Only public feed GET requests are allowed.")
        record_event({"event":"http_request", "host":connection.host, "method":method, "path":url})
        return original_request(connection, method, url, *values, **options)
    def observed_response(connection, *values, **options):
        response = original_response(connection, *values, **options)
        record_event({"event":"http_response", "host":connection.host, "status":response.status,
                       "content_type":response.getheader("Content-Type"), "content_encoding":response.getheader("Content-Encoding"),
                       "server_date":response.getheader("Date")})
        return response
    http.client.HTTPConnection.request = observed_request
    http.client.HTTPConnection.getresponse = observed_response
    original_fetch = ingestion._fetch_public
    def captured_fetch(source):
        payload = original_fetch(source)
        payload_hash = hashlib.sha256(payload).hexdigest()
        filename = "feed-" + hashlib.sha256(source.id.encode()).hexdigest()[:12] + "-" + payload_hash + ".xml"
        destination = profile / filename
        if not destination.exists():
            with destination.open("xb") as stream:
                stream.write(payload)
        captures.append({"source_id":source.id, "url":source.url, "bytes":len(payload),
                         "sha256":hashlib.sha256(payload).hexdigest(), "file":filename})
        with (profile / "captures.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"at":dt.datetime.now(dt.timezone.utc).isoformat(), **captures[-1]}) + "\n")
        return payload
    ingestion._fetch_public = captured_fetch
    service = DiscoverService(profile, interests=tuple(args.interests))
    def now():
        return dt.datetime.now(dt.timezone.utc)
    print(json.dumps({"phase":"started", "profile":str(profile), "hosts":sorted(hosts)}), flush=True)
    # Real source content, automated technical interactions: deliberately ineligible
    # for the prospective study. Keep this lineage separate from real participant use.
    refresh = service.refresh_sources(sources, now(), replay=True)
    initial = service.generate_digest(now())
    print(json.dumps({"phase":"collected", "refresh":refresh, "eligible":len(initial.get("candidates", [])),
                      "selected":len(initial.get("items", [])), "sources":service.get_discover_view(now())["sources"]}), flush=True)
    def check(label, result):
        checks.append({"check":label, "passed":bool(result)})
    if initial.get("snapshot_id") and initial.get("items"):
        snapshot_id = initial["snapshot_id"]
        original_snapshot = service.get_snapshot(snapshot_id)
        before = service.path.read_bytes()
        for _ in range(3):
            service.get_discover_view(now())
        check("Cached reads preserve database bytes", before == service.path.read_bytes())
        check("Top five when five candidates exist", len(initial["items"]) == min(5, len(initial["candidates"])))
        check("No duplicate selected IDs or URLs", len({row["id"] for row in initial["items"]}) == len(initial["items"]) == len({row["url"] for row in initial["items"]}))
        app = DiscoverWeb(service, sources, clock=now)
        item = initial["items"][0]
        common = {"csrf":app.csrf, "id":item["id"], "snapshot_id":snapshot_id}
        status, destination, _ = app.action("/discover/open", dict(common, event_id="live-open"))
        check("Open redirects to the saved public article", status == 303 and destination == item["url"])
        app.action("/discover/feedback", dict(common, action="useful", event_id="live-useful"))
        useful = service.generate_digest(now())
        before_score = next(row["score"] for row in initial["candidates"] if row["id"] == item["id"])
        after_score = next(row["score"] for row in useful["candidates"] if row["id"] == item["id"])
        check("Useful increases the selected article score", after_score > before_score)
        check("Feedback changes the frozen profile version", useful["profile_version"] != initial["profile_version"])
        app.action("/discover/feedback", dict(common, action="skip", event_id="live-skip"))
        check("Skip immediately hides the story", item["id"] not in {row["id"] for row in app.view()["items"]})
        skipped = service.generate_digest(now())
        check("New digest excludes skipped story", item["id"] not in {row["id"] for row in skipped["items"]})
        requests_before_undo = sum(event["event"] == "http_request" for event in events)
        status, _, _ = app.action("/discover/feedback", dict(common, snapshot_id=skipped["snapshot_id"], action="undo", event_id="live-undo"))
        restored = service.get_snapshot()
        check("Undo immediately restores the story after regeneration", status == 303 and any(row["id"] == item["id"] and row["feedback"] == "useful" for row in app.view()["items"]))
        check("Undo appends a cached revision", restored["snapshot_id"] != skipped["snapshot_id"] and restored.get("cached_revision") is True)
        check("Undo does not fetch sources", requests_before_undo == sum(event["event"] == "http_request" for event in events))
        check("Rated snapshot remains immutable", original_snapshot == service.get_snapshot(snapshot_id))
        check("State survives a new service instance", DiscoverService(profile, interests=tuple(args.interests)).get_snapshot()["snapshot_id"] == restored["snapshot_id"])
        feedback_result = {"story_id":item["id"], "url":item["url"], "before_score":before_score, "after_useful_score":after_score}
    else:
        app = DiscoverWeb(service, sources, clock=now)
        feedback_result = None
        check("At least one live eligible article available", False)
    final = service.get_snapshot()
    report = {"schema_version":1, "purpose":"Live public-news technical validation; automated interactions, not a human study",
              "code_sha256":{name:hashlib.sha256((root / "discover" / name).read_bytes()).hexdigest()
                             for name in ("contracts.py", "ingestion.py", "service.py", "web.py", "ui.py", "__main__.py")},
              "phase":"initial_automated_checks", "real_public_sources":True, "automated_interactions":True,
              "study_eligible":False, "replay_flag_reason":"Technical validation lineage; source dates and contents are real and unchanged.",
              "process_id":os.getpid(), "started_at":started, "completed_at":now().isoformat(), "python":sys.version.split()[0],
              "openssl":ssl.OPENSSL_VERSION, "sources":source_data, "refresh":refresh, "source_statuses":app.view()["sources"],
              "captures":captures, "checks":checks, "all_checks_passed":all(row["passed"] for row in checks),
              "all_sources_available":refresh.get("failed_sources") == 0,
              "feedback":feedback_result, "initial_snapshot":initial, "final_snapshot":final,
              "network_events":events, "denial_canaries":canaries,
              "continuous_network_journal":"network_events.jsonl", "continuous_capture_journal":"captures.jsonl",
              "human_observations":0, "paid_api_calls":0,
              "containment":"Python audit guard with explicit feed hosts; not an OS sandbox. Browser traffic is separate."}
    (profile / "live_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=True), encoding="utf-8")
    print(json.dumps({"phase":"finished", "report":str(profile / "live_report.json"),
                      "passed":report["all_checks_passed"], "checks":len(checks)}), flush=True)
    if args.serve:
        server = make_server(app, args.port)
        print(f"Live technical preview: http://127.0.0.1:{args.port}/discover", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
            preview_report = {**report, "phase":"preview_completed", "completed_at":now().isoformat(),
                              "final_snapshot":service.get_snapshot(), "final_view":app.view(),
                              "network_events":events, "captures":captures}
            with (profile / "preview_report.json").open("x", encoding="utf-8") as stream:
                stream.write(json.dumps(preview_report, indent=2, ensure_ascii=True))
    return 0 if report["all_checks_passed"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
