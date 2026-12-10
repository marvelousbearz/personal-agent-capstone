"""Configuration compatibility and fail-closed, read-only startup checks."""

import contextlib
import dataclasses
import io
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from discover.config import ConfigurationError, MAX_CONFIG_BYTES, PROFILE_NAME, read_sources, resolve_settings
from discover.contracts import DEFAULT_INTERESTS


def profile():
    return {"version": 1, "timezone": "Asia/Singapore", "interests": ["science", "technology"],
            "sources": [{"id": "sample", "name": "Example News", "url": "https://example.org/feed", "kind": "feed"}]}


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.data = self.root / "data"

    def tearDown(self):
        self.temporary.cleanup()

    def save(self, payload):
        self.data.mkdir(exist_ok=True)
        path = self.data / PROFILE_NAME
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_missing_profile_preserves_defaults_without_creating_storage(self):
        settings = resolve_settings(self.data)
        self.assertEqual(settings.timezone, "Asia/Singapore")
        self.assertEqual(settings.interests, DEFAULT_INTERESTS)
        self.assertEqual(settings.sources, tuple(read_sources()))
        self.assertFalse(self.data.exists())

    def test_profile_is_read_only_and_returned_settings_are_immutable(self):
        path = self.save(profile())
        before = path.read_bytes()
        with patch.object(socket, "getaddrinfo", side_effect=AssertionError("No DNS during configuration")):
            settings = resolve_settings(self.data)
        self.assertEqual(settings.interests, ("science", "technology"))
        self.assertEqual(settings.sources[0].id, "sample")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(self.data.iterdir()), [path])
        with self.assertRaises(dataclasses.FrozenInstanceError):
            settings.timezone = "UTC"
        with self.assertRaises(dataclasses.FrozenInstanceError):
            settings.sources[0].url = "https://example.org/changed"

    def test_existing_settings_remain_frozen_until_caller_resolves_again(self):
        self.save(profile())
        old = resolve_settings(self.data)
        updated = profile()
        updated["interests"] = ["astronomy"]
        self.save(updated)
        self.assertEqual(old.interests, ("science", "technology"))
        self.assertEqual(resolve_settings(self.data).interests, ("astronomy",))

    def test_profile_overrides_legacy_timezone_fallback(self):
        self.save(profile())
        settings = resolve_settings(self.data, fallback_timezone="Unavailable/LegacyZone")
        self.assertEqual(settings.timezone, "Asia/Singapore")

    def test_legacy_timezone_fallback_is_supported_when_profile_absent(self):
        with patch("discover.service.resolve_timezone") as resolver:
            self.assertEqual(resolve_settings(self.data, fallback_timezone="Test/Legacy").timezone, "Test/Legacy")
        resolver.assert_called_once_with("Test/Legacy")
        self.assertFalse(self.data.exists())

    def test_explicit_options_override_profile_including_empty_source_list(self):
        self.save(profile())
        sources = self.root / "sources.json"
        sources.write_text("[]", encoding="utf-8")
        with patch("discover.service.resolve_timezone"):
            settings = resolve_settings(self.data, timezone="Test/Explicit", interests=["biology"], sources_path=sources)
        self.assertEqual(settings.timezone, "Test/Explicit")
        self.assertEqual(settings.interests, ("biology",))
        self.assertEqual(settings.sources, ())

    def test_empty_profile_sources_allow_import_only_operation(self):
        payload = profile()
        payload["sources"] = []
        self.save(payload)
        self.assertEqual(resolve_settings(self.data).sources, ())

    def test_broken_profile_link_does_not_silently_use_bundled_sources(self):
        with patch.object(Path, "is_symlink", return_value=True), \
                patch("discover.config.read_sources") as defaults:
            with self.assertRaises(ConfigurationError):
                resolve_settings(self.data)
        defaults.assert_not_called()
        self.assertFalse(self.data.exists())

    def test_source_list_compatibility_default_kind_and_canonical_url(self):
        sources = self.root / "sources.json"
        sources.write_text(json.dumps([{"id": "news", "name": "News",
                                        "url": "HTTPS://EXAMPLE.ORG/feed?utm_source=sample"}]), encoding="utf-8")
        result = read_sources(sources)
        self.assertIsInstance(result, list)
        self.assertEqual(result[0].kind, "feed")
        self.assertEqual(result[0].url, "https://example.org/feed")
        from discover.__main__ import read_sources as compatible_reader
        self.assertEqual(compatible_reader(sources), result)

    def test_complete_shape_and_version_are_required(self):
        invalid = [[], {}, {**profile(), "extra": "unused"}, {**profile(), "version": True},
                   {**profile(), "version": "1"}, {**profile(), "version": 2}]
        for field in ("timezone", "sources", "interests"):
            value = profile()
            del value[field]
            invalid.append(value)
        for payload in invalid:
            with self.subTest(payload=payload):
                self.save(payload)
                with self.assertRaises(ConfigurationError):
                    resolve_settings(self.data)
        self.assertFalse((self.data / "discover.sqlite3").exists())

    def test_invalid_profile_cannot_be_hidden_by_cli_overrides(self):
        payload = profile()
        payload["sources"][0]["url"] = "https://name:secret@example.org/feed"
        self.save(payload)
        sources = self.root / "valid-sources.json"
        sources.write_text("[]", encoding="utf-8")
        with self.assertRaises(ConfigurationError) as caught:
            resolve_settings(self.data, timezone="Asia/Singapore", interests=["AI"], sources_path=sources)
        self.assertNotIn("secret", str(caught.exception))
        self.assertNotIn("example.org", str(caught.exception))

    def test_interest_and_timezone_errors_are_sanitized(self):
        for interests in ([], "AI", [None], [""], ["  "], ["x" * 101], list(map(str, range(13))), ["AI\nnews"]):
            with self.subTest(interests=interests):
                self.save({**profile(), "interests": interests})
                with self.assertRaises(ConfigurationError):
                    resolve_settings(self.data)
        self.save({**profile(), "timezone": "Unavailable/SecretValue"})
        with self.assertRaises(ConfigurationError) as caught:
            resolve_settings(self.data)
        self.assertNotIn("SecretValue", str(caught.exception))

    def test_bad_source_types_kinds_fields_ids_and_urls_are_rejected(self):
        sample = profile()["sources"][0]
        invalid = [None, {}, [None], [{"id": "news"}], [{**sample, "extra": 1}],
                   [{**sample, "kind": "newsletter"}], [{**sample, "kind": []}],
                   [{**sample, "name": None}], [{**sample, "id": ""}],
                   [{**sample, "url": "http://127.0.0.1/"}],
                   [{**sample, "url": "https://example.org/?api_key=private"}],
                   [sample, {**sample, "id": " sample "}],
                   [{**sample, "id": str(i)} for i in range(13)]]
        for sources in invalid:
            with self.subTest(sources=sources):
                self.save({**profile(), "sources": sources})
                with self.assertRaises(ConfigurationError):
                    resolve_settings(self.data)

    def test_twelve_sources_are_allowed_and_thirteen_are_rejected_by_legacy_reader(self):
        path = self.root / "source-list.json"
        sources = [{**profile()["sources"][0], "id": str(i)} for i in range(12)]
        path.write_text(json.dumps(sources), encoding="utf-8")
        self.assertEqual(len(read_sources(path)), 12)
        sources.append({**sources[0], "id": "extra"})
        path.write_text(json.dumps(sources), encoding="utf-8")
        with self.assertRaises(ConfigurationError):
            read_sources(path)

    def test_duplicate_json_fields_bad_encoding_and_oversized_files_fail(self):
        path = self.save(profile())
        payloads = [b'{"version":1,"version":1}', b"\xff", b"not-json", b" " * (MAX_CONFIG_BYTES + 1)]
        for raw in payloads:
            with self.subTest(size=len(raw)):
                path.write_bytes(raw)
                with self.assertRaises(ConfigurationError):
                    resolve_settings(self.data)
        path.unlink()
        path.mkdir()
        with self.assertRaises(ConfigurationError):
            resolve_settings(self.data)

    def test_cli_rejects_bad_profile_before_service_or_network_calls(self):
        from discover.__main__ import main
        self.save({**profile(), "timezone": "Unavailable/PrivateValue"})
        with patch("discover.service.DiscoverService") as service, \
                patch.object(socket, "getaddrinfo", side_effect=AssertionError("No DNS")), \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(main(["--data-dir", str(self.data), "refresh"]), 1)
        service.assert_not_called()
        self.assertIn("Discover command failed", stderr.getvalue())
        self.assertNotIn("PrivateValue", stderr.getvalue())
        self.assertFalse((self.data / "discover.sqlite3").exists())

    def test_cli_refresh_and_daily_use_same_profile_as_adapter_loader(self):
        from discover.__main__ import main
        self.save(profile())
        expected = resolve_settings(self.data)
        for command in (["refresh"], ["daily", "--once"]):
            with self.subTest(command=command), patch("discover.service.DiscoverService") as factory, \
                    contextlib.redirect_stdout(io.StringIO()):
                service = factory.return_value
                service.refresh_sources.return_value = {}
                service.generate_digest.return_value = {}
                service.tick.return_value = {}
                self.assertEqual(main(["--data-dir", str(self.data), *command]), 0)
                factory.assert_called_once_with(self.data, timezone=expected.timezone, interests=expected.interests)
                call = service.refresh_sources.call_args if command[0] == "refresh" else service.tick.call_args
                self.assertEqual(call.args[0], expected.sources)
                if command[0] == "daily":
                    self.assertEqual(call.kwargs["brief_time"], "07:30")

    def test_cli_existing_source_and_interest_options_override_profile(self):
        from discover.__main__ import main
        self.save(profile())
        sources = self.root / "empty-sources.json"
        sources.write_text("[]", encoding="utf-8")
        with patch("discover.service.DiscoverService") as factory, contextlib.redirect_stdout(io.StringIO()):
            factory.return_value.refresh_sources.return_value = {}
            factory.return_value.generate_digest.return_value = {}
            result = main(["--data-dir", str(self.data), "--interests", " AI , biology ", "refresh", "--sources", str(sources)])
        self.assertEqual(result, 0)
        factory.assert_called_once_with(self.data, timezone="Asia/Singapore", interests=("AI", "biology"))
        self.assertEqual(factory.return_value.refresh_sources.call_args.args[0], ())

    def test_bundled_example_sets_selected_interests_without_changing_fallback(self):
        source = Path(__file__).resolve().parents[1] / "profile.example.json"
        self.save(json.loads(source.read_text(encoding="utf-8")))
        selected = resolve_settings(self.data)
        fallback = resolve_settings(self.root / "absent")
        self.assertEqual(selected.interests, ("AI", "science", "space", "privacy", "security"))
        self.assertEqual(fallback.interests, ("AI agents", "evaluation", "multimodal AI"))
        self.assertEqual(selected.timezone, fallback.timezone)
        self.assertEqual(selected.sources, fallback.sources)


if __name__ == "__main__":
    unittest.main()
