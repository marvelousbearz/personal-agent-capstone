"""Credential-free regression harness with explicit filesystem and network bounds.

This is Python-level containment, not an operating-system security sandbox.
It is intended only for the already statically reviewed project and tests.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=("discover", "baseline", "integrated"), default="discover")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    scratch = root / "data" / "discover-checks"
    scratch.mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = str(scratch)
    test_home = Path(tempfile.mkdtemp(prefix="isolated-profile-"))
    allowed = (root.resolve(), Path(sys.base_prefix).resolve(), Path(sys.executable).resolve().parent)
    # Existing process credentials are neither read nor passed into tested code.
    retained = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH") if key in os.environ}
    os.environ.clear()
    os.environ.update(retained)
    os.environ.update(HOME=str(test_home), USERPROFILE=str(test_home), TEMP=str(scratch), TMP=str(scratch))
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root))
    denials = []

    def within(path, bases):
        return any(path == base or base in path.parents for base in bases)

    def audit(event, arguments):
        if event in ("socket.connect", "socket.connect_ex", "socket.getaddrinfo", "socket.bind", "subprocess.Popen", "os.system", "webbrowser.open"):
            denials.append(event)
            raise PermissionError("External connections, listeners, browsers and subprocesses are denied in tests.")
        if event == "open":
            target, mode, flags = arguments
            if not isinstance(target, (str, bytes, os.PathLike)):
                return
            path = Path(os.fsdecode(target)).resolve()
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if writing and not within(path, (scratch.resolve(),)):
                denials.append("filesystem.write")
                raise PermissionError("Test writes are restricted to the disposable data directory.")
            if not writing and not within(path, allowed):
                denials.append("filesystem.read")
                raise PermissionError("Test reads are restricted to reviewed source and the existing runtime.")
            if not within(path, (scratch.resolve(),)) and path.name.lower() in ("api.txt", ".env", "google_token.json", "qq_mail.json"):
                raise PermissionError("Real credential files are excluded from tests.")
        if event in ("os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.rename", "os.link", "os.symlink"):
            targets = arguments[:2] if event in ("os.rename", "os.link", "os.symlink") else arguments[:1]
            for target in targets:
                if not isinstance(target, (str, bytes, os.PathLike)):
                    continue
                path = Path(os.fsdecode(target)).resolve()
                if not within(path, (scratch.resolve(),)):
                    denials.append("filesystem.mutation")
                    raise PermissionError("Test filesystem mutations are restricted to disposable data.")
        if event in ("os.listdir", "os.scandir") and arguments and arguments[0] is not None:
            if isinstance(arguments[0], (str, bytes, os.PathLike)):
                if not within(Path(os.fsdecode(arguments[0])).resolve(), allowed):
                    raise PermissionError("Directory inspection is restricted to approved source/runtime paths.")
        if event == "ctypes.dlopen":
            raise PermissionError("Dynamic native loading is not allowed after test preflight.")

    # Import all required standard-library helpers before installing the audit hook.
    import email.policy
    import html.parser
    import urllib.request
    import xml.etree.ElementTree
    import zoneinfo
    try:
        zoneinfo.ZoneInfo("Asia/Singapore")
    except zoneinfo.ZoneInfoNotFoundError:
        pass
    sys.addaudithook(audit)
    # Verify denial before loading any project code.
    for operation in (lambda: socket.getaddrinfo("example.org", 443), lambda: subprocess.run(["echo", "denied"]),
                      lambda: (root.parent / "unread_private_probe.txt").read_text(),
                      lambda: (root / "blocked_write_probe.txt").write_text("Must not be written")):
        try:
            operation()
        except PermissionError:
            continue
        raise RuntimeError("Test containment preflight failed.")
    suite_path = root / ("discover/tests" if args.suite == "discover" else "tests")
    if args.suite == "integrated":
        import types
        from discover.tools.build_integration_patch import build_patch
        _, modified, _ = build_patch(root)
        module = types.ModuleType("personal_agent")
        module.__file__ = str(root / "personal_agent.py")
        sys.modules["personal_agent"] = module
        exec(compile(modified, str(root / "personal_agent.py") + " [in-memory integration]", "exec"), module.__dict__)
    suite = unittest.defaultTestLoader.discover(str(suite_path), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    summary = {"suite": args.suite, "tests_run": result.testsRun,
               "failures": [{"test": str(t), "traceback": tb} for t, tb in result.failures],
               "errors": [{"test": str(t), "traceback": tb} for t, tb in result.errors],
               "skipped": [{"test": str(t), "reason": reason} for t, reason in result.skipped],
               "successful": result.wasSuccessful(), "blocked_operations": denials,
               "containment": "Verified Python audit hooks; credential-free disposable data; not an OS sandbox.",
               "allowed_read_roots": [str(p) for p in allowed], "allowed_write_root": str(scratch),
               "python": sys.version.split()[0]}
    # Reports must be placed in the ignored disposable data directory.
    if args.report:
        args.report.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key not in ("failures", "errors", "blocked_operations")}, indent=2))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
