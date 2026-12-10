"""Offline forward fixed-corpus replay, never five days of observed human use.

Preserves captured publisher dates. All profiles are disposable technical data;
the browser preview is separate from future-clock and simulated scenarios.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import unicodedata
import urllib.parse

UTC = dt.timezone.utc
ZONE = dt.timezone(dt.timedelta(hours=8), "Asia/Singapore")
INTERESTS = ("AI", "technology", "science")


def digest(value):
    if not isinstance(value, bytes):
        value = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
    return hashlib.sha256(value).hexdigest()


def aware(value):
    result = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("An aware evidence timestamp is required.")
    return result


def save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=True)
        stream.write("\n")


def load_corpus(profile):
    from discover.contracts import Source, SourceStatus
    from discover.ingestion import import_newsletter, import_transcript, parse_feed
    from discover.tools.fresh_input_check import RESOURCES, VIDEO_URL, extract_newsletter, extract_transcript
    metadata = profile / "collection.json"
    if metadata.stat().st_size > 1_000_000:
        raise ValueError("Collection metadata exceeds the bound.")
    collection = json.loads(metadata.read_text(encoding="utf-8"))
    rows, payloads = {}, {}
    for row in collection["captures"]:
        name = row["id"]
        if name not in RESOURCES or name in rows or row["url"] != RESOURCES[name] or row["status"] != "ok":
            raise ValueError("Unexpected or failed captured source.")
        path = (profile / row["file"]).resolve()
        if path.parent != profile or path.stat().st_size > 2_000_000:
            raise ValueError("Capture path or size is invalid.")
        payload = path.read_bytes()
        if len(payload) != row["bytes"] or digest(payload) != row["sha256"]:
            raise ValueError("Captured source integrity failed.")
        aware(row["retrieved_at"])
        rows[name], payloads[name] = row, payload
    if set(rows) != set(RESOURCES):
        raise ValueError("The captured actual corpus is incomplete.")
    issue_text, issue_title, issue_date = extract_newsletter(payloads["newsletter"])
    speech, video_title, video_date = extract_transcript(payloads["transcript"], payloads["video_feed"])
    sources = [Source("tldr-ai-2026-12-08", RESOURCES["newsletter"], issue_title, "newsletter"),
               Source("nasa-december-2026", VIDEO_URL, "NASA JPL", "transcript"),
               Source("bbc", RESOURCES["bbc"], "BBC"), Source("guardian", RESOURCES["guardian"], "Guardian")]
    groups = [import_newsletter(issue_text.encode(), sources[0], aware(rows["newsletter"]["retrieved_at"]), published_at=issue_date),
              import_transcript(speech, sources[1], aware(rows["transcript"]["retrieved_at"]), video_title, published_at=video_date)]
    groups += [parse_feed(payloads[name], source, aware(rows[name]["retrieved_at"]))
               for name, source in zip(("bbc", "guardian"), sources[2:])]
    statuses = [SourceStatus(source.id, source.name, source.url, "ok", rows[name]["retrieved_at"], len(group),
                             "Original captured source; no new network request.")
                for name, source, group in zip(("newsletter", "transcript", "bbc", "guardian"), sources, groups)]
    return [item for group in groups for item in group], statuses, sources, rows, digest(metadata.read_bytes())


def run(profile, output, report):
    from discover.contracts import Article, RefreshBatch, SourceStatus
    from discover.evaluation import _validate_snapshot
    from discover.service import DiscoverService
    articles, statuses, sources, captures, collection_hash = load_corpus(profile)
    reference = max(aware(row["retrieved_at"]) for row in captures.values())
    original = {item.id: item.to_dict() for item in articles}
    evidence_keys = tuple(Article.__dataclass_fields__)
    batch = RefreshBatch(articles, statuses)
    checks, expected_feedback = report["checks"], {}

    def check(name, condition):
        checks.append({"check": name, "passed": bool(condition)})
        if not condition:
            raise AssertionError(name)

    def service(name, seed=True):
        result = DiscoverService(output / name, interests=INTERESTS)
        if seed:
            result.ingest(batch, reference, replay=True)
        return result

    def tokens(value):
        return {word[:-1] if len(word) > 3 and word.endswith("s") else word
                for word in re.findall("[a-z0-9]+", value.lower())}

    def oracle(snapshot, clock):
        # Independently evaluate the documented score and tie ordering, without
        # calling service ranking/profile methods or using its stored weights.
        state = snapshot["profile"]["feedback"]
        check("Expected deliberate feedback persisted " + snapshot["day"],
              {key: {"choice": value["choice"], "opened": value["opened"]} for key, value in state.items()} == expected_feedback)
        eligible, excluded = {}, {}
        for identifier, item in original.items():
            try:
                fetched = aware(item["fetched_at"])
            except (ValueError, TypeError, AttributeError):
                fetched = None
            try:
                published = aware(item["published_at"])
            except (ValueError, TypeError, AttributeError):
                published = None
            reason = ("missing_invalid_or_future_fetch_time" if fetched is None or fetched > clock else
                      "missing_or_invalid_publication_time" if published is None else
                      "future_publication_time" if published > clock else
                      "older_than_14_days" if clock - published > dt.timedelta(days=14) else None)
            if reason:
                excluded[identifier] = reason
            else:
                eligible[identifier] = item
        actual = {row["id"]: row for row in snapshot["candidates"]}
        actual_excluded = {row["id"]: row["exclusion_reason"] for row in snapshot["excluded_candidates"]}
        check("Full original corpus eligibility and exclusions match " + snapshot["day"],
              set(actual) == set(eligible) and actual_excluded == excluded
              and len(actual) == len(snapshot["candidates"]) and len(actual_excluded) == len(snapshot["excluded_candidates"]))
        source_weights, topic_weights = {}, {}
        for identifier, row in expected_feedback.items():
            item = original[identifier]
            weight = 2 if row["choice"] == "useful" else -2 if row["choice"] == "skip" else 0.5 if row["opened"] else 0
            source_weights[item["source_id"]] = source_weights.get(item["source_id"], 0) + weight
            words = tokens(item["title"] + " " + item["excerpt"])
            for interest in INTERESTS:
                if tokens(interest) <= words:
                    topic_weights[interest] = topic_weights.get(interest, 0) + weight
        source_weights = {key: max(-4, min(4, value)) for key, value in source_weights.items()}
        topic_weights = {key: max(-3, min(3, value)) for key, value in topic_weights.items()}
        check("Independent feedback weights match " + snapshot["day"],
              source_weights == snapshot["profile"]["source_weights"] and topic_weights == snapshot["profile"]["topic_weights"])
        calculated, evidence_valid, scores_valid = [], True, True
        for identifier, row in eligible.items():
            measured = actual[identifier]
            evidence_valid = evidence_valid and digest({key: measured[key] for key in evidence_keys}) == digest(row)
            words = tokens(row["title"] + " " + row["excerpt"])
            topics = [interest for interest in INTERESTS if tokens(interest) <= words]
            affinity = max(-8, min(8, source_weights.get(row["source_id"], 0) + sum(topic_weights.get(topic, 0) for topic in topics)))
            age = (clock - aware(row["published_at"])).total_seconds() / 86400
            score = round(30 - 2 * age + min(9, 3 * len(topics)) + affinity, 6)
            scores_valid = scores_valid and score == measured["score"] and topics == measured["topics"] and 0 <= age <= 14 and aware(row["fetched_at"]) <= clock
            calculated.append((score, aware(row["published_at"]).timestamp(), row["id"]))
        check("All original candidate evidence preserved " + snapshot["day"], evidence_valid)
        check("All independent scores and time eligibility match " + snapshot["day"], scores_valid)
        ranked = sorted(calculated, key=lambda row: (-row[0], -row[1], row[2]))
        expected = [row[2] for row in ranked if state.get(row[2], {}).get("choice") != "skip"][:5]
        generic = [row[2] for row in sorted(calculated, key=lambda row: (-row[1], row[2]))[:5]]
        check("Independent personalized order " + snapshot["day"], expected == [item["id"] for item in snapshot["items"]])
        check("Independent generic order " + snapshot["day"], generic == [item["id"] for item in snapshot["generic_items"]])
        return expected, generic

    check("Captured article IDs are unique", len(original) == len(articles))
    normalized = lambda text: " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    copy_keys = {(normalized(item.title), normalized(item.excerpt) or item.url) for item in articles}
    check("Fixed corpus has no canonical-URL or exact-text dedup collisions", len({item.url for item in articles}) == len(articles) == len(copy_keys))
    check("First replay clock follows every original fetch", all(aware(item.fetched_at) <= reference for item in articles))
    report.update(reference_time=reference.isoformat(), timezone="Asia/Singapore", interests=list(INTERESTS),
                  collection_sha256=collection_hash, captures=list(captures.values()), original_article_count=len(articles),
                  original_corpus_sha256=digest([item.to_dict() for item in articles]), timeline=[], scenarios={})

    # Keep today's browser profile independent of every future-clock test.
    preview = service("preview")
    preview_snapshot = preview.generate_digest(reference)
    batch_data = {"articles": [item.to_dict() for item in articles], "statuses": [asdict(row) for row in statuses]}
    save(output / "preview" / "captured_batch.json", batch_data)
    manifest = {"replay": True, "clock": reference.isoformat(), "timezone": "Asia/Singapore", "interests": list(INTERESTS),
                "captured_batch": "captured_batch.json", "captured_batch_sha256": digest((output / "preview" / "captured_batch.json").read_bytes()),
                "source_profile": str(profile), "captures": list(captures.values()), "study_eligible": False,
                "source_database_sha256": digest(preview.path.read_bytes()), "source_snapshot_id": preview_snapshot["snapshot_id"],
                "source_health_note": "Production ingest records the controlled batch clock; original HTTP retrieval times are retained above.",
                "snapshot_sha256": digest(preview_snapshot)}
    save(output / "preview" / "preview_manifest.json", manifest)
    report["preview"] = {"profile": str(output / "preview"), "clock": reference.isoformat(), "snapshot_sha256": digest(preview_snapshot)}
    print(json.dumps({"preview_profile": str(output / "preview"), "clock": reference.isoformat()}), flush=True)

    timeline = service("timeline")
    initial_hash, initial_id, skip_target, skip_snapshot, skip_prior = None, None, None, None, None
    for day in range(5):
        clock = reference + dt.timedelta(days=day)
        timeline = DiscoverService(output / "timeline", interests=INTERESTS)
        snapshot = timeline.generate_digest(clock)
        expected, generic = oracle(snapshot, clock)
        check("Five actual-corpus recommendations on replay date " + snapshot["day"], len(expected) == 5)
        check("Every timeline snapshot remains technical replay", snapshot["replay"] is True)
        check("No invented source arrivals on replay date " + snapshot["day"], {row["id"] for row in snapshot["candidates"]} <= set(original))
        check("No fabricated publisher updates on replay date " + snapshot["day"], all(row["change"] != "updated" for row in snapshot["candidates"]))
        if day:
            check("Immediate prior local date selected " + snapshot["day"], snapshot["comparison_kind"] == "yesterday"
                  and snapshot["previous_day"] == (clock.astimezone(ZONE).date() - dt.timedelta(days=1)).isoformat())
        else:
            initial_id, initial_hash = snapshot["snapshot_id"], digest(snapshot)
            report["frozen_reference_order"] = {"personalized": expected, "generic": generic, "snapshot_sha256": initial_hash}
        record = {"date": snapshot["day"], "controlled_clock": clock.isoformat(), "eligible": snapshot["candidate_count"],
                  "excluded": snapshot["excluded_count"], "personalized_ids": expected, "generic_ids": generic,
                  "overlap_count": len(set(expected) & set(generic)), "snapshot_sha256": digest(snapshot),
                  "previous_day": snapshot["previous_day"], "profile_version": snapshot["profile_version"],
                  "new_to_digest_ids": [row["id"] for row in snapshot["items"] if row["change"] == "new"],
                  "publisher_arrivals": 0, "publisher_updates": 0}
        report["timeline"].append(record)
        if day == 0:
            target = snapshot["items"][0]
            result = timeline.record_feedback(target["id"], "open", initial_id, clock + dt.timedelta(seconds=1), "replay-open")
            check("Open returns original permalink without fetching", result["url"] == target["url"] and result["opened"])
            repeated = timeline.record_feedback(target["id"], "open", initial_id, clock + dt.timedelta(seconds=2), "replay-open")
            check("Repeated Open event is idempotent", repeated["idempotent"])
            timeline.record_feedback(target["id"], "useful", initial_id, clock + dt.timedelta(seconds=3), "replay-useful")
            expected_feedback[target["id"]] = {"choice": "useful", "opened": 1}
        if day == 1:
            skip_target, skip_snapshot = expected[0], snapshot["snapshot_id"]
            previous_feedback = expected_feedback.setdefault(skip_target, {"choice": None, "opened": 0})
            skip_prior = previous_feedback["choice"]
            timeline.record_feedback(skip_target, "skip", skip_snapshot, clock + dt.timedelta(seconds=1), "replay-skip")
            previous_feedback["choice"] = "skip"
            check("Skip hides immediately", skip_target not in {row["id"] for row in timeline.get_discover_view(clock + dt.timedelta(seconds=1))["items"]})
        if day == 2:
            check("Restart and regenerated digest retain Skip", skip_target not in expected)
            undo = timeline.record_feedback(skip_target, "undo", snapshot["snapshot_id"], clock + dt.timedelta(seconds=1), "replay-undo")
            restored = timeline.get_discover_view(clock + dt.timedelta(seconds=1))
            check("Undo restores immediately without another generation", undo.get("restored_snapshot_id") and skip_target in {row["id"] for row in restored["items"]})
            check("Undo is an explicit cached reading revision", restored.get("cached_revision") and restored.get("retained"))
            expected_feedback[skip_target]["choice"] = skip_prior
        if day == 3:
            prior = report["timeline"][2]
            check("Prior-day ordinary digest survives post-generation Undo", [row["id"] for row in snapshot["previous_items"]] == prior["personalized_ids"])
    check("Initial pre-feedback snapshot remains immutable", digest(timeline.get_snapshot(initial_id)) == initial_hash)
    check("Deliberate Skip changed selection", report["timeline"][1]["personalized_ids"] != report["timeline"][2]["personalized_ids"])
    check("No actual corpus dates or content changed in storage", all(digest(timeline.get_article(identifier)) == digest(item) for identifier, item in original.items()))
    try:
        _validate_snapshot({**snapshot, "code_commit": "0" * 40})
    except ValueError as error:
        check("Technical replay cannot become prospective study evidence", "Replayed" in str(error))
    else:
        check("Technical replay cannot become prospective study evidence", False)

    # Negative-clock, expiry and missing-day checks reuse unchanged real input.
    leakage = service("before-capture")
    before_fetch = min(aware(item.fetched_at) for item in articles) - dt.timedelta(microseconds=1)
    early = leakage.generate_digest(before_fetch)
    check("Clock before original fetch excludes every candidate", not early["candidates"] and
          all(row["exclusion_reason"] == "missing_invalid_or_future_fetch_time" for row in early["excluded_candidates"]))
    gap = service("gap")
    previous = gap.generate_digest(reference)
    later = gap.generate_digest(reference + dt.timedelta(days=2))
    check("Missing local day names the actual earlier date", later["comparison_kind"] == "previous_available"
          and previous["day"] in later["comparison_label"] and "yesterday" not in later["comparison_label"])
    expiry = service("expiry", seed=False)
    candidate = next(item for item in articles if item.kind == "newsletter")
    expiry.ingest(RefreshBatch([candidate]), reference, replay=True)
    limit = aware(candidate.published_at) + dt.timedelta(days=14)
    at_limit, beyond = expiry.generate_digest(limit), expiry.generate_digest(limit + dt.timedelta(microseconds=1))
    check("Actual source is eligible exactly at fourteen days", [row["id"] for row in at_limit["candidates"]] == [candidate.id])
    check("Actual source expires after fourteen days without redating", not beyond["candidates"] and beyond["excluded_candidates"][0]["exclusion_reason"] == "older_than_14_days")
    report["scenarios"]["unchanged_corpus"] = {"before_fetch_clock": before_fetch.isoformat(), "before_fetch_eligible": len(early["candidates"]),
                                             "expiry_boundary": limit.isoformat(), "gap_comparison_day": later["previous_day"]}

    # Scheduler transport is replaced by explicit offline batch simulation.
    # It preserves article dates; status checks below are controlled events.
    class ReplayScheduler(DiscoverService):
        mode = "ok"
        calls = 0

        def refresh_sources(self, configured, as_of, fetcher=None, replay=False, _lease=None):
            self.calls += 1
            health = [SourceStatus(source.id, source.name, source.url,
                                   "error" if self.mode == "failed" or (self.mode == "partial" and index == 0) else "ok",
                                   as_of.isoformat(), 0, "Simulated offline scheduler source status.")
                      for index, source in enumerate(sources)]
            healthy = {row.source_id for row in health if row.status == "ok"}
            return self.ingest(RefreshBatch([item for item in articles if item.source_id in healthy], health), as_of, replay=True, _lease=_lease)

    scheduled = ReplayScheduler(output / "scheduler", interests=INTERESTS)
    scheduled.ingest(batch, reference, replay=True)
    saved = scheduled.generate_digest(reference)
    due = reference.astimezone(ZONE).replace(hour=7, minute=30, second=0, microsecond=0)
    check("Scheduler before 07:30 performs no refresh", scheduled.tick(sources, due - dt.timedelta(minutes=1))["status"] == "not_due" and scheduled.calls == 0)
    scheduled.mode = "failed"
    check("All-source failure does not complete the scheduled run", scheduled.tick(sources, due)["status"] == "failed")
    check("All-source failure preserves immutable last good digest", digest(scheduled.get_snapshot(saved["snapshot_id"])) == digest(saved) and scheduled.get_discover_view(due)["status"] == "stale")
    check("Retry waits five minutes", scheduled.tick(sources, due + dt.timedelta(minutes=1))["status"] == "retry_wait" and scheduled.calls == 1)
    scheduled.mode = "partial"
    completed = scheduled.tick(sources, due + dt.timedelta(minutes=5))
    check("Partial source recovery completes the scheduled run", completed["status"] == "generated" and scheduled.calls == 2)
    restarted = ReplayScheduler(output / "scheduler", interests=INTERESTS)
    check("Restart cannot repeat the completed local day", restarted.tick(sources, due + dt.timedelta(minutes=6))["status"] == "already_completed" and restarted.calls == 0)
    check("Next local day can run once", restarted.tick(sources, due + dt.timedelta(days=1))["status"] == "generated" and restarted.calls == 1)
    report["scenarios"]["scheduler"] = {"transport": "Explicit offline batch/status simulation; no new retrieval", "first_due": due.isoformat(), "source_dates_changed": False}

    # Separate fabricated perturbations exercise branches without claiming that
    # a publisher supplied these changes or mixing them into the real timeline.
    altered = service("simulated-content", seed=False)
    first = articles[0]
    altered.ingest(RefreshBatch([first]), reference, replay=True)
    prior = altered.generate_digest(reference)
    change_time = reference + dt.timedelta(days=1)
    simulation = {"source_id": "simulated-source", "source_name": "Simulated test source", "source_url": "https://example.com/simulated-corpus",
                  "kind": "simulation", "evidence_kind": "simulated_technical_fixture", "provenance": ("Explicitly simulated technical fixture; not publisher evidence",)}
    changed = replace(first, **simulation, excerpt="SIMULATED technical content correction; not publisher evidence.", content_hash=digest("simulated content correction"), fetched_at=change_time.isoformat())
    new = replace(first, id="simulated-new-story", url="https://example.com/simulated-discover-story", title="SIMULATED new item",
                  excerpt="SIMULATED new arrival; not publisher evidence.", content_hash=digest("simulated new arrival"),
                  published_at=change_time.isoformat(), fetched_at=change_time.isoformat(), **simulation)
    altered.ingest(RefreshBatch([changed, new]), change_time, replay=True)
    modified = altered.generate_digest(change_time)
    check("Separate simulated new and updated branches are distinguished", {row["id"]: row["change"] for row in modified["items"]} == {first.id: "updated", new.id: "new"})
    check("Simulated update leaves its previous snapshot immutable", digest(altered.get_snapshot(prior["snapshot_id"])) == digest(prior))
    report["scenarios"]["simulated_content"] = {"profile": "simulated-content", "fabricated": True, "changed_ids": [first.id, new.id], "included_in_real_timeline": False}
    check("Original capture manifest and payload hashes remain unchanged", digest((profile / "collection.json").read_bytes()) == collection_hash
          and all(digest((profile / row["file"]).read_bytes()) == row["sha256"] for row in captures.values()))
    report["artifact_sha256"] = {str(path.relative_to(output)): digest(path.read_bytes()) for path in sorted(output.glob("*/discover.sqlite3"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-profile", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    profile = args.input_profile.resolve()
    if profile.parent != (root / "data" / "discover-input-checks").resolve() or not profile.name.startswith("input-") or not profile.is_dir():
        raise ValueError("Use a captured input profile directly under data/discover-input-checks/.")
    scratch = root / "data" / "discover-backtests"
    scratch.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="replay-", dir=scratch)).resolve()
    retained = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH") if key in os.environ}
    os.environ.clear()
    os.environ.update(retained)
    os.environ.update(HOME=str(output), USERPROFILE=str(output), TEMP=str(output), TMP=str(output))
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root))
    # Load runtime support before the guard; project code loads afterward.
    import email.policy, html.parser, sqlite3, ssl, xml.etree.ElementTree, zoneinfo
    try:
        zoneinfo.ZoneInfo("Asia/Singapore")
    except zoneinfo.ZoneInfoNotFoundError:
        pass
    reads = (root / "discover", profile, output, Path(sys.base_prefix).resolve(), Path(sys.executable).resolve().parent)
    blocked, canaries = [], []

    def within(path, bases):
        return any(path == base or base in path.parents for base in bases)

    def guard(event, values):
        if event.startswith("socket.") or event in ("subprocess.Popen", "os.system", "ctypes.dlopen", "webbrowser.open"):
            blocked.append(event)
            raise PermissionError("Network, listeners and external execution are disabled for offline replay.")
        if event == "open" and isinstance(values[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(values[0])).resolve()
            mode, flags = values[1:3]
            writing = (isinstance(mode, str) and any(flag in mode for flag in "wax+")) or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if (writing and not within(path, (output,))) or (not writing and (not within(path, reads) or path.name.lower() in ("api.txt", ".env", "google_token.json", "qq_mail.json"))):
                blocked.append("filesystem.open")
                raise PermissionError("Replay file access is outside the reviewed bounds.")
        if event == "sqlite3.connect" and values[0] != ":memory:":
            location = os.fspath(values[0])
            if location.startswith("file:"):
                location = urllib.parse.unquote(urllib.parse.urlsplit(location).path)
                if os.name == "nt" and re.match(r"^/[A-Za-z]:", location):
                    location = location[1:]
            if not within(Path(location).resolve(), (output,)):
                blocked.append("sqlite3.connect")
                raise PermissionError("SQLite files must stay inside replay scratch.")
        if event in ("sqlite3.enable_load_extension", "sqlite3.load_extension"):
            blocked.append(event)
            raise PermissionError("SQLite extension loading is disabled.")
        if event in ("os.listdir", "os.scandir") and values and isinstance(values[0], (str, bytes, os.PathLike)):
            directory = Path(os.fsdecode(values[0])).resolve()
            if directory != root and not within(directory, reads):
                blocked.append(event)
                raise PermissionError("Directory reads are outside the reviewed replay paths.")
        if event in ("os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.chmod", "os.link", "os.symlink"):
            for value in values[:2] if event in ("os.rename", "os.link", "os.symlink") else values[:1]:
                if isinstance(value, (str, bytes, os.PathLike)) and not within(Path(os.fsdecode(value)).resolve(), (output,)):
                    blocked.append("filesystem.mutation")
                    raise PermissionError("Replay writes must stay in its fresh scratch directory.")
    sys.addaudithook(guard)
    for label, operation in (("network", lambda: socket.getaddrinfo("example.org", 443)),
                             ("subprocess", lambda: subprocess.run(["echo", "denied"])),
                             ("unrelated read", lambda: (root / "unread_private_probe.txt").read_bytes()),
                             ("input write", lambda: (profile / "blocked_replay_probe.txt").write_text("denied"))):
        try:
            operation()
        except PermissionError:
            canaries.append(label)
        else:
            raise RuntimeError("Offline replay containment preflight failed.")
    report = {"purpose": "Five-local-date forward fixed-corpus technical replay, not five observed days or a participant study",
              "human_observations": 0, "paid_api_calls": 0, "network_requests": 0, "study_eligible": False,
              "real_source_dates_changed": False, "interests_tuned_after_results": False, "checks": [],
              "limitations": ["Future controlled dates are not observations of those dates", "No new news was collected between replay dates",
                              "Feedback actions are deliberate automated tests, not user usefulness ratings", "Python audit guard is not an OS sandbox"],
              "denial_canaries": canaries}
    files = ("contracts.py", "ingestion.py", "service.py", "evaluation.py", "tools/fresh_input_check.py", "tools/backtest_check.py")
    code = {name: digest((root / "discover" / name).read_bytes()) for name in files}
    try:
        run(profile, output, report)
        report["code_unchanged"] = all(digest((root / "discover" / name).read_bytes()) == value for name, value in code.items())
        report["all_checks_passed"] = report["code_unchanged"] and all(row["passed"] for row in report["checks"])
    except Exception as error:
        report["all_checks_passed"] = False
        report["failure"] = {"type": type(error).__name__, "message": str(error)}
    report.update(code_sha256=code, blocked_operations=blocked, completed_at=dt.datetime.now(UTC).isoformat())
    save(output / "backtest_report.json", report)
    print(json.dumps({"report": str(output / "backtest_report.json"), "passed": report["all_checks_passed"],
                      "checks": len(report["checks"]), "failure": report.get("failure")}), flush=True)
    return 0 if report["all_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
