"""Pinned-baseline ownership checks for the actual integrated host file."""

import ast
import datetime as dt
import hashlib
import io
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from discover.integration import empty_host_brief, host_discover_page, get_bridge, _bridges
from discover.tools.build_integration_patch import build_patch, baseline_source


ROOT = Path(__file__).resolve().parents[2]


def load_host(text, label):
    module = types.ModuleType(label)
    module.__file__ = str(ROOT / "personal_agent.py")
    exec(compile(text, module.__file__ + " [controlled test]", "exec"), module.__dict__)
    return module


class IntegrationTests(unittest.TestCase):
    def test_patch_changes_only_named_host_functions(self):
        original = baseline_source(ROOT)
        patch_text, modified, _ = build_patch(ROOT)
        self.assertEqual(modified, (ROOT / "personal_agent.py").read_text(encoding="utf-8"))
        before = {node.name: ast.dump(node) for node in ast.parse(original).body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
        after = {node.name: ast.dump(node) for node in ast.parse(modified).body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
        changed = {key for key in before if before[key] != after[key]}
        self.assertEqual(changed, {"render", "serve"})
        old_render = next(node for node in ast.parse(original).body if isinstance(node, ast.FunctionDef) and node.name == "render")
        new_render = next(node for node in ast.parse(modified).body if isinstance(node, ast.FunctionDef) and node.name == "render")
        self.assertEqual(ast.dump(old_render.args), ast.dump(new_render.args))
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
        original = baseline_source(ROOT)
        modified = (ROOT / "personal_agent.py").read_text(encoding="utf-8")
        before, after = load_host(original, "baseline_host"), load_host(modified, "integrated_host")
        brief = empty_host_brief("2026-12-09")
        fixed = dt.datetime(2026, 12, 9, 12, tzinfo=dt.timezone(dt.timedelta(hours=8)))
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            (data / "config.example.json").write_text((ROOT / "config.example.json").read_text(encoding="utf-8"), encoding="utf-8")
            for module in (before, after):
                module.ROOT = data
                module.DATA = data
                module.DB = data / "agent.sqlite3"
                module.CONFIG = data / "config.json"
                module.QQ_AUTH = data / "qq_mail.json"
                module.TOKEN = data / "google_token.json"
                module.KEY_FILE = data / "API.txt"
                module.CSRF = "synthetic-test-token"
                module.now = lambda: fixed
            for page in ("/", "/calendar", "/inbox", "/learning", "/life-admin"):
                with self.subTest(page=page):
                    self.assertEqual(before.render(brief, page=page), after.render(brief, page=page))

    def test_discover_get_returns_before_shared_brief_generation(self):
        modified = (ROOT / "personal_agent.py").read_text(encoding="utf-8")
        host = load_host(modified, "integrated_host")
        captured = {}
        class FakeServer:
            def __init__(self, address, handler): captured["handler"] = handler
            def serve_forever(self): pass
        with patch.object(host, "ThreadingHTTPServer", FakeServer), patch.object(host, "build_brief", side_effect=AssertionError("Shared brief was touched")), patch.object(host, "handle_host_get", return_value=True) as dispatch:
            host.serve(0)
            handler = object.__new__(captured["handler"])
            handler.path = "/discover"
            handler.respond = Mock()
            handler.do_GET()
            dispatch.assert_called_once_with(handler, host.ROOT, host.render)
            handler.respond.assert_not_called()

    def test_discover_post_returns_before_shared_refresh_or_brief(self):
        modified = (ROOT / "personal_agent.py").read_text(encoding="utf-8")
        host = load_host(modified, "integrated_host")
        captured = {}
        class FakeServer:
            def __init__(self, address, handler): captured["handler"] = handler
            def serve_forever(self): pass
        host.CSRF = "test-token"
        with patch.object(host, "ThreadingHTTPServer", FakeServer), patch.object(host, "build_brief", side_effect=AssertionError("Shared brief was touched")), patch.object(host, "fetch_feeds", side_effect=AssertionError("Learning fetch was touched")), patch.object(host, "handle_host_post", return_value=True) as dispatch:
            host.serve(0)
            handler = object.__new__(captured["handler"])
            handler.path = "/discover/refresh"
            body = b"csrf=test-token"
            handler.headers = {"Content-Length": str(len(body))}
            handler.rfile = io.BytesIO(body)
            handler.send_response = Mock(); handler.send_header = Mock(); handler.end_headers = Mock()
            handler.do_POST()
            dispatch.assert_called_once_with(handler, host.ROOT, "test-token")
            handler.send_response.assert_not_called()

    def test_host_adapter_never_calls_shared_database(self):
        bridge = Mock(); bridge.view.return_value = {"day": "2026-12-09", "items": []}
        renderer = Mock(return_value="view")
        self.assertEqual(host_discover_page(renderer, bridge), "view")
        self.assertEqual(renderer.call_args.kwargs["page"], "/discover")
        self.assertEqual(renderer.call_args.args[0]["news"], [])
        self.assertEqual(renderer.call_args.args[0]["_discover_view"], bridge.view.return_value)

    def test_direct_render_preserves_existing_call_contract_without_writes(self):
        host = load_host((ROOT / "personal_agent.py").read_text(encoding="utf-8"), "direct_host")
        with tempfile.TemporaryDirectory() as temp:
            host.ROOT = Path(temp)
            with patch.object(host, "config", return_value={"name": "Test", "timezone": "Asia/Singapore"}), patch.object(host, "build_brief", side_effect=AssertionError("Unexpected host generation")), patch.object(host, "db", side_effect=AssertionError("Unexpected shared database")):
                markup = host.render(empty_host_brief("2026-12-09"), page="/discover")
            self.assertIn("name='page' value='/discover'", markup)
            self.assertIn("/discover/refresh", markup)
            self.assertFalse((host.ROOT / "data").exists())
            _bridges.pop(str(host.ROOT.resolve()), None)

    def test_invalid_profile_is_cached_unavailable_until_restart_without_database(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            data.mkdir()
            profile = data / "discover-profile.json"
            profile.write_text("not JSON", encoding="utf-8")
            bridge = get_bridge(root)
            self.assertEqual(bridge.view()["status"], "configuration_error")
            self.assertEqual(bridge.action("/discover/refresh", {"csrf": "test"})[0], 503)
            profile.unlink()
            self.assertIs(bridge, get_bridge(root))
            self.assertFalse((data / "discover.sqlite3").exists())
            _bridges.pop(str(root.resolve()), None)
            self.assertNotEqual(get_bridge(root).view()["status"], "configuration_error")
            self.assertFalse((data / "discover.sqlite3").exists())
            _bridges.pop(str(root.resolve()), None)


if __name__ == "__main__":
    unittest.main()
