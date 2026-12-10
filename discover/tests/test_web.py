"""HTTP action tests use fake services and never open sockets."""

import datetime as dt
import io
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from discover.contracts import RefreshBatch, SourceStatus
from discover.service import DiscoverService
from discover.tests.test_service import AS_OF, article
from discover.web import DiscoverWeb, handler_for


class WebTests(unittest.TestCase):
    def test_response_preserves_native_post_origin_without_cross_site_referrers(self):
        handler = object.__new__(handler_for(Mock()))
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.wfile = io.BytesIO()
        handler._send(200, "Preview")
        handler.send_header.assert_any_call("Referrer-Policy", "same-origin")

    def test_redirect_serializes_unicode_and_preserves_existing_uri_escapes(self):
        for target, expected in (("https://example.org/\u2603", "https://example.org/%E2%98%83"),
                                 ("https://example.org/%E2%98%83", "https://example.org/%E2%98%83")):
            with self.subTest(target=target):
                handler = object.__new__(handler_for(Mock()))
                handler.send_response = Mock()
                handler.send_header = Mock(side_effect=lambda name, value: value.encode("latin-1"))
                handler.end_headers = Mock()
                handler.wfile = io.BytesIO()
                handler._send(303, "", target)
                handler.send_header.assert_any_call("Location", expected)

    def test_bad_redirect_is_rejected_before_any_headers(self):
        handler = object.__new__(handler_for(Mock()))
        handler.send_response = Mock()
        with self.assertRaises(ValueError):
            handler._send(303, "", "https://example.org/\r\nInjected: value")
        handler.send_response.assert_not_called()

    def setUp(self):
        self.service = Mock()
        self.service.get_article.return_value = {"url": "https://example.org/changed-current-url"}
        self.service.record_feedback.return_value = {"url": "https://example.org/snapshot-story"}
        self.app = DiscoverWeb(self.service, (), lambda: dt.datetime(2026, 12, 9, tzinfo=dt.timezone.utc))
        self.form = {"csrf": self.app.csrf, "id": "test-story", "snapshot_id": "test-snapshot", "event_id": "test-event"}

    def test_view_only_calls_read_method(self):
        self.app.view()
        self.service.get_discover_view.assert_called_once()
        self.service.refresh_sources.assert_not_called()
        self.service.generate_digest.assert_not_called()

    def test_invalid_csrf_and_unknown_action(self):
        self.assertEqual(self.app.action("/discover/open", {})[0], 403)
        self.assertEqual(self.app.action("/discover/arbitrary", self.form)[0], 404)
        self.service.record_feedback.assert_not_called()

    def test_open_redirect_comes_from_rated_snapshot(self):
        result = self.app.action("/discover/open", dict(self.form, url="https://attacker.example/"))
        self.assertEqual(result[:2], (303, "https://example.org/snapshot-story"))
        self.assertEqual(self.service.record_feedback.call_args.args[1], "open")

    def test_unsafe_stored_destination_rejected(self):
        self.service.record_feedback.return_value = {"url": "javascript:alert(1)"}
        self.assertEqual(self.app.action("/discover/open", self.form)[0], 400)

    def test_useful_does_not_record_open(self):
        self.app.action("/discover/feedback", dict(self.form, action="useful"))
        self.assertEqual(self.service.record_feedback.call_args.args[1], "useful")

    def test_unknown_feedback_rejected(self):
        self.assertEqual(self.app.action("/discover/feedback", dict(self.form, action="delete"))[0], 400)

    def test_refresh_is_guarded(self):
        self.app.refresh_lock.acquire()
        try:
            self.assertEqual(self.app.action("/discover/refresh", self.form)[0], 409)
        finally:
            self.app.refresh_lock.release()
        self.service.refresh_sources.assert_not_called()

    def test_refresh_failure_releases_guard_and_hides_raw_error(self):
        self.service.refresh_sources.side_effect = RuntimeError("private detail not for display")
        result = self.app.action("/discover/refresh", self.form)
        self.assertEqual(result[0], 503)
        self.assertNotIn("private detail", result[2])
        self.assertTrue(self.app.refresh_lock.acquire(blocking=False))
        self.app.refresh_lock.release()


class CachedUndoWebTests(unittest.TestCase):
    """Exercise the native action-to-next-view flow against disposable SQLite."""

    def test_one_click_undo_after_regeneration_restores_saved_story(self):
        self.check_cached_undo(False)

    def test_one_click_undo_preserves_failed_source_and_stale_date_warnings(self):
        self.check_cached_undo(True)

    def check_cached_undo(self, failed):
        with tempfile.TemporaryDirectory() as directory:
            service = DiscoverService(Path(directory))
            service.ingest(RefreshBatch(articles=[article(identifier) for identifier in "abcdef"]), AS_OF)
            first = service.generate_digest(AS_OF)
            service.record_feedback("a", "skip", first["snapshot_id"], AS_OF, "skip-a")
            second = service.generate_digest(AS_OF)
            self.assertEqual(len(second["items"]), 5)
            self.assertNotIn("a", {item["id"] for item in second["items"]})
            now = AS_OF + dt.timedelta(days=1) if failed else AS_OF + dt.timedelta(minutes=1)
            if failed:
                service.ingest(RefreshBatch(statuses=[SourceStatus(
                    "example", "Example News", "https://example.com/feed", "error", now.isoformat(),
                    message="Source unavailable.")]), now)
                self.assertEqual(service.generate_digest(now)["snapshot_id"], second["snapshot_id"])
            before = service.get_discover_view(now)
            app = DiscoverWeb(service, (), lambda: now)
            form = {"csrf": app.csrf, "id": "a", "snapshot_id": second["snapshot_id"],
                    "event_id": "undo-a", "action": "undo"}
            with patch.object(service, "refresh_sources", side_effect=AssertionError("Undo fetched news")), \
                    patch.object(service, "generate_digest", side_effect=AssertionError("Undo generated daily evidence")):
                result = app.action("/discover/feedback", form)
                after = app.view()
                restored_id = after["snapshot_id"]
                repeated = app.action("/discover/feedback", form)
            self.assertEqual(result[:2], (303, "/discover"))
            self.assertIn("restored", result[2])
            self.assertEqual(repeated[:2], (303, "/discover"))
            self.assertEqual(service.get_snapshot()["snapshot_id"], restored_id)
            self.assertNotEqual(restored_id, second["snapshot_id"])
            self.assertIn("a", {item["id"] for item in after["items"]})
            self.assertEqual(len(after["items"]), 5)
            self.assertIsNone(after["undo_story_id"])
            self.assertEqual(after["sources"], before["sources"])
            self.assertEqual(after["snapshot_day"], second["day"])
            self.assertTrue(after["retained"])
            originals = {item["id"]: item for item in first["candidates"]}
            self.assertEqual(set(originals), {item["id"] for item in after["candidates"]})
            for candidate in after["candidates"]:
                for field in ("title", "url", "excerpt", "published_at", "fetched_at", "content_hash"):
                    self.assertEqual(candidate[field], originals[candidate["id"]][field])
            for original in (first, second):
                self.assertEqual(service.get_snapshot(original["snapshot_id"]), original)
            if failed:
                self.assertEqual(after["status"], "stale")
                self.assertIn("refresh failed", after["message"])
                self.assertEqual(after["sources"][0]["status"], "error")
                self.assertEqual(after["sources"][0]["last_success_at"], AS_OF.isoformat())
                self.assertEqual(service.generate_digest(now)["snapshot_id"], restored_id)
            else:
                self.assertEqual(after["status"], "ready")
                self.assertIn("No sources were fetched", after["message"])


if __name__ == "__main__":
    unittest.main()
