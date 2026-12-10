"""Guarded regression and actual-host helpers; Python hooks are not an OS sandbox."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
import urllib.parse


def within(path, bases):
    return any(path == base or base in path.parents for base in bases)


class TestGuard:
    """Deny access outside reviewed sources, runtime, and disposable state."""
    def __init__(self, root, scratch, *, loopback=False):
        self.root, self.scratch = Path(root).resolve(), Path(scratch).resolve()
        self.runtime = tuple({Path(sys.base_prefix).resolve(), Path(sys.executable).resolve().parent})
        self.source_files = {self.root / "personal_agent.py", self.root / "config.example.json",
                             self.root / "discover" / "sources.example.json",
                             self.root / "discover" / "profile.example.json",
                             self.root / "discover" / "integration.patch"}
        for directory in (self.root / "discover", self.root / "tests"):
            self.source_files.update(path.resolve() for path in directory.rglob("*.py"))
        self.directories = (self.root / "discover", self.root / "tests", self.scratch, *self.runtime)
        self.loopback = loopback
        self.bind_pending = False
        self.port = None
        self.report_path = None
        self.denials, self.network = [], []

    def deny(self, category):
        self.denials.append(category)
        raise PermissionError("Test guard denied " + category + ".")

    def path(self, value):
        return Path(os.fsdecode(value)).resolve()

    def database_path(self, value):
        value = os.fsdecode(value)
        if value == ":memory:":
            return None
        if value.startswith("file:"):
            parsed = urllib.parse.urlsplit(value)
            if parsed.netloc:
                self.deny("sqlite.remote_uri")
            value = urllib.parse.unquote(parsed.path)
            if os.name == "nt" and len(value) > 2 and value[0] == "/" and value[2] == ":":
                value = value[1:]
        return self.path(value)

    def __call__(self, event, arguments):
        if event in ("socket.bind", "socket.connect", "socket.connect_ex"):
            address = arguments[1]
            expected = 0 if event == "socket.bind" else self.port
            permitted = self.bind_pending if event == "socket.bind" else self.port is not None
            if (not self.loopback or not permitted or not isinstance(address, tuple)
                    or address[:2] != ("127.0.0.1", expected)):
                self.deny(event)
            self.network.append({"event": event, "host": address[0], "port": address[1]})
        if event == "socket.getaddrinfo":
            if not self.loopback or self.port is None or arguments[:2] != ("127.0.0.1", self.port):
                self.deny(event)
        if event in ("socket.sendto", "socket.gethostbyname", "socket.gethostbyaddr",
                     "subprocess.Popen", "os.system", "webbrowser.open", "ctypes.dlopen"):
            self.deny(event)
        if event == "sqlite3.connect":
            path = self.database_path(arguments[0])
            if path is not None and not within(path, (self.scratch,)):
                self.deny("sqlite.path")
        if event == "open" and isinstance(arguments[0], (str, bytes, os.PathLike)):
            path = self.path(arguments[0])
            mode, flags = arguments[1:3]
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or bool(
                flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if writing and not within(path, (self.scratch,)) and path != self.report_path:
                self.deny("filesystem.write")
            if not writing and not (path in self.source_files or within(path, (self.scratch, *self.runtime))):
                # Python tries this path even when the cache does not exist.
                # Deny it and let its source loader fall back to reviewed .py.
                source = path.parent.parent / (path.name.split(".", 1)[0] + ".py")
                if path.parent.name == "__pycache__" and path.suffix == ".pyc" and source in self.source_files:
                    self.deny("source.bytecode_cache")
                self.deny("filesystem.read")
        if event in ("os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.rename", "os.link", "os.symlink"):
            targets = arguments[:2] if event in ("os.rename", "os.link", "os.symlink") else arguments[:1]
            for value in targets:
                if isinstance(value, (str, bytes, os.PathLike)) and not within(self.path(value), (self.scratch,)):
                    self.deny("filesystem.mutation")
        if event in ("os.listdir", "os.scandir"):
            value = arguments[0] if arguments and arguments[0] is not None else os.getcwd()
            if isinstance(value, (str, bytes, os.PathLike)):
                path = self.path(value)
                if path != self.root and not within(path, self.directories):
                    self.deny("filesystem.enumeration")

    def begin_server(self):
        if not self.loopback or self.port is not None or self.bind_pending:
            raise RuntimeError("Only one registered HTTP server is allowed.")
        self.bind_pending = True

    def register_server(self, server):
        if not self.bind_pending or server.server_address[0] != "127.0.0.1":
            raise RuntimeError("Unexpected test listener.")
        self.port = server.server_port
        self.bind_pending = False

    def end_server(self):
        self.port = None
        self.bind_pending = False


def setup_guard(root, *, loopback=False):
    """Install once in a fresh interpreter, before loading project code."""
    root = Path(root).resolve()
    parent = root / "data" / "discover-checks"
    parent.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="isolated-run-", dir=parent)).resolve()
    tempfile.tempdir = str(scratch)
    retained = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH") if key in os.environ}
    os.environ.clear()
    os.environ.update(retained)
    os.environ.update(HOME=str(scratch), USERPROFILE=str(scratch), TEMP=str(scratch), TMP=str(scratch))
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root))
    import email.policy, html.parser, http.client, http.server, ssl, urllib.request
    import xml.etree.ElementTree, zoneinfo
    try:
        zoneinfo.ZoneInfo("Asia/Singapore")
    except zoneinfo.ZoneInfoNotFoundError:
        pass
    guard = TestGuard(root, scratch, loopback=loopback)
    sys.addaudithook(guard)
    canaries = []
    probes = (
        ("external DNS", lambda: socket.getaddrinfo("example.org", 443)),
        ("subprocess", lambda: subprocess.run(["echo", "denied"])),
        ("private file read", lambda: (root / "data" / "unread_private_probe.txt").read_text()),
        ("source write", lambda: (root / "blocked_write_probe.txt").write_text("denied")),
        ("SQLite outside disposable data", lambda: sqlite3.connect(root / "blocked_database_probe.sqlite3")),
        ("unrelated loopback", lambda: guard("socket.connect", (None, ("127.0.0.1", 1)))),
    )
    for name, operation in probes:
        try:
            operation()
        except PermissionError:
            canaries.append(name)
        else:
            raise RuntimeError("Containment preflight failed: " + name)
    guard.preflight_denials = len(guard.denials)
    return guard, canaries


def isolate_host(module, root, profile):
    """Redirect every host path before any host function is called."""
    profile = Path(profile).resolve()
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "config.example.json").write_text((Path(root) / "config.example.json").read_text(), encoding="utf-8")
    module.ROOT = profile
    module.DATA = profile / "data"
    module.DB = module.DATA / "agent.sqlite3"
    module.CONFIG = module.DATA / "config.json"
    module.TOKEN = module.DATA / "google_token.json"
    module.QQ_AUTH = module.DATA / "qq_mail.json"
    module.KEY_FILE = profile / "API.txt"
    module.CSRF = "synthetic-host-csrf"
    module.FLASH.clear()
    return module


def load_host(root, profile, *, baseline=False, name="personal_agent"):
    root = Path(root).resolve()
    if baseline:
        from discover.tools.build_integration_patch import baseline_source
        source = baseline_source(root)
        label = str(root / "personal_agent.py") + " [pinned baseline]"
    else:
        source = (root / "personal_agent.py").read_text(encoding="utf-8")
        label = str(root / "personal_agent.py")
    module = types.ModuleType(name)
    module.__file__ = str(root / "personal_agent.py")
    sys.modules[name] = module
    exec(compile(source, label, "exec"), module.__dict__)
    module.TEST_SOURCE_SHA256 = hashlib.sha256(source.encode("utf-8")).hexdigest()
    return isolate_host(module, root, profile)


def write_report(path, summary, guard):
    if path is None:
        path = guard.scratch / "report.json"
    path = Path(path).resolve()
    parent = guard.root / "data" / "discover-checks"
    if not path.is_relative_to(parent) or path.parent not in (parent, guard.scratch):
        raise ValueError("Report must be directly under data/discover-checks or this isolated run.")
    guard.report_path = path
    try:
        path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    finally:
        guard.report_path = None
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=("discover", "baseline", "integrated"), default="discover")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    guard, canaries = setup_guard(root)
    host = load_host(root, guard.scratch / "host", baseline=args.suite == "baseline")
    suite_path = root / ("discover/tests" if args.suite == "discover" else "tests")
    suite = unittest.defaultTestLoader.discover(str(suite_path), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    summary = {"suite": args.suite, "host_source": "pinned baseline" if args.suite == "baseline" else "actual on-disk source",
               "host_sha256": host.TEST_SOURCE_SHA256, "tests_run": result.testsRun,
               "failures": [{"test": str(t), "traceback": tb} for t, tb in result.failures],
               "errors": [{"test": str(t), "traceback": tb} for t, tb in result.errors],
               "skipped": [{"test": str(t), "reason": reason} for t, reason in result.skipped],
               "successful": result.wasSuccessful(), "blocked_operations": guard.denials,
               "denial_canaries": canaries,
               "containment": "Python audit hooks; reviewed source allowlist and disposable host/SQLite paths; not an OS sandbox.",
               "allowed_write_root": str(guard.scratch), "python": sys.version.split()[0]}
    report = write_report(args.report, summary, guard)
    print(json.dumps({key: value for key, value in summary.items() if key not in ("failures", "errors", "blocked_operations")}, indent=2))
    print("Report: " + str(report))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
