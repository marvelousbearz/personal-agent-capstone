"""Independent adversarial acceptance tests.

Every article, participant and rating in this file is synthetic test data.
None is course evidence or an actual observation.
"""
import contextlib
import copy
import datetime as dt
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from discover.contracts import Article, RefreshBatch, Source, SourceStatus
from discover.evaluation import comparison_prompt, evaluate_records, make_packet, validate_observation
from discover.service import DiscoverService

NOW = dt.datetime(2026, 12, 9, 1, 0, tzinfo=dt.timezone.utc)


def fake_articles(stamp=NOW):
    result = []
    for number in range(7):
        source = "alpha" if number % 2 else "beta"
        title = f"Synthetic evaluation report number {number}"
        excerpt = f"Source evidence for independent synthetic item {number}."
        result.append(Article(
            id=f"independent-{number}", title=title,
            url=f"https://example.org/story/{number}", source_id=source,
            source_name=source.title(), source_url=f"https://example.org/{source}/feed",
            published_at=(stamp-dt.timedelta(minutes=number+1)).isoformat(),
            fetched_at=stamp.isoformat(), excerpt=excerpt,
            content_hash=hashlib.sha256((title+excerpt).encode()).hexdigest(),
            provenance=(f"https://example.org/{source}/feed",)))
    return result


class IndependentAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="independent-review-")
        self.root = Path(self.temp.name)
        self.service = DiscoverService(self.root / "isolated-state", interests=("evaluation",))

    def tearDown(self):
        self.temp.cleanup()

    def snapshot(self, stamp=NOW):
        self.service.ingest(RefreshBatch(articles=fake_articles(stamp)), stamp)
        result = self.service.generate_digest(stamp)
        result["code_commit"] = "a"*40
        result["replay"] = False
        return result

    def packet_inputs(self, snapshot=None):
        snapshot = snapshot or self.snapshot()
        plain = copy.deepcopy(snapshot["generic_items"])
        # The plain baseline has its own supplied explanation, not copied scores.
        for item in plain:
            for key in ("score", "change", "feedback", "topics"):
                item.pop(key, None)
            item["summary"] = item["excerpt"]
            item["reason"] = "Synthetic manual-model test output."
        metadata = {
            "model": "synthetic-test-model",
            "prompt": comparison_prompt(snapshot),
            "raw_output": json.dumps({"items": plain}, sort_keys=True),
            "generated_at": (NOW+dt.timedelta(seconds=10)).isoformat(),
        }
        return snapshot, plain, metadata

    def observation(self):
        snapshot, plain, metadata = self.packet_inputs()
        result = make_packet(snapshot, plain, metadata, "synthetic-independent-participant",
                             (NOW+dt.timedelta(seconds=20)).isoformat())
        result.update(observed_at=(NOW+dt.timedelta(seconds=30)).isoformat(),
                      human_confirmed=True, misses_reviewed=True)
        for rating in result["ratings"].values():
            rating.update(usefulness=3, novelty=3,
                          reason="Synthetic validator fixture; not a human study rating.")
        return result

    def test_valid_synthetic_structure_does_not_claim_real_authentication(self):
        result = evaluate_records([self.observation()], NOW+dt.timedelta(minutes=1))
        self.assertEqual(result["valid_observations"], 1)
        self.assertFalse(result["five_day_requirement_met"])
        self.assertIn("not independent authentication", result["verification_limit"])

    def test_changed_output_source_identity_is_rejected(self):
        for system in ("discover", "generic", "plain_model"):
            with self.subTest(system=system):
                record = self.observation()
                record["outputs"][system] = copy.deepcopy(record["outputs"][system])
                record["outputs"][system][0]["url"] = "https://example.org/invented-source"
                result = evaluate_records([record], NOW+dt.timedelta(minutes=1))
                self.assertEqual(result["valid_observations"], 0)

    def test_generic_baseline_order_cannot_be_relabelled(self):
        record = self.observation()
        record["outputs"]["generic"] = list(reversed(record["outputs"]["generic"]))
        result = evaluate_records([record], NOW+dt.timedelta(minutes=1))
        self.assertEqual(result["valid_observations"], 0)

    def test_future_snapshot_cannot_precede_packet_creation(self):
        snapshot, plain, metadata = self.packet_inputs()
        snapshot["generated_at"] = (NOW+dt.timedelta(hours=1)).isoformat()
        metadata["prompt"] = comparison_prompt(snapshot)
        with self.assertRaises(ValueError):
            make_packet(snapshot, plain, metadata, "synthetic-person",
                        (NOW+dt.timedelta(seconds=20)).isoformat())

    def test_replay_rejected_at_library_boundary(self):
        snapshot, plain, metadata = self.packet_inputs()
        snapshot["replay"] = True
        metadata["prompt"] = comparison_prompt(snapshot)
        with self.assertRaises(ValueError):
            make_packet(snapshot, plain, metadata, "synthetic-person",
                        (NOW+dt.timedelta(seconds=20)).isoformat())

    def test_non_commit_version_cannot_count_as_evidence(self):
        record = self.observation()
        record["code_commit"] = "uncommitted"
        with self.assertRaises(ValueError):
            validate_observation(record, NOW+dt.timedelta(minutes=1))

    def test_category_wrong_type_is_rejected_without_crashing_summary(self):
        record = self.observation()
        record["category_ratings"] = [
            {"system": "discover", "category": 42, "usefulness": 3}]
        result = evaluate_records([record], NOW+dt.timedelta(minutes=1))
        self.assertEqual(result["valid_observations"], 0)

    def test_category_duplicate_cannot_inflate_observation_denominator(self):
        record = self.observation()
        rating = {"system": "discover", "category": "evaluation", "usefulness": 3}
        record["category_ratings"] = [rating, dict(rating)]
        result = evaluate_records([record], NOW+dt.timedelta(minutes=1))
        self.assertEqual(result["valid_observations"], 0)

    def test_plain_prompt_has_neutral_order_and_no_treatment_fields(self):
        snapshot = self.snapshot()
        snapshot["candidates"] = list(reversed(snapshot["candidates"]))
        context = json.loads(comparison_prompt(snapshot).split("\n", 1)[1])
        ids = [item["id"] for item in context["candidates"]]
        self.assertEqual(ids, sorted(ids))
        for item in context["candidates"]:
            self.assertFalse(set(item) & {"score", "reason", "change", "feedback", "topics", "summary"})

    def test_packet_does_not_share_mutable_snapshot_memory(self):
        snapshot, plain, metadata = self.packet_inputs()
        packet = make_packet(snapshot, plain, metadata, "synthetic-person",
                             (NOW+dt.timedelta(seconds=20)).isoformat())
        original = packet["candidates"][0]["title"]
        snapshot["candidates"][0]["title"] = "Mutated after packet creation"
        self.assertEqual(packet["candidates"][0]["title"], original)

    def test_future_observation_cannot_count_toward_five_days(self):
        record = self.observation()
        record["observed_at"] = (NOW+dt.timedelta(hours=1)).isoformat()
        result = evaluate_records([record], NOW+dt.timedelta(minutes=1))
        self.assertEqual(result["valid_observations"], 0)
        self.assertFalse(result["five_day_requirement_met"])

    def test_default_evaluation_uses_current_time_for_future_guard(self):
        record = self.observation()
        class ControlledDateTime(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                value = NOW+dt.timedelta(seconds=5)
                return value.astimezone(tz) if tz is not None else value.replace(tzinfo=None)
        with patch("discover.evaluation.dt.datetime", ControlledDateTime):
            result = evaluate_records([record])
        self.assertEqual(result["valid_observations"], 0)

    def test_feedback_duplicate_and_undo_preserve_frozen_evidence(self):
        snapshot = self.snapshot()
        identifier = snapshot["items"][0]["id"]
        before = self.service.get_snapshot(snapshot["snapshot_id"])
        first = self.service.record_feedback(identifier, "useful", snapshot["snapshot_id"],
                                             NOW+dt.timedelta(seconds=1), "useful-first")
        replay = self.service.record_feedback(identifier, "useful", snapshot["snapshot_id"],
                                              NOW+dt.timedelta(seconds=2), "useful-first")
        self.assertTrue(replay["idempotent"])
        self.service.record_feedback(identifier, "useful", snapshot["snapshot_id"],
                                     NOW+dt.timedelta(seconds=3), "useful-repeat")
        undone = self.service.record_feedback(identifier, "undo", snapshot["snapshot_id"],
                                               NOW+dt.timedelta(seconds=4), "undo-first")
        self.assertIsNone(undone["feedback"])
        self.assertEqual(before, self.service.get_snapshot(snapshot["snapshot_id"]))
        self.assertFalse(first["idempotent"])

    def test_feedback_event_id_cannot_be_reused_for_another_action(self):
        snapshot = self.snapshot()
        identifier = snapshot["items"][0]["id"]
        self.service.record_feedback(identifier, "useful", snapshot["snapshot_id"], NOW, "one-event")
        with self.assertRaises(ValueError):
            self.service.record_feedback(identifier, "skip", snapshot["snapshot_id"], NOW, "one-event")

    def test_partial_failure_keeps_healthy_stories_and_error_provenance(self):
        statuses = [
            SourceStatus("alpha", "Alpha", "https://example.org/alpha/feed", "ok",
                         NOW.isoformat(), 7, "Synthetic success"),
            SourceStatus("failed", "Failed", "https://example.org/failed/feed", "error",
                         NOW.isoformat(), 0, "Synthetic timeout"),
        ]
        result = self.service.ingest(RefreshBatch(fake_articles(), statuses), NOW)
        self.assertEqual(result["status"], "partial")
        snapshot = self.service.generate_digest(NOW)
        self.assertEqual(len(snapshot["items"]), 5)
        self.assertEqual({s["source_id"]: s["status"] for s in snapshot["sources"]}["failed"], "error")

    def test_failed_refresh_cannot_replace_last_good_snapshot(self):
        before = self.snapshot()
        status = SourceStatus("alpha", "Alpha", "https://example.org/alpha/feed", "error",
                              NOW.isoformat(), 0, "Synthetic failure")
        self.service.ingest(RefreshBatch([], [status]), NOW+dt.timedelta(minutes=1))
        result = self.service.generate_digest(NOW+dt.timedelta(minutes=1))
        self.assertTrue(result["retained"])
        self.assertEqual(result["snapshot_id"], before["snapshot_id"])
        self.assertEqual(self.service.get_snapshot()["items"], before["items"])

    def test_unsafe_article_rejected_without_corrupting_saved_digest(self):
        before = self.snapshot()
        values = fake_articles()[0].to_dict()
        values["url"] = "javascript:alert(1)"
        with self.assertRaises(ValueError):
            self.service.ingest(RefreshBatch([Article(**values)]), NOW)
        self.assertEqual(self.service.get_snapshot()["items"], before["items"])

    def _assert_superseded_scheduler_result(self, outer_fails):
        self.service.ingest(RefreshBatch(articles=fake_articles()), NOW)
        count, winner = 0, {}

        def overlap(sources, as_of, fetcher=None, **kwargs):
            nonlocal count
            count += 1
            if count == 1:
                winner.update(self.service.tick([], NOW+dt.timedelta(minutes=6)))
                if outer_fails:
                    raise RuntimeError("Synthetic expired worker failure")
            return {"successful_sources": 1}

        with patch.object(self.service, "refresh_sources", side_effect=overlap):
            self.service.tick([], NOW)
            final = self.service.tick([], NOW+dt.timedelta(minutes=7))
        self.assertEqual(winner["status"], "generated")
        self.assertEqual(final["status"], "already_completed")
        self.assertEqual(final["snapshot_id"], winner["snapshot_id"])
        self.assertEqual(count, 2)
        with contextlib.closing(sqlite3.connect(self.service.path)) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 1)

    def test_expired_failed_scheduler_worker_cannot_overwrite_winner(self):
        self._assert_superseded_scheduler_result(outer_fails=True)

    def test_expired_successful_scheduler_worker_cannot_duplicate_winner(self):
        self._assert_superseded_scheduler_result(outer_fails=False)

    def test_invalid_cli_setup_is_a_handled_english_error(self):
        from discover.__main__ import main
        for options in (["--as-of", "not-a-timestamp"], ["--timezone", "Invalid/IndependentZone"]):
            with self.subTest(options=options), contextlib.redirect_stderr(io.StringIO()) as stderr:
                result = main(["--data-dir", str(self.root/"unused"), *options, "view"])
                self.assertEqual(result, 1)
                self.assertIn("Discover command failed", stderr.getvalue())
                self.assertNotIn("Traceback", stderr.getvalue())

    def test_cli_normal_export_cannot_erase_replay_generation(self):
        from discover.__main__ import main
        self.snapshot()
        output = self.root / "synthetic-replayed-snapshot.json"
        with contextlib.redirect_stdout(io.StringIO()):
            result = main(["--data-dir", str(self.service.data_dir), "--as-of", NOW.isoformat(), "generate"])
            self.assertEqual(result, 0)
            result = main(["--data-dir", str(self.service.data_dir), "snapshot", "--code-commit", "a"*40,
                           "--output", str(output)])
            self.assertEqual(result, 0)
        exported = json.loads(output.read_text(encoding="utf-8"))
        self.assertTrue(exported.get("replay"), "A normal export must preserve replay provenance.")

    def test_integration_get_uses_no_host_builder_or_storage(self):
        from discover.integration import get_bridge, host_discover_page
        fresh = self.root / "uncreated-host"
        bridge = get_bridge(fresh, {"timezone": "Asia/Singapore"})
        bridge.clock = lambda: NOW
        seen = {}
        def host_render(brief, **kwargs):
            seen.update(brief=brief, kwargs=kwargs)
            return "Synthetic rendered shell"
        result = host_discover_page(host_render, bridge)
        self.assertEqual(result, "Synthetic rendered shell")
        self.assertEqual(seen["kwargs"]["page"], "/discover")
        self.assertEqual(seen["brief"]["_discover_view"]["status"], "empty")
        self.assertEqual(set(seen["kwargs"]), {"page"})
        self.assertFalse(fresh.exists())

    def test_non_ascii_csrf_is_forbidden_without_creating_storage(self):
        from discover.web import DiscoverWeb
        app = DiscoverWeb(self.service, clock=lambda: NOW)
        status, location, message = app.action("/discover/refresh", {"csrf": chr(0x00E9)})
        self.assertEqual(status, 403)
        self.assertIsNone(location)
        self.assertFalse(self.service.data_dir.exists())

    def test_cli_comma_interests_do_not_consume_view_subcommand(self):
        from discover.__main__ import main
        fresh = self.root / "comma-interests-view"
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            result = main(["--data-dir", str(fresh), "--interests", "AI,technology,research", "view"])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(stdout.getvalue())["status"], "empty")
        self.assertFalse(fresh.exists())

    def test_cli_comma_interests_reach_generated_profile_as_separate_labels(self):
        from discover.__main__ import main
        self.snapshot()
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            result = main(["--data-dir", str(self.service.data_dir), "--as-of", NOW.isoformat(),
                           "--interests", " AI , technology , research ", "generate"])
        self.assertEqual(result, 0)
        output = json.loads(stdout.getvalue())
        self.assertEqual(output["profile"]["interests"], ["AI", "technology", "research"])
        self.assertTrue(output["replay"])

    def test_cli_interest_bounds_are_checked_before_storage(self):
        from discover.__main__ import main
        for interests in ("", "AI,,technology", ",".join(str(i) for i in range(13)), "a"*101):
            with self.subTest(interests=interests), contextlib.redirect_stderr(io.StringIO()) as stderr:
                fresh = self.root / "invalid-interest-state"
                result = main(["--data-dir", str(fresh), "--interests", interests, "view"])
                self.assertEqual(result, 1)
                self.assertIn("Discover command failed", stderr.getvalue())
                self.assertFalse(fresh.exists())

    def test_saved_ranking_reasons_are_time_anchored_without_mutating_evidence(self):
        snapshot = self.snapshot()
        frozen = self.service.get_snapshot(snapshot["snapshot_id"])
        stored_bytes = self.service.path.read_bytes()
        for elapsed, status in ((dt.timedelta(hours=8), "ready"),
                                (dt.timedelta(days=2), "stale")):
            with self.subTest(elapsed=elapsed):
                view = self.service.get_discover_view(NOW + elapsed)
                self.assertEqual(view["status"], status)
                for displayed, original in zip(view["items"], frozen["items"]):
                    self.assertIn(frozen["generated_at"], displayed["reason"])
                    self.assertIn(original["reason"], displayed["reason"])
                    for field in ("id", "score", "published_at", "fetched_at", "content_hash", "excerpt"):
                        self.assertEqual(displayed[field], original[field])
                self.assertEqual(self.service.get_snapshot(frozen["snapshot_id"]), frozen)
                self.assertEqual(self.service.path.read_bytes(), stored_bytes)

    def test_caption_control_changes_do_not_change_spoken_evidence_identity(self):
        from discover.ingestion import import_transcript
        source = Source("caption-fixture", "https://example.org/lecture", "Synthetic lecture", "transcript")
        first = "WEBVTT English\n\nNOTE Editorial fixture.\n\n1\n00:00.000 --> 00:03.000\n<v Reader>The measured count is 2026.</v>\n"
        second = "WEBVTT Revised captions\n\nSTYLE\n::cue { color: lime; }\n\nchanged-id\n00:00.500 --> 00:04.000 align:start\nThe measured <00:01.000>count is 2026.\n"
        published = "2026-12-08T23:00:00+08:00"
        before = import_transcript(first, source, NOW, "Synthetic lecture", published)[0]
        after = import_transcript(second, source, NOW + dt.timedelta(hours=1), "Synthetic lecture", published)[0]
        self.assertEqual(before.excerpt, "The measured count is 2026.")
        for field in ("id", "excerpt", "content_hash", "published_at", "evidence_kind"):
            self.assertEqual(getattr(before, field), getattr(after, field))
        self.assertNotEqual(before.fetched_at, after.fetched_at)
        self.assertEqual(before.provenance[:-1], after.provenance[:-1])
        self.assertEqual(before.provenance[-1], "Retrieved at: " + before.fetched_at)
        self.assertEqual(after.provenance[-1], "Retrieved at: " + after.fetched_at)
        self.assertEqual(before.published_at, "2026-12-08T15:00:00+00:00")

    def test_refresh_keeps_historical_imports_and_isolates_retired_reddit_failure(self):
        from discover.ingestion import import_newsletter, import_transcript
        newsletter_source = Source("historical", "https://example.org/issue", "Historical fixture", "newsletter")
        transcript_source = Source("unknown-date", "https://example.org/lecture", "Lecture fixture", "transcript")
        newsletter = import_newsletter(b"Historical newsletter evidence.", newsletter_source, NOW,
                                       (NOW-dt.timedelta(days=20)).isoformat())[0]
        transcript = import_transcript("WEBVTT\n\n00:00.000 --> 00:01.000\nSpoken lecture evidence.\n",
                                       transcript_source, NOW, "Lecture fixture")[0]
        self.service.ingest(RefreshBatch(articles=[newsletter, transcript]), NOW, replay=True)
        originals = {item.id: self.service.get_article(item.id) for item in (newsletter, transcript)}
        retired = Source("retired", "https://old.reddit.com/r/science/%2Erss/?limit=5", "Retired fixture", "reddit")
        healthy = Source("healthy", "https://example.org/feed", "Healthy fixture", "rss")
        payload = (b"<rss><channel><item><title>Current independent evidence</title>"
                   b"<link>https://example.org/current</link><description>A current source excerpt.</description>"
                   b"<pubDate>Wed, 09 Dec 2026 00:00:00 GMT</pubDate></item></channel></rss>")
        calls = []
        def fake_fetch(source):
            calls.append(source.id)
            return payload
        refreshed = self.service.refresh_sources([retired, healthy], NOW+dt.timedelta(seconds=1), fetcher=fake_fetch)
        self.assertEqual(calls, [healthy.id])
        self.assertEqual(refreshed["status"], "partial")
        snapshot = self.service.generate_digest(NOW+dt.timedelta(seconds=2))
        self.assertEqual(len(snapshot["items"]), 1)
        self.assertTrue(snapshot["replay"])
        excluded = {item["id"]: item["exclusion_reason"] for item in snapshot["excluded_candidates"]}
        self.assertEqual(excluded[newsletter.id], "older_than_14_days")
        self.assertEqual(excluded[transcript.id], "missing_or_invalid_publication_time")
        for item_id, original in originals.items():
            self.assertEqual(self.service.get_article(item_id), original)
        sources = {item["source_id"]: item for item in snapshot["sources"]}
        self.assertEqual(sources["retired"]["status"], "error")
        self.assertIn("2026-11-13", sources["retired"]["message"])
        self.assertEqual(sources["healthy"]["status"], "ok")

    def test_undo_after_regeneration_restores_immediate_cached_view_not_study_evidence(self):
        first = self.snapshot()
        saved_first = self.service.get_snapshot(first["snapshot_id"])
        story = first["items"][0]
        self.service.record_feedback(story["id"], "useful", first["snapshot_id"],
                                     NOW+dt.timedelta(seconds=1), "cached-useful")
        self.service.record_feedback(story["id"], "skip", first["snapshot_id"],
                                     NOW+dt.timedelta(seconds=2), "cached-skip")
        second = self.service.generate_digest(NOW+dt.timedelta(seconds=3))
        self.assertNotIn(story["id"], {item["id"] for item in second["items"]})
        with patch.object(self.service, "refresh_sources", side_effect=AssertionError("Undo attempted fetching")), \
                patch.object(self.service, "generate_digest", side_effect=AssertionError("Undo generated a daily digest")):
            result = self.service.record_feedback(story["id"], "undo", second["snapshot_id"],
                                                 NOW+dt.timedelta(seconds=4), "cached-undo")
        view = self.service.get_discover_view(NOW+dt.timedelta(seconds=4))
        self.assertEqual(len(view["items"]), 5)
        restored_story = next(item for item in view["items"] if item["id"] == story["id"])
        self.assertEqual(restored_story["feedback"], "useful")
        for field in ("title", "url", "source_url", "published_at", "fetched_at", "content_hash", "excerpt"):
            self.assertEqual(restored_story[field], story[field])
        revision = self.service.get_snapshot()
        self.assertEqual(revision["snapshot_id"], result["restored_snapshot_id"])
        self.assertEqual(revision["parent_snapshot_id"], second["snapshot_id"])
        self.assertTrue(revision["retained"])
        self.assertTrue(revision["cached_revision"])
        self.assertEqual(self.service.get_snapshot(first["snapshot_id"]), saved_first)
        self.assertEqual(self.service.get_snapshot(second["snapshot_id"]), second)
        repeated = self.service.record_feedback(story["id"], "undo", second["snapshot_id"],
                                                NOW+dt.timedelta(seconds=5), "cached-undo")
        self.assertTrue(repeated["idempotent"])
        self.assertEqual(self.service.get_snapshot()["snapshot_id"], revision["snapshot_id"])
        revision["code_commit"] = "a"*40
        snapshot, plain, metadata = self.packet_inputs(revision)
        with self.assertRaisesRegex(ValueError, "retained"):
            make_packet(snapshot, plain, metadata, "synthetic-person",
                        (NOW+dt.timedelta(seconds=20)).isoformat())


if __name__ == "__main__":
    unittest.main()
