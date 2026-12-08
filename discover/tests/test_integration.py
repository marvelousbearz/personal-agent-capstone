"""The leader patch is tested in memory; no existing team file is modified."""

import ast
import datetime as dt
import hashlib
import io
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from discover.integration import empty_host_brief, host_discover_page
from discover.tools.build_integration_patch import build_patch


ROOT = Path(__file__).resolve().parents[2]


def load_host(text, label):
    module = types.ModuleType(label)
    module.__file__ = str(ROOT / "personal_agent.py")
    exec(compile(text, module.__file__ + " [controlled test]", "exec"), module.__dict__)
    return module


class IntegrationTests(unittest.TestCase):
    def test_patch_changes_only_named_host_functions(self):
        original = (ROOT / "personal_agent.py").read_text(encoding="utf-8")
        patch_text, modified, _ = build_patch(ROOT)
        before = {node.name: ast.dump(node) for node in ast.parse(original).body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
        after = {node.name: ast.dump(node) for node in ast.parse(modified).body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
        changed = {key for key in before if before[key] != after[key]}
        self.assertEqual(changed, {"build_brief", "render", "serve"})
        self.assertNotIn("scheduler", changed)
        self.assertNotIn("fetch_feeds", changed)
        self.assertNotIn("choose_stories", changed)
        self.assertTrue(patch_text.startswith("--- a/personal_agent.py\n+++ b/personal_agent.py\n"))

    def test_build_patch_never_writes_host(self):
        path = ROOT / "personal_agent.py"
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        build_patch(ROOT)
        self.assertEqual(before, hashlib.sha256(path.read_bytes()).hexdigest())

    def test_protected_page_rendering_is_identical(self):
        original = (ROOT / "personal_agent.py").read_text(encoding="utf-8")
        _, modified, _ = build_patch(ROOT)
        before, after = load_host(original, "baseline_host"), load_host(modified, "integrated_host")
        brief = empty_host_brief("2026-12-09")
        fixed = dt.datetime(2026, 12, 9, 12, tzinfo=dt.timezone(dt.timedelta(hours=8)))
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            for module in (before, after):
                module.DATA = data
                module.DB = data / "agent.sqlite3"
                module.CONFIG = data / "config.json"
                module.QQ_AUTH = data / "qq_mail.json"
                module.CSRF = "synthetic-test-token"
                module.now = lambda: fixed
            for page in ("/", "/calendar", "/inbox", "/learning", "/life-admin"):
                with self.subTest(page=page):
                    self.assertEqual(before.render(brief, page=page), after.render(brief, page=page))

    def test_discover_get_returns_before_shared_brief_generation(self):
        _, modified, _ = build_patch(ROOT)
        host = load_host(modified, "integrated_host")
        captured = {}
        class FakeServer:
            def __init__(self, address, handler): captured["handler"] = handler
            def serve_forever(self): pass
        bridge = Mock()
        with patch.object(host, "ThreadingHTTPServer", FakeServer), patch.object(host, "build_brief", side_effect=AssertionError("Shared brief was touched")), patch.object(host, "get_bridge", return_value=bridge), patch.object(host, "host_discover_page", return_value="Discover only"):
            host.serve(0)
            handler = object.__new__(captured["handler"])
            handler.path = "/discover"
            handler.respond = Mock()
            handler.do_GET()
            handler.respond.assert_called_once_with(200, "Discover only")

    def test_discover_post_returns_before_shared_refresh_or_brief(self):
        _, modified, _ = build_patch(ROOT)
        host = load_host(modified, "integrated_host")
        captured = {}
        class FakeServer:
            def __init__(self, address, handler): captured["handler"] = handler
            def serve_forever(self): pass
        bridge = Mock(); bridge.action.return_value = (303, "/discover", "Saved")
        host.CSRF = "test-token"
        with patch.object(host, "ThreadingHTTPServer", FakeServer), patch.object(host, "build_brief", side_effect=AssertionError("Shared brief was touched")), patch.object(host, "fetch_feeds", side_effect=AssertionError("Learning fetch was touched")), patch.object(host, "get_bridge", return_value=bridge):
            host.serve(0)
            handler = object.__new__(captured["handler"])
            handler.path = "/discover/refresh"
            body = b"csrf=test-token"
            handler.headers = {"Content-Length": str(len(body))}
            handler.rfile = io.BytesIO(body)
            handler.send_response = Mock(); handler.send_header = Mock(); handler.end_headers = Mock()
            handler.do_POST()
            handler.send_response.assert_called_once_with(303)
            bridge.action.assert_called_once()

    def test_host_adapter_never_calls_shared_database(self):
        bridge = Mock(); bridge.view.return_value = {"day": "2026-12-09", "items": []}
        renderer = Mock(return_value="view")
        self.assertEqual(host_discover_page(renderer, bridge), "view")
        self.assertEqual(renderer.call_args.kwargs["page"], "/discover")
        self.assertEqual(renderer.call_args.args[0]["news"], [])


if __name__ == "__main__":
    unittest.main()
