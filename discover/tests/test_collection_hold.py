"""Historical collection must stop before profile setup or network activity."""
from contextlib import ExitStack, redirect_stderr
import http.client
import io
import os
from pathlib import Path
import runpy
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

from discover.tools import source_input_check as harness
# Preload the historical parser before monitoring the executable entry point.
from discover.tools import fresh_input_check


ROOT = Path(__file__).resolve().parents[2]


class CollectionHoldTests(unittest.TestCase):
    def assert_collect_stops_before_setup(self, filename):
        script = ROOT / "discover" / "tools" / filename
        errors = io.StringIO()
        # fresh_input_check intentionally configures the shared harness at its
        # executable entry point; restore those globals after each regression.
        with ExitStack() as stack:
            stack.enter_context(patch.multiple(harness, RESOURCES=harness.RESOURCES,
                CODE_FILES=harness.CODE_FILES, validate=harness.validate))
            stack.enter_context(patch.object(sys, "argv", [str(script), "collect"]))
            stack.enter_context(patch.object(sys, "path", list(sys.path)))
            stack.enter_context(redirect_stderr(errors))
            sentinels = []
            for target, name in ((Path, "mkdir"), (Path, "open"), (Path, "write_text"),
                                 (Path, "write_bytes"), (tempfile, "mkdtemp"),
                                 (os.environ, "clear"), (os.environ, "update"),
                                 (socket, "getaddrinfo"), (socket, "socket"),
                                 (http.client.HTTPConnection, "request"), (sys, "addaudithook")):
                sentinels.append(stack.enter_context(patch.object(target, name,
                    side_effect=AssertionError("Collection reached prohibited setup or networking"))))
            with self.assertRaises(SystemExit) as stopped:
                runpy.run_path(str(script), run_name="__main__")
            self.assertEqual(stopped.exception.code, 2)
            for sentinel in sentinels:
                sentinel.assert_not_called()
        message = errors.getvalue()
        self.assertIn("Collection is on hold", message)
        self.assertIn("discover/tools/live_check.py", message)
        self.assertIn("discover/sources.example.json", message)
        self.assertIn("validate mode remains available", message)

    def test_source_input_collect_entrypoint_stops_before_setup(self):
        self.assert_collect_stops_before_setup("source_input_check.py")

    def test_fresh_input_collect_entrypoint_stops_before_setup(self):
        self.assert_collect_stops_before_setup("fresh_input_check.py")

    def test_validate_mode_remains_available(self):
        class ReachedValidationSetup(Exception):
            pass
        with patch.object(sys, "argv", ["source_input_check.py", "validate", "--profile", "existing-profile"]), \
                patch.object(Path, "mkdir", side_effect=ReachedValidationSetup) as setup:
            with self.assertRaises(ReachedValidationSetup):
                harness.main()
            setup.assert_called_once()


if __name__ == "__main__":
    unittest.main()
