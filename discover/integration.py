"""Narrow, side-effect-free-at-import adapters for the leader's optional patch."""

import datetime as dt
import threading
from pathlib import Path

from .contracts import DEFAULT_INTERESTS

_bridges = {}
_lock = threading.Lock()


def get_bridge(project_root, host_config=None):
    """Do not read host secrets or initialise storage while connecting the adapter."""
    from .__main__ import read_sources
    from .service import DiscoverService
    from .web import DiscoverWeb
    root = Path(project_root).resolve()
    settings = host_config or {}
    timezone = settings.get("timezone", "Asia/Singapore")
    key = (str(root), timezone)
    with _lock:
        if key not in _bridges:
            service = DiscoverService(root / "data", timezone=timezone, interests=DEFAULT_INTERESTS)
            _bridges[key] = DiscoverWeb(service, read_sources())
        return _bridges[key]


def empty_host_brief(day):
    """Minimum view data for the unchanged shell; never call build_brief on GET."""
    return {"day": day, "agent": {"status": "no_data"}, "events": [], "due": [],
            "news": [], "learning": [], "clashes": [], "reminders": [],
            "counts": {"mail": 0, "calendar": 0}}


def host_discover_page(host_render, bridge):
    view = bridge.view()
    return host_render(empty_host_brief(view["day"]), page="/discover", discover_view=view)
