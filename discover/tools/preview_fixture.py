"""Disposable, synthetic-only loopback preview with no external network access."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import urllib.parse

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--state", choices=("populated", "empty", "sparse", "errors", "stale"), default="populated")
    parser.add_argument("--http-only", action="store_true", help="Exit after loopback smoke checks.")
    args = parser.parse_args()
    started_at = dt.datetime.now(dt.timezone.utc).isoformat()
    root = Path(__file__).resolve().parents[2]
    scratch = root / "data" / "discover-checks"
    scratch.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="preview-fixture-", dir=scratch))
    retained = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH") if key in os.environ}
    os.environ.clear()
    os.environ.update(retained)
    os.environ.update(HOME=str(profile), USERPROFILE=str(profile), TEMP=str(profile), TMP=str(profile))
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root))
    # Load standard-library native helpers before installing the Python-level guard.
    import sqlite3, ssl, email.policy, html.parser, xml.etree.ElementTree, zoneinfo
    try:
        zoneinfo.ZoneInfo("Asia/Singapore")
    except zoneinfo.ZoneInfoNotFoundError:
        pass
    allowed = (root.resolve(), Path(sys.base_prefix).resolve())
    observed = []
    bound_port = None
    def inside(path, bases):
        return any(path == base or base in path.parents for base in bases)
    def guard(event, values):
        if event in ("socket.bind", "socket.connect"):
            address = values[1]
            permitted_port = args.port if event == "socket.bind" else bound_port
            if not isinstance(address, tuple) or address[0] != "127.0.0.1" or address[1] != permitted_port:
                raise PermissionError("Only the local fixture server is allowed.")
            observed.append({"event": event, "address": list(address)})
        if event in ("socket.sendto", "socket.gethostbyname", "socket.gethostbyaddr"):
            raise PermissionError("External datagrams and legacy DNS are disabled.")
        if event == "socket.getaddrinfo" and values[0] != "127.0.0.1":
            raise PermissionError("External DNS is disabled.")
        if event in ("subprocess.Popen", "os.system", "ctypes.dlopen", "webbrowser.open"):
            raise PermissionError("External execution is disabled.")
        if event == "open" and isinstance(values[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(values[0])).resolve()
            mode, flags = values[1:3]
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if not inside(path, (profile,)) and (writing or not inside(path, allowed) or path.name.lower() in ("api.txt", ".env", "qq_mail.json", "google_token.json")):
                raise PermissionError("Preview file access is restricted.")
        if event in ("os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.chmod", "os.link", "os.symlink"):
            targets = values[:2] if event in ("os.rename", "os.link", "os.symlink") else values[:1]
            for value in targets:
                if isinstance(value, (str, bytes, os.PathLike)) and not inside(Path(os.fsdecode(value)).resolve(), (profile,)):
                    raise PermissionError("Preview mutations are restricted.")
    sys.addaudithook(guard)
    canaries = []
    for label, probe in (("external DNS denied", lambda: socket.getaddrinfo("example.org", 443)),
                         ("outside-profile write denied", lambda: (root / "blocked_preview_probe.txt").write_text("denied")),
                         ("outside-scope read denied", lambda: (root.parent / "unread_private_probe.txt").read_text()),
                         ("unrelated loopback connection denied", lambda: guard("socket.connect", (None, ("127.0.0.1", 1))))):
        try:
            probe()
        except PermissionError:
            canaries.append({"check": label, "passed": True})
            continue
        raise RuntimeError("Preview containment failed.")
    from discover.contracts import Article, RefreshBatch, SourceStatus
    from discover.service import DiscoverService
    from discover.web import DiscoverWeb, make_server
    now = dt.datetime.now(dt.timezone.utc)
    service = DiscoverService(profile)
    titles = (
        "A practical checklist for evaluating AI agents",
        "How students can compare answers against source evidence",
        "Building a more reliable daily reading habit",
        "A new approach to multimodal classroom tools",
        "What changed in open research this week",
        "Designing useful feedback for personal assistants",
    )
    if args.state != "empty":
        rows = [Article(f"fixture-{i}", title, f"https://example.org/story/{i}", "fixture", "Synthetic research feed",
            "https://example.org/feed", (now-dt.timedelta(hours=i+1)).isoformat(), now.isoformat(),
            "Synthetic UI fixture. This excerpt demonstrates traceable source evidence and is not a real news claim.",
            hashlib.sha256(title.encode()).hexdigest(), provenance=("https://example.org/feed",))
            for i, title in enumerate(titles)]
        if args.state == "sparse":
            rows = rows[:2]
        service.ingest(RefreshBatch(rows, [SourceStatus("fixture", "Synthetic research feed", "https://example.org/feed", "ok", now.isoformat(), len(rows), "Synthetic fixture loaded.")]), now, replay=True)
        service.generate_digest(now, replay=True)
        if args.state == "errors":
            service.ingest(RefreshBatch([], [SourceStatus("fixture", "Synthetic research feed", "https://example.org/feed", "error", now.isoformat(), 0, "Synthetic source failure.")]), now)
    clock = now + dt.timedelta(days=2) if args.state == "stale" else now
    app = DiscoverWeb(service, sources=(), clock=lambda: clock)
    server = make_server(app, args.port)
    bound_port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    def request(method, path="/discover", fields=None, extra=None):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        headers.update(extra or {})
        body = urllib.parse.urlencode(fields or {}) if method == "POST" else None
        conn.request(method, path, body, headers)
        response = conn.getresponse()
        result = response.status, dict(response.getheaders()), response.read().decode()
        conn.close()
        return result
    checks = []
    def check(name, actual, expected):
        assert actual == expected, (name, actual, expected)
        checks.append({"check": name, "passed": True})
    before = service.path.read_bytes() if service.path.exists() else None
    get_status, get_headers, get_html = request("GET")
    check("cached GET", get_status, 200)
    check("same-origin form policy", get_headers.get("Referrer-Policy"), "same-origin")
    if args.state == "empty":
        check("first-run text", "Your first digest starts here" in get_html, True)
    elif args.state == "sparse":
        check("honest sparse count", "2 of 5 stories" in get_html, True)
    elif args.state == "errors":
        check("source failure remains visible", "Synthetic source failure." in get_html, True)
    elif args.state == "stale":
        check("cached reading heading", "Saved reading" in get_html, True)
    after = service.path.read_bytes() if service.path.exists() else None
    check("GET leaves database unchanged", before == after, True)
    check("reject invalid Host", request("GET", extra={"Host": "evil.example"})[0], 403)
    check("reject invalid Origin", request("POST", "/discover/refresh", {}, {"Origin": "https://evil.example"})[0], 403)
    check("reject non-ASCII CSRF", request("POST", "/discover/refresh", {"csrf": chr(233)})[0], 403)
    check("unknown route", request("GET", "/unrecognized")[0], 404)
    if args.state == "populated":
        snapshot = service.get_snapshot()
        item = snapshot["items"][0]
        fields = {"csrf": app.csrf, "id": item["id"], "snapshot_id": snapshot["snapshot_id"], "event_id": "fixture-useful", "action": "useful"}
        check("Useful POST with local Origin", request("POST", "/discover/feedback", fields, {"Origin": f"http://127.0.0.1:{server.server_port}"})[0], 303)
        fields.update(event_id="fixture-skip", action="skip")
        check("Skip POST", request("POST", "/discover/feedback", fields)[0], 303)
        check("Skip hides selected item", item["id"] not in {row["id"] for row in app.view()["items"]}, True)
        fields.update(event_id="fixture-undo", action="undo")
        check("Undo POST", request("POST", "/discover/feedback", fields)[0], 303)
        check("Undo restores selected item", item["id"] in {row["id"] for row in app.view()["items"]}, True)
        fields.update(event_id="fixture-open")
        status, headers, _ = request("POST", "/discover/open", fields)
        check("Open POST", status, 303)
        check("Open uses stored destination without fetching it", headers.get("Location"), item["url"])
    report = {"synthetic": True, "not_user_evaluation": True, "state": args.state, "checks": checks,
              "process_id": os.getpid(), "started_at": started_at, "completed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
              "network_observed": observed, "denial_canaries": canaries, "containment": "Python audit guard; fixture loopback port only; not an OS sandbox.", "profile": str(profile)}
    (profile / "http_smoke.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"url": f"http://127.0.0.1:{server.server_port}/discover", "state": args.state, "checks_passed": len(checks), "report": str(profile / "http_smoke.json")}), flush=True)
    if args.http_only:
        server.shutdown()
        server.server_close()
        return
    try:
        thread.join()
    except KeyboardInterrupt:
        server.shutdown()
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
