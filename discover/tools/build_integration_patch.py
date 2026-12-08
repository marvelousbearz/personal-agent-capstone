"""Build an UNAPPLIED leader patch from an exact baseline; never edit the host."""

from __future__ import annotations

import difflib
import hashlib
from pathlib import Path


def build_patch(root):
    root = Path(root)
    source = root / "personal_agent.py"
    original = source.read_text(encoding="utf-8")
    modified = original
    edits = [
        ("from zoneinfo import ZoneInfo\n", "from zoneinfo import ZoneInfo\nfrom discover.integration import get_bridge, host_discover_page\n"),
        ('    news, papers = choose_stories(con,"news"), choose_stories(con,"paper")\n',
         '    news = get_bridge(ROOT, config()).service.legacy_news(now())\n    papers = choose_stories(con,"paper")\n'),
        ('def render(brief, notice="", page="/", calendar_month=None, calendar_day=None):\n',
         'def render(brief, notice="", page="/", calendar_month=None, calendar_day=None, discover_view=None):\n'),
        ('            page = url.path\n',
         '            page = url.path\n            if page == "/discover":\n                return self.respond(200, host_discover_page(render, get_bridge(ROOT, config())))\n'),
        ('            page = form.get("page", ["/"])[0]\n',
         '            if self.path in ("/discover/refresh", "/discover/feedback", "/discover/open"):\n'
         '                if any(len(values) != 1 for values in form.values()):\n'
         '                    return self.respond(400, "Repeated form fields are not accepted.")\n'
         '                status, location, message = get_bridge(ROOT, config()).action(\n'
         '                    self.path, {key: values[0] for key, values in form.items()}, csrf=CSRF)\n'
         '                if status == 303:\n'
         '                    self.send_response(303)\n'
         '                    self.send_header("Location", location)\n'
         '                    self.send_header("Cache-Control", "no-store")\n'
         '                    self.end_headers()\n'
         '                    return\n'
         '                return self.respond(status, message)\n'
         '            page = form.get("page", ["/"])[0]\n'),
    ]
    for before, after in edits:
        if modified.count(before) != 1:
            raise ValueError("Host baseline changed; review the integration patch instead of guessing.")
        modified = modified.replace(before, after, 1)
    start = modified.index('    elif page == "/discover":\n')
    end = modified.index('    elif page == "/learning":\n', start)
    modified = modified[:start] + (
        '    elif page == "/discover":\n'
        '        from discover.ui import render_discover_content\n'
        '        title, subtitle, eyebrow = "Discover", "Your daily reading, with sources and context.", "FEEDS"\n'
        '        actions = ""\n'
        '        view = discover_view if discover_view is not None else get_bridge(ROOT, config()).view()\n'
        '        content = render_discover_content(view, CSRF)\n'
    ) + modified[end:]
    patch = "".join(difflib.unified_diff(original.splitlines(keepends=True), modified.splitlines(keepends=True),
        fromfile="a/personal_agent.py", tofile="b/personal_agent.py"))
    return patch, modified, hashlib.sha256(source.read_bytes()).hexdigest()


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    patch, _, baseline = build_patch(root)
    target = root / "discover" / "integration.patch"
    target.write_text(patch, encoding="utf-8", newline="\n")
    print(f"Wrote unapplied integration patch. Host SHA-256: {baseline}")
