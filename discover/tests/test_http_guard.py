"""Meaningful containment regressions without installing hooks or opening sockets."""
import os
from pathlib import Path
import tempfile
import unittest

from discover.tools.run_checks import TestGuard


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.scratch = Path(self.temp.name).resolve()
        self.root = Path(__file__).resolve().parents[2]
        self.guard = TestGuard(self.root, self.scratch, loopback=True)

    def test_private_repo_data_is_not_a_source_read(self):
        for name in ("data/config.json", "data/agent.sqlite3", "API.txt", ".env"):
            with self.subTest(name=name), self.assertRaises(PermissionError):
                self.guard("open", (str(self.root / name), "r", 0))
        self.guard("open", (str(self.root / "personal_agent.py"), "r", 0))
        self.guard("open", (str(self.scratch / "API.txt"), "w", os.O_WRONLY | os.O_CREAT))

    def test_sqlite_plain_uri_and_escape_paths_are_bounded(self):
        for target in (str(self.root / "data/agent.sqlite3"),
                       (self.root / "data/agent.sqlite3").as_uri() + "?mode=ro",
                       str(self.scratch / ".." / "outside.sqlite3"),
                       "file://remote.invalid/database.sqlite3"):
            with self.subTest(target=target), self.assertRaises(PermissionError):
                self.guard("sqlite3.connect", (target,))
        self.guard("sqlite3.connect", (str(self.scratch / "test.sqlite3"),))
        self.guard("sqlite3.connect", ((self.scratch / "test.sqlite3").as_uri() + "?mode=ro",))
        self.guard("sqlite3.connect", (":memory:",))

    def test_only_registered_ephemeral_listener_is_permitted(self):
        with self.assertRaises(PermissionError):
            self.guard("socket.bind", (None, ("127.0.0.1", 0)))
        self.guard.begin_server()
        self.guard("socket.bind", (None, ("127.0.0.1", 0)))
        class Server:
            server_address, server_port = ("127.0.0.1", 43210), 43210
        self.guard.register_server(Server())
        self.guard("socket.connect", (None, ("127.0.0.1", 43210)))
        self.guard("socket.getaddrinfo", ("127.0.0.1", 43210))
        for address in (("127.0.0.1", 43211), ("0.0.0.0", 43210), ("::1", 43210), ("example.org", 43210)):
            with self.subTest(address=address), self.assertRaises(PermissionError):
                self.guard("socket.connect", (None, address))
        self.guard.end_server()
        with self.assertRaises(PermissionError):
            self.guard("socket.connect", (None, ("127.0.0.1", 43210)))

    def test_bytecode_cannot_bypass_reviewed_source(self):
        path = self.root / "discover" / "__pycache__" / "service.cpython-312.pyc"
        with self.assertRaises(PermissionError):
            self.guard("open", (str(path), "r", 0))
        self.assertEqual(self.guard.denials[-1], "source.bytecode_cache")


if __name__ == "__main__":
    unittest.main()
