"""Discover-only adapters for the team's existing rendering and HTTP shell."""

import datetime as dt
import threading
from pathlib import Path

_bridges = {}
_lock = threading.Lock()


class UnavailableDiscover:
    """An invalid local profile must not fetch defaults or change saved data."""

    def view(self):
        return {"status": "configuration_error", "day": dt.datetime.now(dt.timezone.utc).date().isoformat()}

    def action(self, path, form, csrf=None):
        return 503, None, "Discover configuration is invalid. Check your local profile and restart the app."


def get_bridge(project_root, host_config=None):
    """Load Discover settings once per root; restart the process to reload them.

    The host shell still reads its own display-name configuration. This adapter
    neither initiates that read nor retains a supplied legacy host mapping.
    """
    from .config import ConfigurationError, resolve_settings
    from .service import DiscoverService
    from .web import DiscoverWeb
    root = Path(project_root).resolve()
    key = str(root)
    with _lock:
        if key not in _bridges:
            try:
                settings = resolve_settings(root / "data", fallback_timezone=(host_config or {}).get("timezone"))
                service = DiscoverService(root / "data", timezone=settings.timezone, interests=settings.interests)
                _bridges[key] = DiscoverWeb(service, settings.sources)
            except ConfigurationError:
                _bridges[key] = UnavailableDiscover()
        return _bridges[key]


def empty_host_brief(day):
    """Minimum view data for the unchanged shell; never call build_brief on GET."""
    return {"day": day, "agent": {"status": "no_data"}, "events": [], "due": [],
            "news": [], "learning": [], "clashes": [], "reminders": [],
            "counts": {"mail": 0, "calendar": 0}}


def host_discover_page(host_render, bridge):
    view = bridge.view()
    brief = empty_host_brief(view["day"])
    brief["_discover_view"] = view
    return host_render(brief, page="/discover")


def handle_host_get(handler, project_root, host_render):
    """Return whether this request belongs to Discover; never run shared actions."""
    from urllib.parse import urlsplit
    from .web import local_request_error, send_response
    path = urlsplit(handler.path).path
    if path != "/discover" and not path.startswith("/discover/"):
        return False
    error = local_request_error(handler)
    if error:
        send_response(handler, *error)
    elif path != "/discover":
        send_response(handler, 404, "Unknown Discover page.")
    else:
        try:
            bridge = get_bridge(project_root)
            body = host_discover_page(host_render, bridge)
            send_response(handler, 503 if isinstance(bridge, UnavailableDiscover) else 200, body)
        except Exception:
            send_response(handler, 503, "Discover could not load saved results. Please try again.")
    return True


def handle_host_post(handler, project_root, csrf):
    from urllib.parse import urlsplit
    from .web import ACTIONS, read_form, send_response, RequestError
    url = urlsplit(handler.path)
    if url.path != "/discover" and not url.path.startswith("/discover/"):
        return False
    try:
        if handler.path not in ACTIONS:
            raise RequestError(404, "Unknown Discover action.")
        form = read_form(handler)
        status, target, message = get_bridge(project_root).action(url.path, form, csrf=csrf)
        send_response(handler, status, "" if status == 303 else message, target)
    except RequestError as exc:
        send_response(handler, exc.status, exc.message)
    except Exception:
        send_response(handler, 503, "Discover could not finish that action. Existing saved results are preserved.")
    return True
