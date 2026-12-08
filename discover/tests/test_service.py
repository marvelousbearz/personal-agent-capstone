"""State/ranking acceptance tests using temporary files and fake network input."""

import datetime as dt
import hashlib
import json
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfoNotFoundError

from discover.contracts import Article, RefreshBatch, Source, SourceStatus
from discover.service import DiscoverService, resolve_timezone


UTC = dt.timezone.utc
AS_OF = dt.datetime(2026, 12, 9, 0, 0, tzinfo=UTC)
SOURCE = Source("example", "https://example.com/feed", "Example News")
FEED = b"""<rss version="2.0"><channel><title>Example News</title><item>
<title>Evaluation methods for reliable agents</title><link>https://example.com/fresh</link>
<pubDate>Tue, 08 Dec 2026 23:00:00 GMT</pubDate>
<description>A useful update on tests for agents.</description></item></channel></rss>"""


def article(identifier, *, title=None, source="example", age_hours=1, stamp=AS_OF,
            excerpt="Source evidence for this update."):
    title = title or f"News report {identifier}"
    return Article(identifier, title, f"https://example.com/story/{identifier}", source,
                   f"{source.title()} News", f"https://example.com/feeds/{source}",
                   (stamp - dt.timedelta(hours=age_hours)).isoformat(), stamp.isoformat(),
                   excerpt, hashlib.sha256((title + excerpt).encode()).hexdigest(),
                   provenance=(f"https://example.com/feeds/{source}",))


def imported_and_feed(kind, stamp=AS_OF, body="Explicit original source text for this issue."):
    """Create two real-parser results for one URL, without network access."""
    from discover.ingestion import import_newsletter, import_transcript, parse_feed
    published = AS_OF - dt.timedelta(hours=2)
    if kind == "transcript":
        url = "https://www.youtube.com/watch?v=synthetic01"
        source = Source("local-transcript", url, "Imported transcript", "transcript")
        imported = import_transcript(body, source, stamp, "Original video transcript",
                                     published_at=published.isoformat())[0]
        feed_source = Source("video-feed", "https://www.youtube.com/feeds/videos.xml?channel_id=synthetic",
                             "Video feed")
        payload = f'''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
<entry><title>Video metadata title</title><link href="{url}"/>
<published>{published.isoformat()}</published><yt:videoId>synthetic01</yt:videoId>
<summary>Publisher video description, not spoken words.</summary></entry></feed>'''.encode()
    else:
        url = "https://example.com/newsletter/issue"
        source = Source("local-newsletter", url, "Imported newsletter", "newsletter")
        imported = import_newsletter(body.encode(), source, stamp, published_at=published.isoformat())[0]
        feed_source = Source("newsletter-feed", "https://example.com/newsletter/feed", "Newsletter feed")
        payload = f'''<rss version="2.0"><channel><item><title>Newsletter feed preview</title>
<link>{url}</link><pubDate>Tue, 08 Dec 2026 22:00:00 GMT</pubDate>
<description>Short feed excerpt.</description></item></channel></rss>'''.encode()
    return imported, parse_feed(payload, feed_source, stamp)[0], feed_source, payload


class DiscoverStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "uncreated"
        self.service = DiscoverService(self.root, interests=("evaluation", "AI agents"))

    def tearDown(self):
        self.temp.cleanup()

    def seed(self, articles, as_of=AS_OF):
        self.service.ingest(RefreshBatch(articles=articles), as_of)
        return self.service.generate_digest(as_of)

    def test_first_read_and_not_due_tick_create_nothing(self):
        self.assertEqual(self.service.get_discover_view(AS_OF)["status"], "empty")
        self.assertIsNone(self.service.get_snapshot())
        self.assertIsNone(self.service.get_article("missing"))
        self.assertEqual(self.service.legacy_news(AS_OF), [])
        result = self.service.tick([SOURCE], AS_OF - dt.timedelta(hours=1), fetcher=lambda _: self.fail("Fetched before due"))
        self.assertEqual(result["status"], "not_due")
        self.assertFalse(self.root.exists())

    def test_getters_are_read_only_after_initialisation(self):
        snapshot = self.seed([article("a")])
        before = {path.name: path.read_bytes() for path in self.root.iterdir()}
        for _ in range(3):
            self.service.get_discover_view(AS_OF)
            self.service.get_snapshot(snapshot["snapshot_id"])
            self.service.get_article("a")
            self.service.legacy_news(AS_OF)
        after = {path.name: path.read_bytes() for path in self.root.iterdir()}
        self.assertEqual(before, after)

    def test_sparse_digest_is_honest_and_snapshot_evidence_is_complete(self):
        snapshot = self.seed([article("a"), article("b")])
        self.assertEqual(len(snapshot["items"]), 2)
        self.assertEqual(len(snapshot["generic_items"]), 2)
        self.assertEqual(len(snapshot["candidates"]), 2)
        self.assertEqual(snapshot["comparison_kind"], "first_run")
        self.assertTrue(all(row["change"] == "first_run" for row in snapshot["items"]))
        self.assertIn("Fewer than five", snapshot["message"])
        self.assertEqual(snapshot["timezone"], "Asia/Singapore")
        self.assertTrue(snapshot["algorithm_version"])
        self.assertTrue(snapshot["profile_version"])
        self.assertEqual(self.service.get_snapshot(snapshot["snapshot_id"]), snapshot)

    def test_feed_refresh_cannot_replace_explicit_import_and_still_updates_source_health(self):
        for kind in ("transcript", "newsletter"):
            with self.subTest(kind=kind):
                service = DiscoverService(self.root / kind)
                imported, preview, feed_source, payload = imported_and_feed(kind)
                self.assertEqual(imported.id, preview.id)
                self.assertEqual(imported.url, preview.url)
                service.ingest(RefreshBatch(articles=[imported]), AS_OF, replay=True)
                saved = service.get_article(imported.id)
                snapshot = service.generate_digest(AS_OF)
                for minutes in (1, 2):
                    later = AS_OF + dt.timedelta(minutes=minutes)
                    refreshed = service.refresh_sources([feed_source], later, fetcher=lambda _: payload)
                    self.assertEqual(refreshed["status"], "ok")
                    self.assertEqual(refreshed["articles_received"], 1)
                    self.assertEqual(service.get_article(imported.id), saved)
                    health = next(row for row in service.get_discover_view(later)["sources"]
                                  if row["source_id"] == feed_source.id)
                    self.assertEqual(health["checked_at"], later.isoformat())
                    self.assertEqual(health["last_success_at"], later.isoformat())
                    self.assertEqual(health["status"], "ok")
                generated = service.generate_digest(later)
                self.assertEqual(generated["items"][0]["evidence_kind"], imported.evidence_kind)
                self.assertEqual(generated["items"][0]["excerpt"], imported.excerpt)
                self.assertEqual(service.get_snapshot(snapshot["snapshot_id"]), snapshot)

    def test_feed_preview_can_be_upgraded_and_explicit_reimport_updates_source_text(self):
        for kind in ("transcript", "newsletter"):
            with self.subTest(kind=kind):
                service = DiscoverService(self.root / kind)
                imported, preview, _, _ = imported_and_feed(kind)
                service.ingest(RefreshBatch(articles=[preview]), AS_OF, replay=True)
                first = service.generate_digest(AS_OF)
                self.assertEqual(service.get_article(preview.id)["evidence_kind"], preview.evidence_kind)
                service.ingest(RefreshBatch(articles=[imported]), AS_OF + dt.timedelta(seconds=1))
                upgraded = service.get_article(imported.id)
                self.assertEqual(upgraded["evidence_kind"], imported.evidence_kind)
                self.assertEqual(upgraded["excerpt"], imported.excerpt)
                later = AS_OF + dt.timedelta(minutes=1)
                revised, _, _, _ = imported_and_feed(kind, later, "Explicitly reimported corrected source text.")
                service.ingest(RefreshBatch(articles=[revised]), later)
                current = service.get_article(revised.id)
                self.assertEqual(current["id"], upgraded["id"])
                self.assertEqual(current["published_at"], upgraded["published_at"])
                self.assertEqual(current["fetched_at"], later.isoformat())
                self.assertEqual(current["excerpt"], revised.excerpt)
                self.assertEqual(current["content_hash"], revised.content_hash)
                self.assertNotEqual(current["content_hash"], upgraded["content_hash"])
                self.assertEqual(service.get_snapshot(first["snapshot_id"]), first)

    def test_mixed_batch_order_and_repetition_preserve_explicit_evidence(self):
        for kind in ("transcript", "newsletter"):
            imported, preview, _, _ = imported_and_feed(kind)
            expected = None
            for import_first in (False, True):
                with self.subTest(kind=kind, import_first=import_first):
                    service = DiscoverService(self.root / f"{kind}-{import_first}")
                    ordered = [imported, preview] if import_first else [preview, imported]
                    service.ingest(RefreshBatch(articles=ordered), AS_OF, replay=True)
                    saved = service.get_article(imported.id)
                    self.assertEqual(saved["evidence_kind"], imported.evidence_kind)
                    self.assertEqual(saved["content_hash"], imported.content_hash)
                    self.assertEqual(saved["provenance"], list(imported.provenance))
                    if expected is None:
                        expected = saved
                    self.assertEqual(saved, expected)
                    later = AS_OF + dt.timedelta(minutes=1)
                    service.ingest(RefreshBatch(articles=list(reversed(ordered))), later)
                    self.assertEqual(service.get_article(imported.id), saved)

    def test_import_precedence_does_not_prevent_ordinary_feed_updates(self):
        first = article("feed-story", excerpt="First feed version.")
        saved = self.seed([first])
        later = AS_OF + dt.timedelta(minutes=1)
        revised = article("feed-story", stamp=later, excerpt="Corrected feed version.")
        self.service.ingest(RefreshBatch(articles=[revised]), later)
        current = self.service.get_article(first.id)
        self.assertEqual(current["content_hash"], revised.content_hash)
        self.assertEqual(current["fetched_at"], revised.fetched_at)
        self.assertEqual(current["excerpt"], revised.excerpt)
        self.assertEqual(self.service.get_snapshot(saved["snapshot_id"]), saved)

    def test_full_pool_beyond_one_hundred_is_ranked(self):
        inputs = [article(f"old-{i:03d}", age_hours=72) for i in range(150)]
        inputs += [article("z-newest", title="New evaluation release", age_hours=0)]
        snapshot = self.seed(inputs)
        self.assertEqual(len(snapshot["candidates"]), 151)
        self.assertEqual(snapshot["items"][0]["id"], "z-newest")
        self.assertEqual(snapshot["generic_items"][0]["id"], "z-newest")

    def test_invalid_future_and_stale_dates_are_excluded_with_evidence(self):
        items = [article("valid"), replace(article("invalid"), published_at="not-a-date"),
                 replace(article("naive"), published_at="2026-12-08T20:00:00"),
                 replace(article("undated"), published_at=None), article("future", age_hours=-1),
                 article("old", age_hours=15 * 24),
                 replace(article("future-fetch"), fetched_at=(AS_OF + dt.timedelta(minutes=1)).isoformat())]
        snapshot = self.seed(items)
        self.assertEqual([item["id"] for item in snapshot["items"]], ["valid"])
        self.assertEqual(len(snapshot["excluded_candidates"]), 6)
        self.assertTrue(all(item["exclusion_reason"] for item in snapshot["excluded_candidates"]))
        self.assertEqual(snapshot["excluded_count"], 6)
        self.assertEqual(snapshot["exclusion_counts"]["missing_or_invalid_publication_time"], 3)
        self.assertIn("6 candidate(s) were excluded", self.service.get_discover_view(AS_OF)["message"])

    def test_conservative_duplicates_preserve_distinct_headlines(self):
        first = article("one", title="Agent evaluation results", excerpt="The full first result.")
        duplicate = replace(first, id="copy", url="https://example.com/story/copy")
        distinct = article("different", title="Agent evaluation results", excerpt="A genuinely separate result.")
        snapshot = self.seed([first, duplicate, distinct])
        self.assertEqual(len(snapshot["items"]), 2)
        self.assertIn("different", {item["id"] for item in snapshot["items"]})
        self.assertEqual(snapshot["excluded_candidates"][0]["exclusion_reason"], "conservative_duplicate")

    def test_changes_use_previous_local_date_and_content_hash(self):
        initial = self.seed([article("a")])
        tomorrow = AS_OF + dt.timedelta(days=1)
        changed = article("a", stamp=tomorrow, excerpt="A newly changed source excerpt.")
        self.service.ingest(RefreshBatch(articles=[changed, article("b", stamp=tomorrow)]), tomorrow)
        second = self.service.generate_digest(tomorrow)
        self.assertEqual(second["comparison_kind"], "yesterday")
        self.assertEqual(second["previous_day"], initial["day"])
        self.assertEqual(second["previous_items"], initial["items"])
        self.assertEqual({item["id"]: item["change"] for item in second["items"]}, {"a": "updated", "b": "new"})
        later = self.service.generate_digest(tomorrow + dt.timedelta(days=2))
        self.assertEqual(later["comparison_kind"], "previous_available")
        self.assertIn(second["day"], later["comparison_label"])
        self.assertNotIn("yesterday", later["comparison_label"])

    def test_singapore_midnight_dates_cached_comparison_without_rewriting_evidence(self):
        before = dt.datetime(2026, 12, 9, 15, 59, 59, tzinfo=UTC)
        midnight = before + dt.timedelta(seconds=1)
        prior = before - dt.timedelta(days=1)
        self.seed([article("a", stamp=prior)], prior)
        self.service.ingest(RefreshBatch(articles=[article("b", stamp=before)]), before, replay=True)
        saved = self.service.generate_digest(before)
        self.assertEqual(saved["day"], "2026-12-09")
        self.assertEqual(saved["previous_day"], "2026-12-08")
        self.assertTrue(next(item for item in self.service.legacy_news(before) if item["id"] == "b")["new_since_yesterday"])
        stored_bytes = self.service.path.read_bytes()
        view = self.service.get_discover_view(midnight)
        self.assertEqual(view["day"], "2026-12-10")
        self.assertEqual(view["snapshot_day"], saved["day"])
        self.assertEqual(view["status"], "stale")
        self.assertIn(saved["day"], view["comparison_label"])
        self.assertIn(saved["previous_day"], view["comparison_label"])
        self.assertNotIn("yesterday", view["comparison_label"])
        self.assertTrue(all(not item["new_since_yesterday"] for item in self.service.legacy_news(midnight)))
        self.assertEqual(self.service.get_snapshot(saved["snapshot_id"]), saved)
        self.assertEqual(self.service.path.read_bytes(), stored_bytes)
        fresh = self.service.generate_digest(midnight)
        self.assertEqual(fresh["day"], "2026-12-10")
        self.assertEqual(fresh["previous_day"], saved["day"])
        self.assertEqual(fresh["previous_items"], saved["items"])
        self.assertEqual(fresh["comparison_kind"], "yesterday")
        self.assertTrue(all(item["change"] == "unchanged" for item in fresh["items"]))
        self.assertTrue(fresh["replay"])

    def test_stale_first_digest_has_no_relative_or_invented_comparison(self):
        saved = self.seed([article("a")])
        view = self.service.get_discover_view(AS_OF + dt.timedelta(days=1))
        self.assertEqual(view["comparison_kind"], "first_run")
        self.assertIn(saved["day"], view["comparison_label"])
        self.assertIn("no previous comparison", view["comparison_label"])
        self.assertNotIn("yesterday", view["comparison_label"])

    def test_failed_same_day_refresh_cannot_claim_new_since_yesterday(self):
        self.seed([article("a")])
        tomorrow = AS_OF + dt.timedelta(days=1)
        saved = self.seed([article("b", stamp=tomorrow)], tomorrow)
        self.assertTrue(any(item["new_since_yesterday"] for item in self.service.legacy_news(tomorrow)))
        failed_at = tomorrow + dt.timedelta(seconds=1)
        self.service.ingest(RefreshBatch(statuses=[SourceStatus(SOURCE.id, SOURCE.name, SOURCE.url,
            "error", failed_at.isoformat())]), failed_at)
        view = self.service.get_discover_view(failed_at)
        self.assertEqual(view["status"], "stale")
        self.assertIn(saved["day"], view["comparison_label"])
        self.assertIn(saved["previous_day"], view["comparison_label"])
        self.assertNotIn("yesterday", view["comparison_label"])
        self.assertTrue(all(not item["new_since_yesterday"] for item in self.service.legacy_news(failed_at)))
        self.assertEqual(self.service.get_snapshot(saved["snapshot_id"]), saved)

    def test_post_midnight_undo_is_not_the_previous_daily_digest(self):
        before = dt.datetime(2026, 12, 9, 15, 59, 57, tzinfo=UTC)
        first = self.seed([article("a", stamp=before), article("b", stamp=before)], before)
        self.service.record_feedback("a", "skip", first["snapshot_id"], before + dt.timedelta(seconds=1))
        ordinary = self.service.generate_digest(before + dt.timedelta(seconds=2), replay=True)
        midnight = before + dt.timedelta(seconds=3)
        self.service.record_feedback("a", "undo", ordinary["snapshot_id"], midnight)
        revision = self.service.get_snapshot()
        self.assertTrue(revision["cached_revision"])
        self.assertTrue(revision["retained"])
        self.assertEqual(revision["day"], ordinary["day"])
        self.assertEqual({item["id"] for item in revision["items"]}, {"a", "b"})
        self.assertEqual([item["id"] for item in ordinary["items"]], ["b"])
        # The next ordinary digest must compare against the real prior-day
        # selection, not a cached reading revision created on the new date.
        next_day = self.service.generate_digest(midnight + dt.timedelta(seconds=1))
        self.assertEqual(next_day["comparison_kind"], "yesterday")
        self.assertEqual(next_day["previous_items"], ordinary["items"])
        self.assertEqual({item["id"]: item["change"] for item in next_day["items"]},
                         {"a": "new", "b": "unchanged"})
        self.assertTrue(next_day["replay"])
        self.assertEqual(self.service.get_snapshot(ordinary["snapshot_id"]), ordinary)
        self.assertEqual(self.service.get_snapshot(revision["snapshot_id"]), revision)

    def test_previous_digest_skips_either_revision_flag_and_names_real_gap(self):
        saved = self.seed([article("a")])
        for offset, flag in enumerate(("cached_revision", "retained"), start=1):
            generated = AS_OF + dt.timedelta(days=offset)
            revision = {**saved, "snapshot_id": flag, "day": generated.date().isoformat(),
                        "generated_at": generated.isoformat(), flag: True}
            con = self.service._write()
            try:
                with con:
                    con.execute("INSERT INTO snapshots VALUES (?,?,?,?)", (revision["snapshot_id"],
                        revision["day"], revision["generated_at"], json.dumps(revision)))
            finally:
                con.close()
        after_gap = self.service.generate_digest(AS_OF + dt.timedelta(days=3), replay=True)
        self.assertEqual(after_gap["previous_day"], saved["day"])
        self.assertEqual(after_gap["previous_items"], saved["items"])
        self.assertEqual(after_gap["comparison_kind"], "previous_available")
        self.assertIn(saved["day"], after_gap["comparison_label"])
        self.assertNotIn("yesterday", after_gap["comparison_label"])

    def test_feedback_actions_are_distinct_idempotent_and_reversible(self):
        snap = self.seed([article("a"), article("b")])
        sid = snap["snapshot_id"]
        opened = self.service.record_feedback("a", "open", sid, AS_OF, "open-1")
        self.assertIsNone(opened["feedback"])
        self.assertTrue(opened["opened"])
        self.assertEqual(opened["url"], article("a").url)
        repeated = self.service.record_feedback("a", "open", sid, AS_OF, "open-1")
        self.assertTrue(repeated["idempotent"])
        with self.assertRaises(ValueError):
            self.service.record_feedback("a", "skip", sid, AS_OF, "open-1")
        self.service.record_feedback("a", "useful", sid, AS_OF, "useful-1")
        self.service.record_feedback("a", "skip", sid, AS_OF, "skip-1")
        view = self.service.get_discover_view(AS_OF)
        self.assertEqual(view["undo_story_id"], "a")
        self.assertNotIn("a", {item["id"] for item in view["items"]})
        restored = self.service.record_feedback("a", "undo", sid, AS_OF, "undo-1")
        self.assertEqual(restored["feedback"], "useful")
        self.assertTrue(restored["opened"])
        self.assertIn("a", {item["id"] for item in self.service.get_discover_view(AS_OF)["items"]})
        self.assertIsNone(self.service.get_discover_view(AS_OF)["undo_story_id"])

    def test_feedback_cannot_rewrite_snapshots_or_accept_unrelated_story(self):
        snapshot = self.seed([article("a")])
        original = json.dumps(self.service.get_snapshot(snapshot["snapshot_id"]), sort_keys=True)
        with self.assertRaises(ValueError):
            self.service.record_feedback("missing", "useful", snapshot["snapshot_id"], AS_OF)
        with self.assertRaises(ValueError):
            self.service.record_feedback("a", "useful", "missing", AS_OF)
        with self.assertRaises(ValueError):
            self.service.record_feedback("a", "useful", snapshot["snapshot_id"], AS_OF - dt.timedelta(seconds=1))
        self.service.record_feedback("a", "useful", snapshot["snapshot_id"], AS_OF)
        newer = self.service.generate_digest(AS_OF)
        self.assertNotEqual(newer["snapshot_id"], snapshot["snapshot_id"])
        self.assertEqual(original, json.dumps(self.service.get_snapshot(snapshot["snapshot_id"]), sort_keys=True))

    def test_repeated_same_rating_does_not_require_multiple_undo_actions(self):
        snapshot = self.seed([article("a")])
        sid = snapshot["snapshot_id"]
        self.service.record_feedback("a", "useful", sid, AS_OF, "first")
        self.service.record_feedback("a", "useful", sid, AS_OF, "second")
        undone = self.service.record_feedback("a", "undo", sid, AS_OF, "undo")
        self.assertIsNone(undone["feedback"])

    def test_credential_and_private_destinations_are_not_accepted(self):
        for url in ("https://user:password@example.com/story", "http://127.0.0.1/",
                    "https://example.com/story?api_key=placeholder", "https://example.com/%0d%0aheader"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.service.ingest(RefreshBatch(articles=[replace(article("a"), url=url)]), AS_OF)

    def test_feedback_changes_future_source_and_topic_ranking_with_caps(self):
        seeds = [article(f"seed-{i}", title=f"Evaluation seed {i}", source="preferred") for i in range(5)]
        snapshot = self.seed(seeds)
        for item in snapshot["items"]:
            self.service.record_feedback(item["id"], "useful", snapshot["snapshot_id"], AS_OF)
        self.service.ingest(RefreshBatch(articles=[article("z-preferred", source="preferred"),
                            article("a-neutral", source="neutral"),
                            article("z-topic", source="neutral", title="New evaluation method")]), AS_OF)
        snapshot = self.service.generate_digest(AS_OF)
        scores = {item["id"]: item["score"] for item in snapshot["candidates"]}
        self.assertGreater(scores["z-preferred"], scores["a-neutral"])
        self.assertGreater(scores["z-topic"], scores["a-neutral"])
        self.assertEqual(snapshot["profile"]["source_weights"]["preferred"], 4.0)
        self.assertEqual(snapshot["profile"]["topic_weights"]["evaluation"], 3.0)

    def test_skipped_story_can_be_undone_after_a_new_revision(self):
        first = self.seed([article("a"), article("b")])
        self.service.record_feedback("a", "skip", first["snapshot_id"], AS_OF)
        second = self.service.generate_digest(AS_OF)
        self.assertNotIn("a", {item["id"] for item in second["items"]})
        self.assertEqual(self.service.get_discover_view(AS_OF)["undo_story_id"], "a")
        with patch.object(self.service, "refresh_sources", side_effect=AssertionError("Undo fetched sources")), \
                patch.object(self.service, "generate_digest", side_effect=AssertionError("Undo generated a daily digest")):
            result = self.service.record_feedback("a", "undo", second["snapshot_id"], AS_OF, "restore-a")
        third = self.service.get_snapshot()
        self.assertEqual(result["restored_snapshot_id"], third["snapshot_id"])
        self.assertIn("a", {item["id"] for item in self.service.get_discover_view(AS_OF)["items"]})
        self.assertTrue(third["retained"])
        self.assertTrue(third["cached_revision"])
        self.assertEqual(third["parent_snapshot_id"], second["snapshot_id"])
        self.assertIsNone(third["profile"]["feedback"]["a"]["choice"])
        self.assertNotEqual(third["profile_version"], second["profile_version"])
        for frozen in (first, second):
            self.assertEqual(self.service.get_snapshot(frozen["snapshot_id"]), frozen)
        restored = next(item for item in third["items"] if item["id"] == "a")
        for field in ("published_at", "fetched_at", "content_hash", "url", "excerpt"):
            self.assertEqual(restored[field], first["items"][0][field])
        repeated = self.service.record_feedback("a", "undo", second["snapshot_id"], AS_OF, "restore-a")
        self.assertTrue(repeated["idempotent"])
        self.assertEqual(repeated["restored_snapshot_id"], third["snapshot_id"])
        self.assertEqual(self.service.get_snapshot()["snapshot_id"], third["snapshot_id"])

    def test_undo_does_not_restore_expired_or_absent_frozen_candidates(self):
        for regenerate in (False, True):
            with self.subTest(regenerate=regenerate):
                service = DiscoverService(self.root / str(regenerate))
                service.ingest(RefreshBatch(articles=[article("a")]), AS_OF)
                first = service.generate_digest(AS_OF)
                service.record_feedback("a", "skip", first["snapshot_id"], AS_OF)
                second = service.generate_digest(AS_OF)
                later = AS_OF + dt.timedelta(days=15)
                current = service.generate_digest(later) if regenerate else second
                result = service.record_feedback("a", "undo", current["snapshot_id"], later)
                self.assertNotIn("restored_snapshot_id", result)
                self.assertEqual(service.get_snapshot()["snapshot_id"], current["snapshot_id"])
                self.assertEqual(service.get_discover_view(later)["items"], [])

    def test_cached_undo_explains_restoration_below_new_top_five(self):
        first = self.seed([article("a", age_hours=20)])
        self.service.record_feedback("a", "skip", first["snapshot_id"], AS_OF)
        self.service.ingest(RefreshBatch(articles=[article(identifier, age_hours=0) for identifier in "bcdef"]), AS_OF)
        second = self.service.generate_digest(AS_OF)
        self.assertNotIn("a", {item["id"] for item in second["items"]})
        self.service.record_feedback("a", "undo", second["snapshot_id"], AS_OF)
        restored = self.service.get_snapshot()
        self.assertEqual(len(restored["items"]), 5)
        target = next(item for item in restored["items"] if item["id"] == "a")
        self.assertEqual(target["selection_reason"], "undo_restore")
        self.assertIn("Restored from saved reading by Undo", target["reason"])
        self.assertEqual(restored["candidates"][-1]["id"], "a")
        self.assertNotIn("a", {item["id"] for item in restored["generic_items"]})
        self.assertTrue(restored["retained"])
        from discover.evaluation import _validate_snapshot
        with self.assertRaisesRegex(ValueError, "retained stale snapshots"):
            _validate_snapshot({**restored, "code_commit": "a" * 40})

    def test_failed_cached_undo_rolls_back_preference_and_event(self):
        first = self.seed([article("a")])
        self.service.record_feedback("a", "skip", first["snapshot_id"], AS_OF)
        second = self.service.generate_digest(AS_OF)
        with patch.object(self.service, "_restore_cached_story", side_effect=RuntimeError("Injected failure")):
            with self.assertRaises(RuntimeError):
                self.service.record_feedback("a", "undo", second["snapshot_id"], AS_OF, "retry-undo")
        self.assertEqual(self.service.get_discover_view(AS_OF)["undo_story_id"], "a")
        self.assertEqual(self.service.get_snapshot()["snapshot_id"], second["snapshot_id"])
        retried = self.service.record_feedback("a", "undo", second["snapshot_id"], AS_OF, "retry-undo")
        self.assertFalse(retried["idempotent"])
        self.assertIn("a", {item["id"] for item in self.service.get_discover_view(AS_OF)["items"]})

    def test_all_source_failure_retains_snapshot_and_reports_fresh_health(self):
        good = self.seed([article("a")])
        later = AS_OF + dt.timedelta(minutes=2)
        bad = RefreshBatch(statuses=[SourceStatus("example", "Example News", SOURCE.url, "error", later.isoformat(), message="Failure at https://user:password@example.com/feed sk-placeholder")])
        self.service.ingest(bad, later)
        retained = self.service.generate_digest(later)
        self.assertEqual(retained["snapshot_id"], good["snapshot_id"])
        self.assertTrue(retained["retained"])
        view = self.service.get_discover_view(later)
        self.assertEqual(view["status"], "stale")
        self.assertEqual(view["sources"][0]["status"], "error")
        self.assertEqual(view["sources"][0]["last_success_at"], AS_OF.isoformat())
        self.assertNotIn("password", json.dumps(view))
        self.assertNotIn("sk-placeholder", json.dumps(view))
        self.assertEqual(len(view["items"]), 1)

    def test_partial_failure_and_empty_success_are_not_all_failed(self):
        statuses = [SourceStatus("good", "Good News", "https://example.com/good", "empty", AS_OF.isoformat()),
                    SourceStatus("bad", "Bad News", "https://example.com/bad", "error", AS_OF.isoformat())]
        result = self.service.ingest(RefreshBatch(statuses=statuses), AS_OF)
        self.assertEqual(result["status"], "partial")
        snapshot = self.service.generate_digest(AS_OF)
        self.assertEqual(snapshot["status"], "ready")
        self.assertEqual(snapshot["items"], [])
        self.assertEqual(len(snapshot["sources"]), 2)

    def test_manual_digest_does_not_complete_scheduler_and_tick_is_once_daily(self):
        before = AS_OF - dt.timedelta(hours=1)
        self.seed([article("a", stamp=before)], before)
        due = AS_OF - dt.timedelta(minutes=30)
        calls = []
        def fetch(source):
            calls.append(source.id)
            return FEED
        result = self.service.tick([SOURCE], due, fetcher=fetch)
        self.assertEqual(result["status"], "generated")
        again = self.service.tick([SOURCE], due + dt.timedelta(minutes=1), fetcher=fetch)
        self.assertEqual(again["status"], "already_completed")
        self.assertEqual(calls, [SOURCE.id])
        self.assertEqual(self.service.get_snapshot(result["snapshot_id"])["trigger"], "scheduled")

    def test_daily_schedule_survives_restart_and_exact_local_date_transition(self):
        due = AS_OF - dt.timedelta(minutes=30)  # 07:30 in Singapore.
        calls = []
        def fetch(source):
            calls.append(source.id)
            return FEED
        before = self.service.tick([SOURCE], due - dt.timedelta(minutes=1), fetcher=fetch, replay=True)
        self.assertEqual(before["status"], "not_due")
        self.assertEqual(calls, [])
        self.assertFalse(self.root.exists())
        first = self.service.tick([SOURCE], due, fetcher=fetch, replay=True)
        self.assertEqual(first["status"], "generated")
        self.assertEqual(first["day"], "2026-12-09")
        saved = self.service.get_snapshot(first["snapshot_id"])
        restarted = DiscoverService(self.root, interests=self.service.interests)
        repeated = restarted.tick([SOURCE], due + dt.timedelta(seconds=1), fetcher=fetch)
        self.assertEqual(repeated["status"], "already_completed")
        self.assertEqual(repeated["snapshot_id"], first["snapshot_id"])
        midnight = dt.datetime(2026, 12, 9, 16, 0, 0, tzinfo=UTC)
        self.assertEqual(restarted.get_discover_view(midnight - dt.timedelta(seconds=1))["status"], "ready")
        self.assertEqual(restarted.get_discover_view(midnight)["status"], "stale")
        next_date = restarted.tick([SOURCE], midnight, fetcher=fetch)
        self.assertEqual(next_date["status"], "not_due")
        self.assertEqual(next_date["day"], "2026-12-10")
        self.assertEqual(calls, [SOURCE.id])
        second = restarted.tick([SOURCE], due + dt.timedelta(days=1), fetcher=fetch)
        self.assertEqual(second["status"], "generated")
        self.assertEqual(second["day"], "2026-12-10")
        snapshot = restarted.get_snapshot(second["snapshot_id"])
        self.assertEqual(snapshot["previous_day"], first["day"])
        self.assertEqual(snapshot["previous_items"], saved["items"])
        self.assertEqual(snapshot["comparison_kind"], "yesterday")
        self.assertTrue(snapshot["replay"])
        self.assertEqual(calls, [SOURCE.id, SOURCE.id])
        self.assertEqual(restarted.get_snapshot(first["snapshot_id"]), saved)

    def test_failed_schedule_retries_and_does_not_claim_completion(self):
        due = AS_OF - dt.timedelta(minutes=30)
        def failed(_):
            raise OSError("Synthetic transport failure")
        self.assertEqual(self.service.tick([SOURCE], due, fetcher=failed)["status"], "failed")
        self.assertEqual(self.service.tick([SOURCE], due + dt.timedelta(minutes=1), fetcher=lambda _: self.fail("Early retry"))["status"], "retry_wait")
        result = self.service.tick([SOURCE], due + dt.timedelta(minutes=5), fetcher=lambda _: FEED)
        self.assertEqual(result["status"], "generated")

    def test_expired_scheduler_cannot_overwrite_winner_or_generate_extra_snapshot(self):
        for outer_succeeds in (False, True):
            with self.subTest(outer_succeeds=outer_succeeds):
                service = DiscoverService(Path(self.temp.name) / f"race-{outer_succeeds}")
                due = AS_OF - dt.timedelta(minutes=30)
                refresh = service.refresh_sources
                winner = {}
                first_call = True
                def overlap(sources, stamp, fetcher=None, **kwargs):
                    nonlocal first_call
                    if first_call:
                        first_call = False
                        winner.update(service.tick(sources, due + dt.timedelta(minutes=6), fetcher=lambda _: FEED))
                        if outer_succeeds:
                            return {"successful_sources": 1}
                        raise RuntimeError("Expired older refresh failed after the winner completed")
                    return refresh(sources, stamp, fetcher, **kwargs)
                with patch.object(service, "refresh_sources", side_effect=overlap):
                    older = service.tick([SOURCE], due, fetcher=lambda _: FEED)
                self.assertEqual(winner["status"], "generated")
                self.assertEqual(older["status"], "superseded")
                final = service.tick([SOURCE], due + dt.timedelta(minutes=7), fetcher=lambda _: self.fail("Winner completion was lost"))
                self.assertEqual(final["status"], "already_completed")
                self.assertEqual(final["snapshot_id"], winner["snapshot_id"])
                con = sqlite3.connect(service.path)
                try:
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 1)
                finally:
                    con.close()

    def test_expired_scheduler_cannot_ingest_old_results(self):
        due = AS_OF - dt.timedelta(minutes=30)
        self.root.mkdir()
        con = self.service._write()
        with con:
            con.execute("INSERT INTO scheduled_runs VALUES (?,?,?,?,?,?)", (self.service._day(due), "complete", due.isoformat(), "winner", "", "new-token"))
        con.close()
        result = self.service.ingest(RefreshBatch(articles=[article("stale", stamp=due)]), due,
                                     _lease=(self.service._day(due), "expired-token"))
        self.assertEqual(result["status"], "superseded")
        self.assertIsNone(self.service.get_article("stale"))

    def test_replay_provenance_is_frozen_and_survives_later_normal_generation(self):
        first = self.seed([article("a")])
        self.assertFalse(first["replay"])
        replay = self.service.generate_digest(AS_OF, replay=True)
        self.assertTrue(replay["replay"])
        later = self.service.generate_digest(AS_OF + dt.timedelta(minutes=1))
        self.assertTrue(later["replay"])
        self.assertFalse(self.service.get_snapshot(first["snapshot_id"])["replay"])
        self.assertTrue(self.service.get_snapshot(replay["snapshot_id"])["replay"])

    def test_import_and_refresh_replay_provenance_reaches_generated_snapshot(self):
        self.service.ingest(RefreshBatch(articles=[article("a")]), AS_OF, replay=True)
        self.assertTrue(self.service.generate_digest(AS_OF, trigger="import")["replay"])
        other = DiscoverService(Path(self.temp.name) / "replay-refresh")
        other.refresh_sources([SOURCE], AS_OF, fetcher=lambda _: FEED, replay=True)
        self.assertTrue(other.generate_digest(AS_OF)["replay"])
        scheduled = DiscoverService(Path(self.temp.name) / "replay-scheduled")
        tick = scheduled.tick([SOURCE], AS_OF, fetcher=lambda _: FEED, replay=True)
        self.assertEqual(tick["status"], "generated")
        self.assertTrue(scheduled.get_snapshot(tick["snapshot_id"])["replay"])

    def test_bad_reference_times_zones_and_urls_are_rejected(self):
        with self.assertRaises(ValueError):
            self.service.get_discover_view(dt.datetime(2026, 12, 9))
        with self.assertRaises(ValueError):
            self.service.tick([], AS_OF, brief_time="7:30")
        with self.assertRaises(ValueError):
            self.seed([replace(article("a"), url="javascript:alert(1)")])
        with patch("discover.service.ZoneInfo", side_effect=ZoneInfoNotFoundError):
            zone = resolve_timezone("Asia/Singapore")
            self.assertEqual(AS_OF.astimezone(zone).hour, 8)
            with self.assertRaisesRegex(ValueError, "no UTC fallback"):
                resolve_timezone("America/New_York")

    def test_rank_and_baseline_are_deterministic_under_reordered_input(self):
        records = [article("a", title="Evaluation study"), article("b", age_hours=0), article("c", age_hours=4)]
        first = self.seed(records)
        other = DiscoverService(Path(self.temp.name) / "other", interests=("evaluation", "AI agents"))
        other.ingest(RefreshBatch(articles=list(reversed(records))), AS_OF)
        second = other.generate_digest(AS_OF)
        self.assertEqual(first["items"], second["items"])
        self.assertEqual(first["generic_items"], second["generic_items"])


if __name__ == "__main__":
    unittest.main()
