"""Loopback-only Discover preview server and narrow host integration adapter."""

from __future__ import annotations

import datetime as dt
import hmac
import secrets
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


ACTIONS = {"/discover/refresh", "/discover/feedback", "/discover/open"}


class DiscoverWeb:
    """No mailbox, calendar, model, or shared-database access."""

    def __init__(self, service, sources=(), clock=None):
        self.service = service
        self.sources = tuple(sources)
        self.clock = clock or (lambda: dt.datetime.now(dt.timezone.utc))
        self.csrf = secrets.token_urlsafe(32)
        self.refresh_lock = threading.Lock()

    def view(self):
        return self.service.get_discover_view(self.clock())

    def action(self, path, form, csrf=None):
        """Return (status, location, English message); caller owns HTTP response."""
        if path not in ACTIONS:
            return 404, None, "Unknown Discover action."
        expected = csrf or self.csrf
        supplied = form.get("csrf", "")
        if not isinstance(supplied, str) or not isinstance(expected, str) or not hmac.compare_digest(supplied.encode("utf-8", errors="replace"), expected.encode("utf-8", errors="replace")):
            return 403, None, "Invalid request token."
        try:
            stamp = self.clock()
            if path == "/discover/refresh":
                if not self.refresh_lock.acquire(blocking=False):
                    return 409, None, "A Discover refresh is already running."
                try:
                    self.service.refresh_sources(self.sources, stamp)
                    self.service.generate_digest(stamp, trigger="manual")
                    return 303, "/discover", "Discover sources checked. Review source status for failures."
                finally:
                    self.refresh_lock.release()
            story_id = form.get("id", "")
            snapshot_id = form.get("snapshot_id", "")
            event_id = form.get("event_id") or secrets.token_urlsafe(18)
            if any(not isinstance(value, str) or len(value) > 200 for value in (story_id, snapshot_id, event_id)):
                return 400, None, "Invalid story or interaction identifier."
            if path == "/discover/open":
                from .ingestion import canonical_url
                item = self.service.get_article(story_id)
                if item is None:
                    return 404, None, "This story is no longer available."
                result = self.service.record_feedback(story_id, "open", snapshot_id, stamp, event_id=event_id)
                target = canonical_url(result["url"])
                return 303, target, "Story opened."
            choice = form.get("action", "")
            if choice not in ("useful", "skip", "undo"):
                return 400, None, "Choose Useful, Skip, or Undo."
            result = self.service.record_feedback(story_id, choice, snapshot_id, stamp, event_id=event_id)
            if choice == "undo" and result.get("restored_snapshot_id"):
                return 303, "/discover", "Story restored from saved reading without fetching sources."
            return 303, "/discover", "Preference saved. It will inform future digests."
        except (ValueError, KeyError, TypeError):
            return 400, None, "The Discover request could not be validated. Refresh the page and try again."
        except Exception:
            return 503, None, "Discover could not finish that action. Existing saved results are preserved."


def handler_for(app):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, body, location=None):
            raw = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            # Chromium may send Origin: null for form POSTs under no-referrer.
            # Keep local form origins intact while hiding cross-site referrers.
            self.send_header("Referrer-Policy", "same-origin")
            if location:
                self.send_header("Location", location)
            self.end_headers()
            self.wfile.write(raw)

        def _host_allowed(self):
            host = self.headers.get("Host", "")
            return host in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

        def do_GET(self):
            if not self._host_allowed():
                return self._send(403, "Invalid local host.")
            url = urllib.parse.urlsplit(self.path)
            if url.path == "/":
                return self._send(303, "", "/discover")
            if url.path != "/discover":
                return self._send(404, "Not found.")
            from .ui import standalone_document
            return self._send(200, standalone_document(app.view(), app.csrf))

        def do_POST(self):
            if not self._host_allowed():
                return self._send(403, "Invalid local host.")
            origin = self.headers.get("Origin")
            if origin and origin not in (f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"):
                return self._send(403, "Invalid request origin.")
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self._send(400, "Invalid request length.")
            if not 0 < length <= 10000:
                return self._send(413, "Invalid request size.")
            if self.headers.get("Content-Type", "").split(";", 1)[0] != "application/x-www-form-urlencoded":
                return self._send(415, "Expected a form submission.")
            try:
                data = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8"), max_num_fields=16)
                if any(len(values) != 1 for values in data.values()):
                    return self._send(400, "Repeated form fields are not accepted.")
                form = {key: values[0] for key, values in data.items()}
            except (ValueError, UnicodeError):
                return self._send(400, "Invalid form encoding.")
            status, target, message = app.action(self.path, form)
            if status == 303:
                return self._send(status, "", target)
            return self._send(status, message)

        def log_message(self, *_):
            # Do not log form bodies, source URLs, identifiers, or credentials.
            pass

    return Handler


def make_server(app, port=8766):
    return ThreadingHTTPServer(("127.0.0.1", port), handler_for(app))
