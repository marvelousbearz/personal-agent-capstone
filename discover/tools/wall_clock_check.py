"""Bounded, real-clock Discover daily --once validation with synthetic RSS.

Run once to observe an actual next-minute due transition, then invoke --resume
with its printed profile in a NEW Python process. No clock patch, API key, host
configuration, listener, subprocess or permanent scheduler is used.
"""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout, redirect_stderr
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import sys
import tempfile
import time
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_checks import TestGuard


PURPOSE = "Discover real-clock scheduling technical validation"
ZONE = "Asia/Singapore"
MAX_SECONDS = 120
CODE_PATHS = ("discover/__main__.py", "discover/config.py", "discover/contracts.py",
              "discover/ingestion.py", "discover/service.py", "discover/sources.example.json",
              "discover/tools/run_checks.py", "discover/tools/wall_clock_check.py")


def now():
    return dt.datetime.now(dt.timezone.utc)


def next_minute(local):
    target = (local + dt.timedelta(minutes=1)).replace(second=0, microsecond=0)
    if target.date() != local.date():
        raise ValueError("This bounded check does not cross a calendar date; rerun after midnight.")
    return target


class ScheduleGuard(TestGuard):
    def __init__(self, root, profile):
        super().__init__(root, profile)
        self.events = []


def install_guard(root, profile):
    retained = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH") if key in os.environ}
    os.environ.clear()
    os.environ.update(retained)
    os.environ.update(HOME=str(profile), USERPROFILE=str(profile), TEMP=str(profile), TMP=str(profile))
    tempfile.tempdir = str(profile)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root))
    import email.policy, html.parser, urllib.request, xml.etree.ElementTree, zoneinfo
    try:
        zoneinfo.ZoneInfo(ZONE)
    except zoneinfo.ZoneInfoNotFoundError:
        pass
    ssl.create_default_context()
    guard = ScheduleGuard(root, profile)
    sys.addaudithook(guard)
    canaries = []
    for label, operation in (
        ("unlisted DNS", lambda: socket.getaddrinfo("example.org", 443)),
        ("unvalidated connection", lambda: guard("socket.connect", (None, ("127.0.0.1", 1)))),
        ("listener", lambda: guard("socket.bind", (None, ("127.0.0.1", 0)))),
        ("private file read", lambda: (root / "data" / "unread_private_probe.txt").read_text()),
        ("outside write", lambda: (root / "blocked_schedule_probe.txt").write_text("denied")),
        ("outside SQLite", lambda: sqlite3.connect(root / "blocked_schedule_probe.sqlite3")),
        ("subprocess", lambda: guard("subprocess.Popen", ())),
    ):
        try:
            operation()
        except PermissionError:
            canaries.append(label)
        else:
            raise RuntimeError("Containment preflight failed: " + label)
    guard.preflight_denials = len(guard.denials)
    return guard, canaries


def inject_synthetic_transport(captures):
    """Change only the fetcher/replay inputs; preserve the production time/lease."""
    from discover.service import DiscoverService
    original_refresh = DiscoverService.refresh_sources

    def refresh(service, sources, as_of, fetcher=None, replay=False, _lease=None):
        def fixture(source):
            if source.id != "synthetic-schedule" or source.url != "https://example.org/synthetic-schedule":
                raise ValueError("Unexpected source in synthetic scheduling check.")
            published = (as_of - dt.timedelta(minutes=1)).strftime("%a, %d %b %Y %H:%M:%S GMT")
            items = "".join(f"<item><title>Synthetic scheduling report {number}</title>"
                            f"<link>https://example.org/synthetic-story/{number}</link><pubDate>{published}</pubDate>"
                            f"<description>Artificial technical fixture number {number}.</description></item>"
                            for number in range(6))
            payload = ("<rss version='2.0'><channel><title>Synthetic scheduling fixture</title>" + items + "</channel></rss>").encode()
            captures.append({"source_id": source.id, "url": source.url, "generated_at": now().isoformat(),
                             "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest(), "synthetic": True})
            return payload
        return original_refresh(service, sources, as_of, fetcher=fixture, replay=True, _lease=_lease)

    DiscoverService.refresh_sources = refresh


def fingerprints(root):
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in CODE_PATHS}


def cli_once(profile, brief_time):
    from discover.__main__ import main
    output, errors = io.StringIO(), io.StringIO()
    began = now()
    with redirect_stdout(output), redirect_stderr(errors):
        result = main(["--data-dir", str(profile), "--timezone", ZONE, "--interests", "AI,technology,research",
                       "daily", "--time", brief_time, "--once"])
    ended = now()
    if result != 0:
        raise RuntimeError("Production daily --once returned a nonzero exit code.")
    payload = json.loads(output.getvalue())
    return {"called_at": began.isoformat(), "returned_at": ended.isoformat(),
            "exit_code": result, "result": payload}


def database_summary(profile):
    database = profile / "discover.sqlite3"
    if not database.exists():
        return {"exists": False, "scheduled_runs": [], "snapshots": 0}
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        return {"exists": True, "sha256": hashlib.sha256(database.read_bytes()).hexdigest(),
                "scheduled_runs": [dict(row) for row in con.execute(
                    "SELECT day,status,attempted_at,snapshot_id FROM scheduled_runs ORDER BY day")],
                "snapshots": con.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]}


def first_phase(root, profile, guard, report, check):
    from discover.service import DiscoverService, resolve_timezone
    captures = []
    report["captures"] = captures
    inject_synthetic_transport(captures)
    settings = {"version": 1, "timezone": ZONE, "interests": ["AI", "technology", "research"],
                "sources": [{"id": "synthetic-schedule", "name": "Synthetic scheduling fixture",
                             "url": "https://example.org/synthetic-schedule", "kind": "feed"}]}
    (profile / "discover-profile.json").write_text(json.dumps(settings), encoding="utf-8")
    started_monotonic = time.monotonic()
    local = now().astimezone(resolve_timezone(ZONE))
    target = next_minute(local)
    # If launched in the final fraction of a minute, fail explicitly instead of
    # relabelling an already-due first call as a before-due observation.
    if (target - local).total_seconds() < 2:
        raise ValueError("Less than two seconds remain before the next minute; rerun shortly.")
    brief_time = target.strftime("%H:%M")
    plan = {"purpose": PURPOSE, "process_id": os.getpid(), "created_at": now().isoformat(),
            "timezone": ZONE, "target_local": target.isoformat(), "brief_time": brief_time,
            "code_sha256": report["code_sha256"], "study_eligible": False}
    (profile / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    report.update(target_local=target.isoformat(), target_utc=target.astimezone(dt.timezone.utc).isoformat(),
                  brief_time=brief_time, process_id=os.getpid())
    before = cli_once(profile, brief_time)
    report["before_due"] = before
    check("real CLI before due returns not_due", before["result"]["status"] == "not_due")
    check("before-due call creates no database or network request", not (profile / "discover.sqlite3").exists()
          and not guard.events)
    print(json.dumps({"phase": "waiting_for_real_minute", "profile": str(profile),
                      "now_utc": now().isoformat(), "target_local": target.isoformat()}), flush=True)
    while now() < target:
        if time.monotonic() - started_monotonic > MAX_SECONDS:
            raise TimeoutError("Bounded wall-clock check expired before its due minute.")
        time.sleep(min(0.25, max(0.01, (target - now()).total_seconds())))
    due = cli_once(profile, brief_time)
    report["due"] = due
    check("actual due transition generates a digest", due["result"]["status"] == "generated"
          and dt.datetime.fromisoformat(due["called_at"]) >= target)
    service = DiscoverService(profile, timezone=ZONE, interests=("AI", "technology", "research"))
    snapshot = service.get_snapshot()
    view = service.get_discover_view(now())
    report["source_statuses"] = [{key: row.get(key) for key in ("source_id", "source_name", "status", "item_count", "last_success_at")}
                                 for row in view["sources"]]
    report["snapshot"] = {key: snapshot.get(key) for key in ("snapshot_id", "day", "generated_at", "trigger", "replay", "candidate_count")}
    report["snapshot"]["selected"] = len(snapshot["items"])
    check("scheduled snapshot uses the observed local date and trigger", snapshot["day"] == target.date().isoformat()
          and snapshot["trigger"] == "scheduled")
    check("synthetic RSS is parsed successfully and remains replay evidence", len(captures) == 1
          and len(view["sources"]) == 1 and view["sources"][0]["status"] == "ok" and snapshot["replay"] is True)
    state = database_summary(profile)
    report["persisted_after_due"] = state
    check("exactly one completed scheduled row and one snapshot", len(state["scheduled_runs"]) == 1
          and state["scheduled_runs"][0]["status"] == "complete" and state["snapshots"] == 1)
    requests = len(captures)
    report["repeated_calls"] = [cli_once(profile, brief_time) for _ in range(2)]
    check("two subsequent actual CLI calls return already_completed", all(
        row["result"]["status"] == "already_completed" and row["result"]["snapshot_id"] == snapshot["snapshot_id"]
        for row in report["repeated_calls"]))
    check("repeat calls neither fetch nor append snapshots", requests == len(captures)
          and database_summary(profile) == state)
    report["elapsed_seconds"] = round(time.monotonic() - started_monotonic, 3)
    check("first phase finished within its time bound", report["elapsed_seconds"] <= MAX_SECONDS)


def restart_phase(root, profile, guard, report, check):
    plan = json.loads((profile / "plan.json").read_text(encoding="utf-8"))
    first = json.loads((profile / "first_report.json").read_text(encoding="utf-8"))
    if plan.get("purpose") != PURPOSE or not first.get("successful"):
        raise ValueError("Resume requires this tool's successful initial run.")
    check("restart is a different OS process", plan["process_id"] != os.getpid())
    check("restart uses identical reviewed production code", plan["code_sha256"] == report["code_sha256"])
    from discover.service import resolve_timezone
    local = now().astimezone(resolve_timezone(ZONE))
    target = dt.datetime.fromisoformat(plan["target_local"])
    if local.date() != target.date():
        raise ValueError("Restart check must occur on the same observed local date.")
    state = database_summary(profile)
    result = cli_once(profile, plan["brief_time"])
    report.update(process_id=os.getpid(), initial_process_id=plan["process_id"], target_local=plan["target_local"],
                  restart_call=result, persisted_before=state, persisted_after=database_summary(profile),
                  first_report_sha256=hashlib.sha256((profile / "first_report.json").read_bytes()).hexdigest())
    check("new-process CLI finds the already-completed scheduled day", result["result"]["status"] == "already_completed"
          and result["result"]["snapshot_id"] == first["snapshot"]["snapshot_id"])
    check("new process preserves exact database and completed row", report["persisted_after"] == state
          and state == first["persisted_after_due"])
    check("restart performs no network operation", not guard.events and all(
        entry == "source.bytecode_cache" for entry in guard.denials[guard.preflight_denials:]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume", type=Path, help="Exact isolated profile from the successful first process.")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    parent = (root / "data" / "discover-wall-clock-checks").resolve()
    if args.resume:
        profile = args.resume.resolve()
        if profile.parent != parent or not profile.name.startswith("wall-clock-") or not profile.is_dir():
            parser.error("Resume must identify a wall-clock-* directory directly under data/discover-wall-clock-checks.")
    else:
        parent.mkdir(parents=True, exist_ok=True)
        profile = Path(tempfile.mkdtemp(prefix="wall-clock-", dir=parent)).resolve()
    guard, canaries = install_guard(root, profile)
    checks = []
    report = {"purpose": PURPOSE, "phase": "restart" if args.resume else "real_due_transition",
              "started_at": now().isoformat(), "timezone": ZONE, "code_sha256": fingerprints(root),
              "real_wall_clock": True, "clock_monkeypatched": False, "real_public_sources": False,
              "synthetic_fixture": True, "technical_replay": True, "human_observations": 0, "paid_api_calls": 0, "study_eligible": False,
              "production_entrypoint": "discover.__main__.main daily --once, without --as-of",
              "persistent_cli_loop_tested": False, "calendar_date_rollover_observed": False,
              "max_first_phase_seconds": MAX_SECONDS, "denial_canaries": canaries, "checks": checks,
              "injection": "Only production refresh_sources fetcher/replay parameters are overridden; its original method receives the unchanged actual as_of time and schedule lease.",
              "containment": "Python audit hooks; fresh technical profile; all network/listeners/subprocesses denied; not an OS sandbox."}

    def check(label, passed):
        checks.append({"check": label, "passed": bool(passed)})
        if not passed:
            raise AssertionError(label)

    try:
        if args.resume:
            restart_phase(root, profile, guard, report, check)
        else:
            first_phase(root, profile, guard, report, check)
        check("source fingerprints unchanged during validation", fingerprints(root) == report["code_sha256"])
        check("no unexpected denied operations", all(entry == "source.bytecode_cache"
              for entry in guard.denials[guard.preflight_denials:]))
        report["successful"] = True
    except Exception:
        report["successful"] = False
        report["error"] = traceback.format_exc()
    report.update(completed_at=now().isoformat(), network_events=guard.events, blocked_operations=guard.denials,
                  checks_passed=sum(entry["passed"] for entry in checks), checks_run=len(checks),
                  no_server_created=True, no_background_scheduler_created=True)
    destination = profile / ("restart_report.json" if args.resume else "first_report.json")
    with destination.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(report, indent=2, ensure_ascii=True))
    print(json.dumps({"phase": report["phase"], "successful": report["successful"], "report": str(destination),
                      "profile": str(profile), "checks_passed": report["checks_passed"], "checks_run": len(checks),
                      "process_id": os.getpid()}, indent=2), flush=True)
    if not report["successful"]:
        print(report["error"])
    return 0 if report["successful"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
