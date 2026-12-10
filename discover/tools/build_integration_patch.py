"""Reproduce the applied Discover-only patch against a pinned host baseline.

Accept the exact original host or this exact integration; never write the host.
Reconstruction is hash-checked, not a permissive undo.
"""
from __future__ import annotations
import difflib
import hashlib
from pathlib import Path

BASELINE_SHA256 = "6b727bfee0be60e1924a60d43d8fc757050e4bafce06e1eb032253f57b2522ec"
BASELINE_COMMIT = "ebe2c852c75625b9df90772c406fdc53d9e3dce9"
ORIGINAL_DISCOVER = '''    elif page == "/discover":
        title, subtitle, eyebrow = "Discover", "Recent links from your feeds.", "FEEDS"
        actions = action_form("/refresh", "Refresh feeds", True)
        content = banner("From your feeds", "Mark Useful or Skip as you read.", "◇")
        content += "<div class='page-layout'>" + section("News digest", "Recent stories from configured sources", f"{len(brief['news'])} stories", f"<ul class='list'>{news}</ul>")
        content += "<div class='page-stack'>" + section("Reading queue", "Stories and feedback", "READING", f"<div class='mini-stat'><span>Stories</span><strong>{len(brief['news'])}</strong></div><div class='mini-stat'><span>Feedback</span><strong>Useful / Skip</strong></div><a class='side-action' href='/learning'>View papers →</a>")
        content += note("Sources", "The digest uses configured RSS feeds. Source links open in a new tab; feedback stays local.") + "</div></div>"
'''
INTEGRATED_DISCOVER = '''    elif page == "/discover":
        from discover.ui import render_discover_content
        from discover.integration import get_bridge
        title, subtitle, eyebrow = "Discover", "Your daily reading, with sources and context.", "FEEDS"
        actions = ""
        view = brief.get("_discover_view")
        content = render_discover_content(view if view is not None else get_bridge(ROOT).view(), CSRF)
'''
EDITS = (
    ("from zoneinfo import ZoneInfo\n", "from zoneinfo import ZoneInfo\nfrom discover.integration import handle_host_get, handle_host_post\n"),
    (ORIGINAL_DISCOVER, INTEGRATED_DISCOVER),
    ('            page = url.path\n', '            page = url.path\n            if handle_host_get(self, ROOT, render):\n                return\n'),
    ('        def do_POST(self):\n', '        def do_POST(self):\n            if handle_host_post(self, ROOT, CSRF):\n                return\n'),
)

def _transform(source, *, reverse=False):
    for before, after in reversed(EDITS) if reverse else EDITS:
        old, new = (after, before) if reverse else (before, after)
        if source.count(old) != 1:
            raise ValueError("Host baseline changed; review the integration instead of guessing.")
        source = source.replace(old, new, 1)
    return source

def baseline_source(root):
    current = (Path(root) / "personal_agent.py").read_text(encoding="utf-8")
    if hashlib.sha256(current.encode()).hexdigest() == BASELINE_SHA256:
        return current
    original = _transform(current, reverse=True)
    if hashlib.sha256(original.encode()).hexdigest() != BASELINE_SHA256:
        raise ValueError("Protected host content differs from the pinned baseline.")
    return original

def build_patch(root):
    original = baseline_source(root)
    modified = _transform(original)
    patch = "".join(difflib.unified_diff(original.splitlines(keepends=True), modified.splitlines(keepends=True), fromfile="a/personal_agent.py", tofile="b/personal_agent.py"))
    return patch, modified, BASELINE_SHA256

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    patch, _, baseline = build_patch(root)
    (root / "discover" / "integration.patch").write_text(patch, encoding="utf-8", newline="\n")
    print(f"Wrote reproducible Discover-only patch. Normalized host baseline SHA-256: {baseline}")
