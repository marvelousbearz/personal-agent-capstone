"""Pure-renderer tests: forms, escaped content, truthful states and scoped UI."""

import copy
import re
import unittest
from html.parser import HTMLParser
from unittest.mock import patch

from discover.ui import SCRIPT, STYLE, render_discover_content, standalone_document


def view():
    return {"status": "ready", "day": "2026-12-09", "snapshot_day": "2026-12-09",
            "snapshot_id": "snapshot-one", "generated_at": "2026-12-09T00:00:00+00:00",
            "timezone": "Asia/Singapore", "previous_day": None, "undo_story_id": None,
            "message": "Fewer than five eligible stories are available.", "excluded_count": 0,
            "items": [{"id": "story-one", "title": "New evaluation methods for agents",
                       "url": "https://example.org/story", "source_id": "news",
                       "source_name": "Example News", "source_url": "https://example.org/feed",
                       "published_at": "2026-12-08T23:00:00+00:00", "fetched_at": "2026-12-09T00:00:00+00:00",
                       "excerpt": "A short source excerpt.", "summary": "A short source excerpt.",
                       "reason": "Matches evaluation interests.", "change": "first_run", "feedback": None, "score": 33}],
            "sources": [{"source_id": "news", "source_name": "Example News", "url": "https://example.org/feed",
                         "status": "ok", "checked_at": "2026-12-09T00:00:00+00:00", "item_count": 1,
                         "last_success_at": "2026-12-09T00:00:00+00:00", "message": "Feed parsed."}]}


class Markup(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.forms = []
        self.links = []
        self.tags = []
        self.current = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.tags.append((tag, attributes))
        if tag == "form":
            self.current = {"attributes": attributes, "fields": {}, "buttons": []}
            self.forms.append(self.current)
        elif tag == "input" and self.current is not None:
            name = attributes.get("name")
            self.current["fields"].setdefault(name, []).append(attributes.get("value"))
        elif tag == "button" and self.current is not None:
            self.current["buttons"].append(attributes)
        elif tag == "a":
            self.links.append(attributes)

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


class DiscoverUITests(unittest.TestCase):
    def test_configuration_error_has_no_actions_or_private_input(self):
        data = view()
        data.update(status="configuration_error", undo_story_id="hidden-story",
                    message="private profile value", error="C:/private/profile.json")
        before = copy.deepcopy(data)
        output = render_discover_content(data, "private-csrf")
        parsed = Markup(output)
        self.assertIn("Discover configuration is invalid", output)
        self.assertIn("restart the app", output)
        self.assertIn("Refresh and feedback are paused", output)
        self.assertEqual(parsed.forms, [])
        self.assertEqual(parsed.links, [])
        self.assertTrue(any(attrs.get("role") == "alert" for _, attrs in parsed.tags))
        for private_value in ("private profile value", "C:/private/profile.json", "private-csrf",
                              "hidden-story", "story-one", "New evaluation methods for agents"):
            self.assertNotIn(private_value, output)
        self.assertNotIn("Sources could not be refreshed", output)
        self.assertNotIn("Your first digest starts here", output)
        self.assertEqual(data, before)

    def test_configuration_error_can_render_without_digest_fields_or_io(self):
        with patch("sqlite3.connect", side_effect=AssertionError("Database access")), \
             patch("urllib.request.urlopen", side_effect=AssertionError("Network access")), \
             patch("socket.getaddrinfo", side_effect=AssertionError("DNS access")):
            output = standalone_document({"status": "configuration_error"}, "csrf")
        parsed = Markup(output)
        self.assertEqual(parsed.forms, [])
        self.assertEqual(sum(tag == "h1" for tag, _ in parsed.tags), 1)
        self.assertEqual(sum("data-discover-root" in attrs for _, attrs in parsed.tags), 1)
        self.assertFalse(any(tag == "script" for tag, _ in parsed.tags))

    def test_native_forms_have_csrf_distinct_actions_and_unique_event_ids(self):
        markup = Markup(render_discover_content(view(), "safe-csrf"))
        self.assertEqual(len(markup.forms), 4)
        event_ids = []
        actions = []
        for form in markup.forms:
            self.assertEqual(form["attributes"]["method"], "post")
            self.assertEqual(form["fields"]["csrf"], ["safe-csrf"])
            self.assertEqual(form["fields"]["page"], ["/discover"])
            self.assertTrue(all(len(values) == 1 for values in form["fields"].values()))
            self.assertEqual(form["buttons"][0]["type"], "submit")
            self.assertNotIn("name", form["buttons"][0])
            if form["attributes"]["action"] != "/discover/refresh":
                self.assertEqual(form["fields"]["snapshot_id"], ["snapshot-one"])
                self.assertEqual(form["fields"]["id"], ["story-one"])
                event_ids.extend(form["fields"]["event_id"])
            actions.append((form["attributes"]["action"], form["fields"].get("action")))
        self.assertEqual(len(event_ids), len(set(event_ids)))
        self.assertIn(("/discover/open", None), actions)
        self.assertIn(("/discover/feedback", ["useful"]), actions)
        self.assertIn(("/discover/feedback", ["skip"]), actions)

    def test_all_native_forms_preserve_discover_host_page_context(self):
        data = view()
        data["items"][0]["feedback"] = "useful"
        data["undo_story_id"] = "previously-skipped"
        output = render_discover_content(data, "csrf")
        forms = Markup(output).forms
        self.assertIn("name='page' value='/discover'", output)
        self.assertEqual(len(forms), 6)
        self.assertTrue(all(form["fields"].get("page") == ["/discover"] for form in forms))

    def test_malicious_text_and_attribute_values_are_escaped(self):
        data = view()
        payload = "<img src=x onerror=alert(1)> ' \" &"
        for key in ("id", "title", "summary", "reason", "source_name"):
            data["items"][0][key] = payload
        data["sources"][0]["source_name"] = payload
        data["sources"][0]["message"] = payload
        data["snapshot_id"] = payload
        output = standalone_document(data, payload, payload)
        self.assertNotIn("<img", output)
        self.assertIn("&lt;img", output)
        parsed = Markup(output)
        self.assertFalse(any(tag == "img" for tag, _ in parsed.tags))
        self.assertFalse(any(any(name.startswith("on") for name in attrs) for _, attrs in parsed.tags))
        for form in parsed.forms:
            self.assertEqual(form["fields"]["csrf"], [payload])

    def test_unsafe_urls_are_not_links_or_open_actions(self):
        for unsafe in ("javascript:alert(1)", "data:text/html,danger", "file:///secret", "http://localhost/",
                       "https://user:password@example.org/story", "https://example.org/?token=placeholder"):
            with self.subTest(url=unsafe):
                data = view()
                data["items"][0]["url"] = unsafe
                data["items"][0]["source_url"] = unsafe
                parsed = Markup(render_discover_content(data, "csrf"))
                self.assertEqual(parsed.links, [])
                self.assertNotIn("/discover/open", [form["attributes"]["action"] for form in parsed.forms])

    def test_direct_link_is_available_without_recording_an_open(self):
        parsed = Markup(render_discover_content(view(), "csrf"))
        direct = next(link for link in parsed.links if link["href"] == "https://example.org/story")
        self.assertEqual(direct["target"], "_blank")
        self.assertEqual(direct["rel"], "noopener noreferrer")
        self.assertIn("without recording an open", direct["aria-label"])
        open_form = next(form for form in parsed.forms if form["attributes"]["action"] == "/discover/open")
        self.assertNotIn("target", open_form["attributes"])

    def test_first_run_and_empty_state_do_not_claim_yesterday(self):
        data = {"status": "empty", "day": "2026-12-09", "snapshot_id": None,
                "generated_at": None, "items": [], "sources": [], "previous_day": None}
        output = render_discover_content(data, "csrf")
        self.assertIn("No saved digest yet", output)
        self.assertIn("Your first digest starts here", output)
        self.assertNotIn("yesterday", output)
        self.assertIn("0 of 5 stories", output)
        first = render_discover_content(view(), "csrf")
        self.assertIn("First digest. There is no previous digest", first)

    def test_yesterday_and_older_comparisons_are_distinct(self):
        data = view()
        data["previous_day"] = "2026-12-08"
        self.assertIn("yesterday&#x27;s digest", render_discover_content(data, "csrf"))
        data["previous_day"] = "2026-12-06"
        output = render_discover_content(data, "csrf")
        self.assertIn("previous available digest on 06 December 2026", output)
        self.assertNotIn("yesterday", output)

    def test_stale_digest_uses_dated_comparison_and_explicit_cached_state(self):
        data = view()
        data.update(status="stale", day="2026-12-10", snapshot_day="2026-12-09", previous_day="2026-12-08",
                    message="Source refresh failed; showing the last successful digest.")
        output = render_discover_content(data, "csrf")
        self.assertIn("Saved reading", output)
        self.assertIn("last successful digest", output)
        self.assertIn("Digest dated 09 December 2026", output)
        self.assertNotIn("yesterday", output)

    def test_partial_failure_and_all_failure_show_source_health(self):
        data = view()
        data["sources"].append({"source_id": "bad", "source_name": "Unavailable News", "status": "error",
                                "checked_at": "2026-12-09T00:00:00Z", "item_count": 0,
                                "last_success_at": None, "message": "The source could not be processed."})
        partial = render_discover_content(data, "csrf")
        self.assertIn("1 source could not be refreshed", partial)
        self.assertIn("No successful check recorded", partial)
        self.assertIn("The source could not be processed", partial)
        data["sources"] = data["sources"][1:]
        data.update(status="error", snapshot_id=None, items=[])
        failed = render_discover_content(data, "csrf")
        self.assertIn("Sources could not be refreshed", failed)
        self.assertIn("no successful digest cached yet", failed)

    def test_exclusion_reasons_and_empty_success_are_visible(self):
        data = view()
        data.update(items=[], excluded_count=3, exclusion_counts={"missing_or_invalid_publication_time": 2,
                                                                 "future_publication_time": 1})
        output = render_discover_content(data, "csrf")
        self.assertIn("No eligible stories in this digest", output)
        self.assertIn("3 candidates excluded", output)
        self.assertIn("Missing or invalid publication time: 2", output)
        self.assertIn("Publication date is in the future: 1", output)
        self.assertIn("Unknown dates are not treated as fresh", output)

    def test_useful_state_and_skip_undo_are_explicit(self):
        data = view()
        data["items"][0]["feedback"] = "useful"
        data["undo_story_id"] = "previously-skipped"
        parsed = Markup(render_discover_content(data, "csrf"))
        useful = next(form for form in parsed.forms if form["fields"].get("action") == ["useful"])
        self.assertEqual(useful["buttons"][0]["aria-pressed"], "true")
        undo = [form for form in parsed.forms if form["fields"].get("action") == ["undo"]]
        self.assertEqual(len(undo), 2)
        self.assertEqual({form["fields"]["id"][0] for form in undo}, {"story-one", "previously-skipped"})
        self.assertIn("Marked useful", render_discover_content(data, "csrf"))

    def test_renderer_does_not_mutate_input_or_access_network_or_database(self):
        data = view()
        before = copy.deepcopy(data)
        with patch("sqlite3.connect", side_effect=AssertionError("Database access")), \
             patch("urllib.request.urlopen", side_effect=AssertionError("Network access")), \
             patch("socket.getaddrinfo", side_effect=AssertionError("DNS access")):
            standalone_document(data, "csrf")
        self.assertEqual(data, before)

    def test_no_external_assets_and_enhancement_is_progressive_and_scoped(self):
        output = standalone_document(view(), "csrf")
        parsed = Markup(output)
        self.assertTrue(output.startswith("<!doctype html>"))
        self.assertIn("<html lang='en'>", output)
        self.assertIn("width=device-width", output)
        self.assertFalse(any(tag in ("img", "iframe", "link") for tag, _ in parsed.tags))
        self.assertFalse(any(tag == "script" and "src" in attrs for tag, attrs in parsed.tags))
        self.assertIn("root.addEventListener('submit'", SCRIPT)
        self.assertIn("form.dataset.busy", SCRIPT)
        self.assertIn("window.addEventListener('pageshow'", SCRIPT)
        self.assertNotIn("fetch(", SCRIPT)
        self.assertNotIn("XMLHttpRequest", SCRIPT)
        self.assertNotIn("document.querySelectorAll", SCRIPT)
        self.assertIn("@media(max-width:540px)", STYLE)
        self.assertIn("grid-template-columns:minmax(0,1fr)", STYLE)
        self.assertIn("prefers-reduced-motion", STYLE)
        self.assertIn(":focus-visible", STYLE)
        for selector in re.findall(r"([^{}]+)\{", STYLE):
            if selector.strip().startswith("@"):
                continue
            self.assertTrue(all(part.strip().startswith(".discover-root") for part in selector.split(",")), selector)

    def test_top_five_cap_dates_and_unknown_optional_fields(self):
        data = view()
        data["items"] = [{**data["items"][0], "id": f"story-{i}"} for i in range(8)]
        data["irrelevant_future_extension"] = {"ignored": True}
        output = render_discover_content(data, "csrf")
        self.assertEqual(output.count("<article class='discover-story'"), 5)
        self.assertIn("5 of 5 stories", output)
        self.assertIn("09 Dec, 07:00 UTC+08:00", output)
        self.assertNotIn("irrelevant_future_extension", output)

    def test_replay_is_visibly_distinguished_from_daily_user_evaluation(self):
        data = view()
        data["replay"] = True
        output = render_discover_content(data, "csrf")
        self.assertIn("Replay evidence", output)
        self.assertIn("not evidence of a prospective daily user evaluation", output)


if __name__ == "__main__":
    unittest.main()
