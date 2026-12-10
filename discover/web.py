"""Loopback-only Discover preview server and narrow host integration adapter."""

from __future__ import annotations

import datetime as dt
import hmac
import re
import secrets
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


ACTIONS = {"/discover/refresh", "/discover/feedback", "/discover/open"}


class RequestError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def _headers(handler, name):
    if hasattr(handler.headers, "get_all"):
        return handler.headers.get_all(name, [])
    value = handler.headers.get(name)
    return [] if value is None else [value]


def local_request_error(handler, *, post=False):
    port = handler.server.server_port
    hosts = (f"127.0.0.1:{port}", f"localhost:{port}")
    supplied = _headers(handler, "Host")
    if len(supplied) != 1 or supplied[0] not in hosts:
        return 403, "Invalid local host."
    origins = _headers(handler, "Origin")
    if post and (len(origins) > 1 or (origins and origins[0] not in tuple("http://" + host for host in hosts))):
        return 403, "Invalid request origin."
    return None


def read_form(handler):
    """Bound Discover requests before the host's unrelated legacy parser."""
    error = local_request_error(handler, post=True)
    if error:
        raise RequestError(*error)
    lengths = _headers(handler, "Content-Length")
    if _headers(handler, "Transfer-Encoding") or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,5}", lengths[0]):
        raise RequestError(400, "Invalid request length.")
    length = int(lengths[0])
    if not 0 < length <= 10000:
        raise RequestError(413, "Invalid request size.")
    types = _headers(handler, "Content-Type")
    if len(types) != 1 or types[0].split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
        raise RequestError(415, "Expected a form submission.")
    try:
        if hasattr(handler, "connection"):
            handler.connection.settimeout(10)
        raw = handler.rfile.read(length)
        if len(raw) != length:
            raise ValueError("Incomplete body")
        text = raw.decode("utf-8")
        if re.search(r"%(?![0-9a-fA-F]{2})", text):
            raise ValueError("Invalid percent encoding")
        fields = urllib.parse.parse_qs(text, keep_blank_values=True, strict_parsing=True,
                                      encoding="utf-8", errors="strict", max_num_fields=16)
        if any(len(values) != 1 for values in fields.values()):
            raise RequestError(400, "Repeated form fields are not accepted.")
        return {key: values[0] for key, values in fields.items()}
    except (ValueError, UnicodeError, OSError) as exc:
        if isinstance(exc, RequestError):
            raise
        raise RequestError(400, "Invalid form encoding.") from None


def send_response(handler, status, body, location=None):
    if location is not None:
        from .ingestion import canonical_url
        if location != "/discover" and canonical_url(location) != location:
            raise ValueError("Invalid Discover redirect")
        # HTTP header values must be ASCII URIs, including Unicode article paths.
        # Preserve existing escapes so a stored %E2%80%A6 path is not double-encoded.
        location = urllib.parse.quote(location, safe=":/?=&%[]@!$'()*+,;~#")
    raw = body.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    # Preserve native local form origins while hiding cross-site referrers.
    handler.send_header("Referrer-Policy", "same-origin")
    handler.send_header("Connection", "close")
    handler.close_connection = True
    if location:
        handler.send_header("Location", location)
    handler.end_headers()
    handler.wfile.write(raw)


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
            return send_response(self, status, body, location)

        def _host_allowed(self):
            return local_request_error(self) is None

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
            try:
                if self.path not in ACTIONS:
                    raise RequestError(404, "Unknown Discover action.")
                form = read_form(self)
            except RequestError as exc:
                return self._send(exc.status, exc.message)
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
