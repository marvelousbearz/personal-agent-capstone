"""Read-only Discover configuration shared by the CLI and team adapter.

Callers keep the returned immutable settings for their process lifetime. Edits
to discover-profile.json take effect after restarting that process.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .contracts import DEFAULT_INTERESTS, Source

PROFILE_NAME = "discover-profile.json"
MAX_CONFIG_BYTES = 128 * 1024
MAX_SOURCES = 12
SOURCE_KINDS = frozenset(("feed", "rss", "atom", "reddit", "youtube"))


class ConfigurationError(ValueError):
    """A sanitized configuration failure safe to display without input values."""


@dataclass(frozen=True)
class DiscoverSettings:
    timezone: str
    interests: tuple[str, ...]
    sources: tuple[Source, ...]


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConfigurationError("Configuration contains duplicate fields.")
        result[key] = value
    return result


def _read_json(path):
    try:
        with Path(path).open("rb") as stream:
            payload = stream.read(MAX_CONFIG_BYTES + 1)
        if len(payload) > MAX_CONFIG_BYTES:
            raise ConfigurationError("Configuration exceeds the 128 KiB limit.")
        return json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_object)
    except ConfigurationError:
        raise
    except (OSError, ValueError, UnicodeError, RecursionError):
        raise ConfigurationError("Configuration must be a readable UTF-8 JSON file.") from None


def _text(value, maximum, field):
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ConfigurationError(f"Configuration contains an invalid {field}.")
    return value.strip()


def _timezone(value):
    from .service import resolve_timezone

    name = _text(value, 100, "timezone")
    try:
        resolve_timezone(name)
    except (ValueError, TypeError):
        raise ConfigurationError("The configured timezone is unavailable in this environment.") from None
    return name


def _interests(values):
    if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 12:
        raise ConfigurationError("Provide one to twelve nonempty interests, each at most 100 characters.")
    return tuple(_text(value, 100, "interest") for value in values)


def _sources(payload):
    from .ingestion import canonical_url

    if not isinstance(payload, list) or len(payload) > MAX_SOURCES:
        raise ConfigurationError("Source configuration must be a list of at most twelve sources.")
    result = []
    for row in payload:
        if (not isinstance(row, dict) or not {"id", "name", "url"} <= row.keys()
                or not row.keys() <= {"id", "name", "url", "kind"}):
            raise ConfigurationError("Each source requires id, name and url, with an optional kind.")
        identifier = _text(row["id"], 200, "source identifier")
        name = _text(row["name"], 120, "source name")
        kind = row.get("kind", "feed")
        if not isinstance(kind, str) or kind not in SOURCE_KINDS:
            raise ConfigurationError("A source kind is not supported for refresh.")
        try:
            url = canonical_url(row["url"])
        except (ValueError, TypeError):
            raise ConfigurationError("Each source requires a public HTTP(S) URL without credentials.") from None
        result.append(Source(identifier, url, name, kind))
    if len({source.id for source in result}) != len(result):
        raise ConfigurationError("Source IDs must be unique.")
    return tuple(result)


def read_sources(path=None):
    """Read the existing source-list format without creating state or fetching."""
    selected = Path(path) if path is not None else Path(__file__).with_name("sources.example.json")
    return list(_sources(_read_json(selected)))


def resolve_settings(data_dir, *, timezone=None, interests=None, sources_path=None,
                     fallback_timezone=None):
    """Resolve explicit CLI options, then the complete profile, then defaults.

    A present profile is fully validated even when explicit options override it.
    ``fallback_timezone`` supports legacy adapters without reading host config.
    Loading has no cache, network, directory creation or database side effects.
    """
    profile_path = Path(data_dir).resolve() / PROFILE_NAME
    try:
        present = profile_path.exists() or profile_path.is_symlink()
    except OSError:
        raise ConfigurationError("The Discover profile could not be inspected.") from None
    if present:
        payload = _read_json(profile_path)
        if not isinstance(payload, dict) or set(payload) != {"version", "timezone", "interests", "sources"}:
            raise ConfigurationError("The Discover profile requires version, timezone, interests and sources only.")
        if type(payload["version"]) is not int or payload["version"] != 1:
            raise ConfigurationError("The Discover profile version must be 1.")
        base_timezone = _timezone(payload["timezone"])
        base_interests = _interests(payload["interests"])
        base_sources = _sources(payload["sources"])
    else:
        base_timezone = fallback_timezone if fallback_timezone is not None else "Asia/Singapore"
        base_interests = DEFAULT_INTERESTS
        base_sources = None
    return DiscoverSettings(
        _timezone(timezone if timezone is not None else base_timezone),
        _interests(interests if interests is not None else base_interests),
        tuple(read_sources(sources_path)) if sources_path is not None else (
            base_sources if base_sources is not None else tuple(read_sources())),
    )
