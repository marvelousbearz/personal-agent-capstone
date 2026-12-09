"""Synthetic worksheet tests only; no fixture is an actual participant record."""
import copy
import hashlib
import base64
from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import unittest

from discover.evaluation import comparison_prompt, make_packet
from discover.tests.test_evaluation import observation
from discover.tools.render_evaluation_form import (
    MAX_PACKET_BYTES, OBSERVATION_FIELDS, SCRIPT, read_packet,
    render_evaluation_form, validate_packet, write_form,
)


def demo_packet():
    """Reuse frozen synthetic evidence, discarding every rated fixture field."""
    fixture = observation(participant="synthetic-form-demo")
    return make_packet(fixture["frozen_snapshot"], fixture["outputs"]["plain_model"],
                       fixture["model_metadata"], fixture["participant_id"], fixture["created_at"])


class Page(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.tags, self.payload, self.visible = [], "", ""
        self.hidden = None
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag in ("script", "style"):
            self.hidden = attrs.get("id", tag)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = None

    def handle_data(self, data):
        if self.hidden == "packet-data":
            self.payload += data
        if self.hidden is None:
            self.visible += data


class EvaluationFormTests(unittest.TestCase):
    def test_pristine_packet_round_trips_without_creating_ratings(self):
        packet = demo_packet()
        before = copy.deepcopy(packet)
        page = Page(render_evaluation_form(packet, demo=True))
        context = json.loads(page.payload)
        self.assertEqual(packet, before)
        self.assertEqual(context["packet"], json.loads(json.dumps(packet)))
        self.assertTrue(context["demo"])
        self.assertIn("SYNTHETIC PRACTICE ONLY", page.visible)
        self.assertFalse(context["packet"]["human_confirmed"])
        self.assertTrue(all(row["usefulness"] is None for row in packet["ratings"].values()))
        for tag, attrs in page.tags:
            if tag == "input" and attrs.get("type") == "checkbox":
                self.assertNotIn("checked", attrs)
            if tag == "option":
                self.assertNotIn("selected", attrs)

    def test_visible_digests_follow_frozen_order_and_hide_treatment_metadata(self):
        packet = demo_packet()
        # Unique summaries make ordering testable without relying on repeated source titles.
        for index, system in enumerate(packet["presentation_order"]):
            self.assertEqual(packet["blind_labels"]["ABC"[index]], system)
        page = Page(render_evaluation_form(packet, demo=True))
        self.assertLess(page.visible.index("Digest A"), page.visible.index("Digest B"))
        self.assertLess(page.visible.index("Digest B"), page.visible.index("Digest C"))
        for label, system in zip("ABC", packet["presentation_order"]):
            start = page.visible.index("Digest " + label)
            end = page.visible.index("Digest " + chr(ord(label)+1)) if label != "C" else page.visible.index("Important missed stories")
            body = page.visible[start:end]
            cursor = 0
            for item in packet["outputs"][system]:
                cursor = body.index(item["title"], cursor) + len(item["title"])
                self.assertIn(item["summary"], body)
                self.assertIn(item["reason"], body)
        for private in ("plain_model", "algorithm_version", "profile_version", packet["code_commit"]):
            self.assertNotIn(private, page.visible)

    def test_frozen_json_preserves_hash_sensitive_number_types(self):
        packet = demo_packet()
        page = Page(render_evaluation_form(packet, demo=True))
        context = json.loads(page.payload)
        frozen = json.loads(context["frozen_json"])
        expected = {key: value for key, value in packet.items() if key not in OBSERVATION_FIELDS}
        self.assertEqual(frozen, json.loads(json.dumps(expected)))
        # Emulate concatenation with observation-only JSON, not a JS round-trip of evidence.
        mutable = {key: value for key, value in packet.items() if key in OBSERVATION_FIELDS}
        combined = context["frozen_json"][:-1] + ",\n" + json.dumps(mutable)[1:]
        restored = json.loads(combined)
        canonical = lambda value: json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
        self.assertEqual(canonical(restored), canonical(packet))
        self.assertEqual(hashlib.sha256(canonical(restored["frozen_snapshot"]).encode()).hexdigest(), packet["frozen_snapshot_hash"])

    def test_untrusted_text_cannot_add_html_scripts_or_event_handlers(self):
        packet = demo_packet()
        attack = '</script><img src="https://invalid.example/x" onerror="alert(1)"> & <svg onload="alert(2)">'
        snapshot = copy.deepcopy(packet["frozen_snapshot"])
        # Source and model text are allowed data, so build a valid packet around hostile text.
        for key in ("items", "generic_items"):
            for item in snapshot[key]:
                item["summary"] = attack
                item["reason"] = attack
        packet = make_packet(snapshot, packet["outputs"]["plain_model"], packet["model_metadata"],
                             attack, packet["created_at"])
        page = Page(render_evaluation_form(packet, demo=True))
        self.assertIn(attack, page.visible)
        self.assertFalse(any(tag in ("img", "svg", "iframe") for tag, attrs in page.tags))
        self.assertFalse(any(key.startswith("on") for tag, attrs in page.tags for key in attrs))
        scripts = [attrs for tag, attrs in page.tags if tag == "script"]
        self.assertEqual(len(scripts), 2)
        self.assertFalse(any("src" in attrs for attrs in scripts))
        self.assertEqual(json.loads(page.payload)["packet"]["participant_id"], attack)

    def test_local_only_policy_and_safe_source_links(self):
        page = Page(render_evaluation_form(demo_packet(), demo=True))
        csp = next(attrs["content"] for tag, attrs in page.tags if tag == "meta" and attrs.get("http-equiv") == "Content-Security-Policy")
        self.assertIn("connect-src 'none'", csp)
        self.assertIn("form-action 'none'", csp)
        digest = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", csp)
        links = [attrs for tag, attrs in page.tags if tag == "a"]
        self.assertEqual(len(links), 15)
        for link in links:
            self.assertEqual(link["target"], "_blank")
            self.assertEqual(link["rel"], "noopener noreferrer")
            self.assertEqual(link["referrerpolicy"], "no-referrer")
        for forbidden in ("fetch(", "XMLHttpRequest", "localStorage", "sessionStorage", "document.cookie", "eval("):
            self.assertNotIn(forbidden, SCRIPT)

    def test_author_and_license_credit_is_present_in_all_three_digests(self):
        packet = demo_packet()
        snapshot = copy.deepcopy(packet["frozen_snapshot"])
        byline = 'Demo author <img src="https://invalid.example/credit">'
        for key in ("candidates", "items", "generic_items"):
            for item in snapshot[key]:
                item.update(url="https://www.eff.org/deeplinks/" + item["id"],
                            source_url="https://www.eff.org/rss/updates.xml", source_name="Electronic Frontier Foundation",
                            provenance=["Synthetic credit regression only", "Byline: " + byline])
        items = [{key: item[key] for key in ("id", "summary", "reason")} for item in packet["outputs"]["plain_model"]]
        metadata = dict(packet["model_metadata"], prompt=comparison_prompt(snapshot), raw_output=json.dumps({"items":items}))
        packet = make_packet(snapshot, items, metadata, packet["participant_id"], packet["created_at"])
        page = Page(render_evaluation_form(packet, demo=True))
        self.assertEqual(page.visible.count("Feed byline: " + byline), 15)
        self.assertEqual(page.visible.count("CC BY 4.0"), 15)
        self.assertEqual(page.visible.count("Displayed text may be shortened or transformed"), 15)
        self.assertFalse(any(tag == "img" for tag, attrs in page.tags))
        self.assertNotIn("Shortened source excerpt", page.visible)

    def test_scored_replayed_tampered_or_unknown_packets_rejected(self):
        for mutation in (
            lambda p: p["ratings"]["discover"].update(usefulness=5),
            lambda p: p.update(human_confirmed=True),
            lambda p: p.update(observed_at="2026-12-09T09:05:00+08:00"),
            lambda p: p.update(notes="Changed unscored packet"),
            lambda p: p.update(synthetic=True),
            lambda p: p.update(retrospective=True),
            lambda p: p["frozen_snapshot"].update(replay=True),
            lambda p: p["frozen_snapshot"].update(retained=True),
            lambda p: p.update(candidate_evidence_hash="wrong"),
            lambda p: p["presentation_order"].reverse(),
            lambda p: p.update(extra="unexpected"),
            lambda p: p["outputs"]["plain_model"][0].update(summary="Edited response"),
        ):
            packet = demo_packet(); mutation(packet)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_packet(packet)

    def test_parser_rejects_duplicate_keys_nonfinite_invalid_and_oversize_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic-packet.json"
            for raw in (b'{"schema_version":2,"schema_version":1}', b'{"x":NaN}', b'\xff', b'[]', b'{' , b' ' * (MAX_PACKET_BYTES + 1)):
                path.write_bytes(raw)
                with self.subTest(prefix=raw[:30]), self.assertRaises(ValueError):
                    read_packet(path)

    def test_output_is_exclusive_and_packet_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            packet_path = Path(folder) / "synthetic-packet.json"
            packet_path.write_text(json.dumps(demo_packet()), encoding="utf-8")
            before = packet_path.read_bytes()
            output = Path(folder) / "synthetic-form.html"
            write_form(packet_path, output, demo=True)
            first = output.read_bytes()
            self.assertIn(b"SYNTHETIC PRACTICE ONLY", first)
            with self.assertRaises(FileExistsError):
                write_form(packet_path, output, demo=True)
            self.assertEqual(output.read_bytes(), first)
            self.assertEqual(packet_path.read_bytes(), before)
            with self.assertRaises(ValueError):
                write_form(packet_path, Path(folder) / "wrong.json", demo=True)


if __name__ == "__main__":
    unittest.main()
