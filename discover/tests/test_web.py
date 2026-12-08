"""HTTP action tests use fake services and never open sockets."""

import datetime as dt
import io
import threading
import unittest
from unittest.mock import Mock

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


if __name__ == "__main__":
    unittest.main()
