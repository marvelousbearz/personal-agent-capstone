"""Exercise the actual team HTTP server with synthetic data and no credentials.

Unlike the component preview, this imports personal_agent.py and calls serve(0).
Only the registered loopback listener is permitted. Publisher redirects are never
followed. The protected-route comparison uses the pinned original host source.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, ExitStack
import datetime as dt
import hashlib
import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import socket
import sqlite3
import sys
import threading
import traceback
import urllib.parse
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_checks import load_host, setup_guard, write_report


CLOCK = dt.datetime(2026, 12, 9, 0, 0, tzinfo=dt.timezone.utc)


@contextmanager
def running_host(host, guard, stopped):
    """Retain the real Handler and server; capture only the inaccessible handle."""
    ready = threading.Event()
    captured, errors = {}, []

    def factory(address, handler):
        if address != ("127.0.0.1", 0):
            raise AssertionError("The host did not request an ephemeral loopback port.")
        guard.begin_server()
        # HTTPServer asks for its local name. No DNS is needed for test metadata.
        with patch.object(socket, "getfqdn", side_effect=lambda value: value):
            server = ThreadingHTTPServer(address, handler)
        guard.register_server(server)
        captured["server"] = server
        ready.set()
        return server

    def start():
        try:
            host.serve(0)
        except BaseException as exc:
            errors.append(exc)
            ready.set()

    with patch.object(host, "ThreadingHTTPServer", side_effect=factory), \
            patch.object(host, "load_openai_key", side_effect=AssertionError("Credential loader invoked")):
        thread = threading.Thread(target=start, name="synthetic-team-host", daemon=True)
        thread.start()
        try:
            if not ready.wait(5) or errors:
                raise AssertionError("Actual host failed to start: " + str(errors))
            yield captured["server"]
        finally:
            server = captured.get("server")
            if server is not None:
                server.shutdown()
                server.server_close()
            thread.join(timeout=5)
            closed = not thread.is_alive() and (server is None or server.socket.fileno() == -1)
            stopped.append(closed)
            guard.end_server()
            if not closed:
                raise AssertionError("The test server did not stop and close its listener.")
            if errors:
                raise AssertionError("Actual host failed: " + str(errors))


def request(server, method, path, fields=None, headers=None, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    merged = {"Content-Type": "application/x-www-form-urlencoded"}
    merged.update(headers or {})
    if body is None and method == "POST":
        body = urllib.parse.urlencode(fields or {}).encode("utf-8")
    try:
        connection.request(method, path, body=body, headers=merged)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read().decode("utf-8")
    finally:
        connection.close()


def request_headers(server, pairs, body=b"csrf=synthetic-host-csrf"):
    """Send repeated/missing framing headers without a client normalizing them."""
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        connection.putrequest("POST", "/discover/refresh", skip_host=True, skip_accept_encoding=True)
        for name, value in pairs:
            connection.putheader(name, value)
        # Every case using this helper must be rejected from its headers alone.
        # Sending no body also avoids platform-specific resets from unread data.
        connection.endheaders()
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def database_dump(path):
    if not path.exists():
        return None
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as connection:
        return list(connection.iterdump())


def seed_host(host):
    host.now = lambda: CLOCK.astimezone(dt.timezone(dt.timedelta(hours=8)))
    with host.db() as con:
        con.execute("insert into events values(?,?,?,?,?)", (
            "synthetic-event", "Synthetic meeting", "2026-12-09T10:00:00+08:00", "2026-12-09T11:00:00+08:00", "fixture"))
        con.execute("insert into mail values(?,?,?,?,?,?)", (
            "synthetic-mail", "fixture@example.org", "Synthetic payment due", "Due 2026-12-10", CLOCK.isoformat(), "fixture"))
        for kind in ("news", "paper"):
            con.execute("insert into stories values(?,?,?,?,?,?,?)", (
                "synthetic-" + kind, "Synthetic " + kind, "https://example.org/" + kind,
                CLOCK.isoformat(), "fixture", "Synthetic source excerpt", kind))


def synthetic_feed(stamp):
    publication = (stamp - dt.timedelta(hours=1)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    revision = " Updated synthetic evidence." if stamp.date() > CLOCK.date() else ""
    items = "".join(
        f"<item><title>Synthetic AI evaluation report {number}</title>"
        f"<link>https://example.org/story/{number}</link><pubDate>{publication}</pubDate>"
        f"<description>Synthetic source evidence number {number}.{revision}</description></item>"
        for number in range(7 if revision else 6))
    return ("<rss version='2.0'><channel><title>Synthetic News</title>" + items + "</channel></rss>").encode()


def discover_checks(root, guard, check, stopped):
    from discover.integration import _bridges, get_bridge
    _bridges.clear()
    host = load_host(root, guard.scratch / "discover-host", name="http_discover_host")
    seed_host(host)
    profile = {"version": 1, "timezone": "Asia/Singapore", "interests": ["AI evaluation"],
               "sources": [{"id": "synthetic", "name": "Synthetic News", "url": "https://example.org/feed"}]}
    (host.DATA / "discover-profile.json").write_text(json.dumps(profile), encoding="utf-8")
    bridge = get_bridge(host.ROOT)
    service = bridge.service
    clock = [CLOCK]
    bridge.clock = lambda: clock[0]
    fetch_mode = ["success"]
    fetch_calls = []
    original_refresh = service.refresh_sources

    def fetcher(url):
        fetch_calls.append(url)
        if fetch_mode[0] == "failure":
            raise OSError("Synthetic source unavailable")
        return synthetic_feed(clock[0])

    def refresh(sources, stamp):
        return original_refresh(sources, stamp, fetcher=fetcher, replay=True)

    protected = ("db", "build_brief", "fetch_feeds", "sync_apple_calendar", "sync_qq_mail", "sync_gmail",
                 "scheduler", "openai_text", "get_pet", "draw_daily_tarot", "talk_to_pet", "mail_table")
    shared_before = host.DB.read_bytes()
    shared_dump = database_dump(host.DB)
    with ExitStack() as stack:
        sentinels = {name: stack.enter_context(patch.object(host, name,
            side_effect=AssertionError("Discover touched host " + name))) for name in protected}
        stack.enter_context(patch.object(service, "refresh_sources", side_effect=refresh))
        with running_host(host, guard, stopped) as server:
            status, headers, body = request(server, "GET", "/discover")
            check("actual host empty Discover GET", status == 200 and "Start with your sources" in body
                  and "Daybook" in body and "class='brand-name'" in body)
            check("empty GET creates no Discover database and performs no fetch", not service.path.exists() and not fetch_calls)
            check("Discover response headers", headers.get("Referrer-Policy") == "same-origin"
                  and headers.get("Cache-Control") == "no-store" and headers.get("X-Content-Type-Options") == "nosniff")
            status, headers, _ = request(server, "POST", "/discover/refresh", {"csrf": host.CSRF})
            check("actual host refresh redirects to same-server Discover", status == 303 and headers.get("Location") == "/discover")
            first = service.get_snapshot()
            check("real parser and service select five synthetic stories", len(first["items"]) == 5 and len(fetch_calls) == 1)
            saved_bytes = service.path.read_bytes()
            status, _, body = request(server, "GET", "/discover?unused=1")
            check("ready GET renders host navigation and all action routes", status == 200
                  and body.count("aria-current='page'") == 1
                  and all("action='" + path + "'" in body for path in
                          ("/discover/refresh", "/discover/feedback", "/discover/open"))
                  and "action='/refresh'" not in body)
            check("ready GET preserves SQLite bytes", service.path.read_bytes() == saved_bytes and len(fetch_calls) == 1)
            item = first["items"][0]
            form = {"csrf": host.CSRF, "id": item["id"], "snapshot_id": first["snapshot_id"],
                    "event_id": "http-useful", "action": "useful"}
            check("Useful POST", request(server, "POST", "/discover/feedback", form)[0] == 303)
            check("Useful visible on next real GET", "Marked useful" in request(server, "GET", "/discover")[2])
            useful_dump = database_dump(service.path)
            check("repeated Useful event is idempotent", request(server, "POST", "/discover/feedback", form)[0] == 303
                  and database_dump(service.path) == useful_dump)
            form.update(action="skip", event_id="http-skip")
            check("Skip POST", request(server, "POST", "/discover/feedback", form)[0] == 303)
            check("Skip hidden on next view", item["id"] not in {row["id"] for row in bridge.view()["items"]})
            check("refresh after Skip", request(server, "POST", "/discover/refresh", {"csrf": host.CSRF})[0] == 303)
            second = service.get_snapshot()
            check("refresh honors Skip", item["id"] not in {row["id"] for row in second["items"]})
            form.update(action="undo", event_id="http-undo", snapshot_id=second["snapshot_id"])
            before_undo_fetches = len(fetch_calls)
            check("Undo after regeneration", request(server, "POST", "/discover/feedback", form)[0] == 303
                  and item["id"] in {row["id"] for row in bridge.view()["items"]})
            restored = service.get_snapshot()
            check("Undo fetches nothing and preserves old snapshots", len(fetch_calls) == before_undo_fetches
                  and service.get_snapshot(first["snapshot_id"]) == first and service.get_snapshot(second["snapshot_id"]) == second)
            form.update(event_id="http-open", snapshot_id=restored["snapshot_id"], url="https://attacker.example/override")
            status, headers, _ = request(server, "POST", "/discover/open", form)
            check("Open uses stored snapshot URL without following it", status == 303 and headers.get("Location") == item["url"])
            opened_dump = database_dump(service.path)
            check("repeated Open event is idempotent", request(server, "POST", "/discover/open", form)[0] == 303
                  and database_dump(service.path) == opened_dump)

            invalid = [
                ("invalid token", "/discover/refresh", {"csrf": "wrong"}, {}, None, 403),
                ("missing token", "/discover/refresh", {"x": "1"}, {}, None, 403),
                ("non-ASCII token", "/discover/refresh", {"csrf": "é"}, {}, None, 403),
                ("cross-site origin", "/discover/refresh", {"csrf": host.CSRF}, {"Origin": "https://example.org"}, None, 403),
                ("invalid Host", "/discover/refresh", {"csrf": host.CSRF}, {"Host": "example.org"}, None, 403),
                ("repeated fields", "/discover/refresh", None, {}, b"csrf=a&csrf=b", 400),
                ("invalid UTF-8", "/discover/refresh", None, {}, b"csrf=\xff", 400),
                ("invalid length", "/discover/refresh", None, {"Content-Length": "invalid"}, b"x", 400),
                ("negative length", "/discover/refresh", None, {"Content-Length": "-1"}, b"x", 400),
                ("zero length", "/discover/refresh", None, {}, b"", 413),
                ("oversized body", "/discover/refresh", None, {}, b"x" * 10001, 413),
                ("wrong content type", "/discover/refresh", {"csrf": host.CSRF}, {"Content-Type": "application/json"}, None, 415),
                ("too many fields", "/discover/refresh", {str(i): str(i) for i in range(17)}, {}, None, 400),
                ("unknown Discover action", "/discover/unknown", {"csrf": host.CSRF}, {}, None, 404),
                ("query-suffixed action", "/discover/refresh?x=1", {"csrf": host.CSRF}, {}, None, 404),
                ("unknown feedback", "/discover/feedback", {**form, "action": "delete"}, {}, None, 400),
                ("unknown story", "/discover/open", {**form, "id": "missing"}, {}, None, 404),
                ("unknown snapshot", "/discover/feedback", {**form, "action": "useful", "snapshot_id": "missing"}, {}, None, 400),
                ("blank repeated fields", "/discover/refresh", None, {}, b"csrf=&csrf=synthetic-host-csrf", 400),
                ("invalid percent escape", "/discover/refresh", None, {}, b"csrf=%ZZ", 400),
                ("percent-encoded invalid UTF-8", "/discover/refresh", None, {}, b"csrf=%FF", 400),
                ("null origin", "/discover/refresh", {"csrf": host.CSRF}, {"Origin": "null"}, None, 403),
            ]
            before_invalid = database_dump(service.path)
            for label, path, fields, extra, raw, expected in invalid:
                result = request(server, "POST", path, fields, extra, raw)
                check(label + " rejected without writes", result[0] == expected and database_dump(service.path) == before_invalid)
            framed_body = b"csrf=synthetic-host-csrf"
            base_headers = [("Host", f"127.0.0.1:{server.server_port}"), ("Content-Length", str(len(framed_body))),
                            ("Content-Type", "application/x-www-form-urlencoded")]
            malformed_headers = [
                ("repeated Content-Length", base_headers + [("Content-Length", str(len(framed_body)))], 400),
                ("Transfer-Encoding", base_headers + [("Transfer-Encoding", "chunked")], 400),
                ("repeated Host", base_headers + [("Host", f"127.0.0.1:{server.server_port}")], 403),
                ("repeated Origin", base_headers + [("Origin", "http://localhost:1"), ("Origin", "http://localhost:1")], 403),
                ("missing Content-Length", [pair for pair in base_headers if pair[0] != "Content-Length"], 400),
            ]
            for label, pairs, expected in malformed_headers:
                check(label + " rejected without writes", request_headers(server, pairs, framed_body)[0] == expected
                      and database_dump(service.path) == before_invalid)
            check("hostile GET Host rejected", request(server, "GET", "/discover", headers={"Host": "example.org"})[0] == 403)
            check("unknown Discover GET rejected", request(server, "GET", "/discover/unknown")[0] == 404)
            bridge.refresh_lock.acquire()
            try:
                check("concurrent refresh returns 409", request(server, "POST", "/discover/refresh", {"csrf": host.CSRF})[0] == 409)
            finally:
                bridge.refresh_lock.release()
            with patch.object(service, "refresh_sources", side_effect=RuntimeError("synthetic-private-error")):
                status, _, error_body = request(server, "POST", "/discover/refresh", {"csrf": host.CSRF})
                check("unexpected refresh failure is sanitized", status == 503 and "synthetic-private-error" not in error_body)
            check("refresh lock released after failure", not bridge.refresh_lock.locked())
            clock[0] += dt.timedelta(days=1)
            saved_bytes = service.path.read_bytes()
            status, _, stale_body = request(server, "GET", "/discover")
            check("next-date GET is stale and read-only", status == 200 and bridge.view()["status"] == "stale"
                  and service.path.read_bytes() == saved_bytes)
            fetch_mode[0] = "failure"
            before_failure = service.get_snapshot()
            check("failed sources preserve digest", request(server, "POST", "/discover/refresh", {"csrf": host.CSRF})[0] == 303
                  and service.get_snapshot() == before_failure and bridge.view()["sources"][0]["status"] == "error")
            fetch_mode[0] = "success"
            check("next-date retry recovers", request(server, "POST", "/discover/refresh", {"csrf": host.CSRF})[0] == 303
                  and service.get_snapshot()["day"] == "2026-12-10" and bridge.view()["status"] == "ready")
            next_snapshot = service.get_snapshot()
            check("next-date snapshot distinguishes new and updated stories",
                  {"new", "updated"} <= {row["change"] for row in next_snapshot["candidates"]}
                  and next_snapshot["previous_day"] == "2026-12-09")
            status, _, changed_body = request(server, "GET", "/discover")
            check("next-date comparison and updated badges rendered", status == 200 and "Updated source" in changed_body
                  and "yesterday&#x27;s digest" in changed_body)
            for name, sentinel in sentinels.items():
                check("Discover never calls host " + name, sentinel.call_count == 0)
    check("Discover leaves shared database bytes and records unchanged", host.DB.read_bytes() == shared_before
          and database_dump(host.DB) == shared_dump)
    check("host credential paths remain absent", all(not path.exists() for path in (host.KEY_FILE, host.TOKEN, host.QQ_AUTH)))
    return host.TEST_SOURCE_SHA256


def invalid_profile_checks(root, guard, check, stopped):
    from discover.integration import _bridges
    _bridges.clear()
    host = load_host(root, guard.scratch / "invalid-profile-host", name="http_invalid_profile_host")
    seed_host(host)
    profile = host.DATA / "discover-profile.json"
    profile.write_text('{"version":1,"private":"synthetic-private-profile-value"}', encoding="utf-8")
    before = host.DB.read_bytes()
    with patch.object(host, "openai_text", side_effect=AssertionError("Model boundary reached")), \
            running_host(host, guard, stopped) as server:
        status, _, body = request(server, "GET", "/discover")
        check("invalid profile GET returns safe 503", status == 503 and "configuration" in body.lower()
              and "synthetic-private-profile-value" not in body)
        status, _, body = request(server, "POST", "/discover/refresh", {"csrf": host.CSRF})
        check("invalid profile POST returns safe 503", status == 503 and "synthetic-private-profile-value" not in body)
        check("invalid profile requests preserve databases", host.DB.read_bytes() == before
              and not (host.DATA / "discover.sqlite3").exists())
        check("other host page still usable with invalid Discover profile", request(server, "GET", "/learning")[0] == 200)


def normalize_response(response):
    status, headers, body = response
    # Only the random flash token is normalized; page, query, fragment and text remain.
    location = re.sub(r"([?&]notice=)[^&#]+", r"\1<token>", headers.get("Location", ""))
    return status, location, headers.get("Content-Type"), headers.get("Cache-Control"), body


def legacy_observations(root, guard, baseline, stopped):
    name = "baseline" if baseline else "candidate"
    host = load_host(root, guard.scratch / (name + "-legacy"), baseline=baseline, name="http_" + name)
    seed_host(host)
    observations = []
    routes = [
        ("/sync-qq-mail", {"page": "/inbox", "email": "fixture@example.org", "authorization_code": "synthetic-code"}, "sync_qq_mail", "Synthetic mailbox checked"),
        ("/refresh", {"page": "/learning"}, "fetch_feeds", {"items_seen": 2, "feed_errors": []}),
        ("/update", {"page": "/calendar", "month": "2026-12", "day": "2026-12-09"}, "sync_apple_calendar", "Synthetic calendar checked"),
        ("/sync-calendar", {"page": "/calendar"}, "sync_apple_calendar", "Synthetic calendar checked"),
        ("/sync-gmail", {"page": "/inbox"}, "sync_gmail", "Synthetic Gmail checked"),
        ("/draw-tarot", {"page": "/calendar"}, "draw_daily_tarot", {}),
        ("/adopt-pet", {"page": "/", "species": "cat", "name": "Fixture"}, "adopt_pet", "Adopted fixture"),
        ("/pet-chat", {"page": "/", "message": "Synthetic greeting"}, "talk_to_pet", "Synthetic reply"),
        ("/feedback", {"page": "/learning", "id": "synthetic-paper", "choice": "open"}, None, None),
    ]
    with patch.object(host, "openai_text", side_effect=AssertionError("Model boundary reached")), \
            running_host(host, guard, stopped) as server:
        for path in ("/", "/calendar", "/calendar?month=2026-11&day=2026-11-03", "/inbox", "/learning", "/life-admin", "/unknown"):
            observations.append(("GET " + path, normalize_response(request(server, "GET", path))))
        for path, fields, boundary, result in routes:
            with ExitStack() as stack:
                mocked = stack.enter_context(patch.object(host, boundary, return_value=result)) if boundary else None
                response = request(server, "POST", path, {"csrf": host.CSRF, **fields})
                calls = [(list(call.args), call.kwargs) for call in mocked.call_args_list] if mocked else []
                observations.append(("POST " + path, normalize_response(response), calls))
                if response[0] == 303:
                    observations.append(("notice " + path, normalize_response(request(server, "GET", response[1]["Location"]))))
        for path, fields in (("/refresh", {"csrf": "wrong"}), ("/unknown", {"csrf": host.CSRF}),
                             ("/draw-tarot", {"csrf": host.CSRF, "page": "/inbox"}),
                             ("/pet-chat", {"csrf": host.CSRF, "page": "/calendar"})):
            observations.append(("reject " + path, normalize_response(request(server, "POST", path, fields))))
    return observations, database_dump(host.DB), host.TEST_SOURCE_SHA256


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    guard, canaries = setup_guard(root, loopback=True)
    checks, stopped = [], []
    summary = {"synthetic_data": True, "replay": True, "human_observations": 0,
               "paid_calls": 0, "host_source": "actual on-disk personal_agent.py",
               "started_at": dt.datetime.now(dt.timezone.utc).isoformat(), "fixed_clock": CLOCK.isoformat(),
               "checks": checks, "denial_canaries": canaries,
               "containment": "Python audit hooks; one registered loopback port; no external network/subprocess; not an OS sandbox."}
    code_paths = ["personal_agent.py", "discover/integration.py", "discover/web.py", "discover/config.py",
                  "discover/ui.py", "discover/service.py", "discover/ingestion.py", "discover/contracts.py",
                  "discover/tools/run_checks.py", "discover/tools/integration_http_check.py"]
    summary["code_sha256"] = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in code_paths}

    def check(label, passed):
        checks.append({"check": label, "passed": bool(passed)})
        if not passed:
            raise AssertionError(label)

    try:
        summary["host_sha256"] = discover_checks(root, guard, check, stopped)
        invalid_profile_checks(root, guard, check, stopped)
        before, before_db, baseline_hash = legacy_observations(root, guard, True, stopped)
        after, after_db, candidate_hash = legacy_observations(root, guard, False, stopped)
        summary["baseline_sha256"] = baseline_hash
        check("candidate source unchanged across runs", candidate_hash == summary["host_sha256"])
        check("legacy observation count identical", len(before) == len(after))
        for old, new in zip(before, after):
            check("legacy behavior unchanged: " + old[0], old == new)
        check("legacy shared database effects identical", before_db == after_db)
        check("all actual host listeners closed", bool(stopped) and all(stopped))
        check("only reviewed source cache probes denied after preflight",
              all(value == "source.bytecode_cache" for value in guard.denials[guard.preflight_denials:]))
        check("tested code unchanged throughout run", summary["code_sha256"] == {
            name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in code_paths})
        summary["successful"] = True
    except Exception:
        summary["successful"] = False
        summary["error"] = traceback.format_exc()
    summary.update(checks_passed=sum(row["passed"] for row in checks), checks_run=len(checks),
                   completed_at=dt.datetime.now(dt.timezone.utc).isoformat(),
                   stopped_servers=stopped, network_observed=guard.network, blocked_operations=guard.denials)
    report = write_report(args.report, summary, guard)
    print(json.dumps({"successful": summary["successful"], "checks_passed": summary["checks_passed"],
                      "checks_run": len(checks), "report": str(report)}, indent=2))
    if not summary["successful"]:
        print(summary["error"])
    return 0 if summary["successful"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
