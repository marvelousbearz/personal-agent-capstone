"""Synthetic validator fixtures only. These records are not user-study evidence."""

import copy
import datetime as dt
import json
import tempfile
import unittest
from unittest.mock import patch

from discover.evaluation import comparison_prompt, evaluate_records as _evaluate_records, make_packet, validate_observation as _validate_observation
from discover.contracts import Article, RefreshBatch
from discover.service import DiscoverService


REFERENCE = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)


def evaluate_records(records, reference_time=REFERENCE):
    return _evaluate_records(records, reference_time)


def validate_observation(record, reference_time=REFERENCE):
    return _validate_observation(record, reference_time)


def observation(day="2026-12-09", participant="synthetic-test-participant"):
    as_of = dt.datetime.fromisoformat(f"{day}T08:50:00+08:00")
    articles = [Article(id=f"fixture-{i}", title=f"Synthetic AI agents story {i}", url=f"https://example.org/{i}",
        source_id="synthetic-source", source_name="Synthetic News", source_url="https://example.org/feed",
        published_at=f"{day}T08:00:00+08:00", fetched_at=as_of.isoformat(),
        excerpt=f"The synthetic evaluation report describes test case {i}.", content_hash=f"fixture-hash-{i}",
        provenance=("Synthetic test evidence",)) for i in range(7)]
    with tempfile.TemporaryDirectory() as temporary:
        service = DiscoverService(temporary)
        service.ingest(RefreshBatch(articles), as_of)
        snapshot = service.generate_digest(as_of)
    snapshot["code_commit"] = "a" * 40
    items = [{"id": item["id"], "summary": item["excerpt"], "reason": "Selected for this synthetic test."}
             for item in snapshot["items"]]
    metadata = {"model": "test-only-model", "prompt": comparison_prompt(snapshot),
        "raw_output": json.dumps({"items": items}),
        "generated_at": f"{day}T09:00:00+08:00"}
    result = make_packet(snapshot, items, metadata, participant, f"{day}T09:01:00+08:00")
    result.update(observed_at=f"{day}T09:05:00+08:00", human_confirmed=True, misses_reviewed=True)
    for row in result["ratings"].values():
        row.update(usefulness=3, novelty=3, reason="Synthetic validator fixture, not an actual rating.")
    return result


class EvaluationTests(unittest.TestCase):
    def test_empty_has_no_scores_or_completed_days(self):
        result = evaluate_records([])
        self.assertFalse(result["five_day_requirement_met"])
        self.assertIsNone(result["systems"]["discover"]["mean_usefulness"])

    def test_packet_is_unscored_and_unconfirmed(self):
        ready = observation()
        packet = make_packet(ready["frozen_snapshot"], ready["outputs"]["plain_model"],
            ready["model_metadata"], "test", ready["created_at"])
        self.assertIsNone(packet["observed_at"])
        self.assertFalse(packet["human_confirmed"])
        self.assertIsNone(packet["ratings"]["discover"]["usefulness"])

    def test_valid_structure_does_not_claim_human_authentication(self):
        result = evaluate_records([observation()])
        self.assertEqual(result["days_per_participant"], {"synthetic-test-participant": 1})
        self.assertIn("not independent authentication", result["verification_limit"])

    def test_repeated_same_day_is_not_five_days(self):
        result = evaluate_records([observation() for _ in range(5)])
        self.assertEqual(result["valid_observations"], 1)
        self.assertEqual(len(result["rejected"]), 4)
        self.assertFalse(result["five_day_requirement_met"])

    def test_five_different_participants_one_day_do_not_count(self):
        result = evaluate_records([observation(participant=f"test-{i}") for i in range(5)])
        self.assertFalse(result["five_day_requirement_met"])

    def test_five_distinct_dates_are_structurally_complete(self):
        result = evaluate_records([observation(f"2026-12-{day:02d}") for day in range(9, 14)])
        self.assertTrue(result["five_day_requirement_met"])

    def test_future_observations_rejected(self):
        result = evaluate_records([observation()], dt.datetime(2026, 12, 8, tzinfo=dt.timezone.utc))
        self.assertEqual(result["valid_observations"], 0)

    def test_nonfinite_out_of_range_and_boolean_ratings_rejected(self):
        for value in (float("nan"), float("inf"), -1, 0, 6, True, "5", None):
            with self.subTest(value=value):
                record = observation(); record["ratings"]["discover"]["usefulness"] = value
                with self.assertRaises(ValueError): validate_observation(record)

    def test_synthetic_retrospective_or_no_person_rejected(self):
        for key, value in (("synthetic", True), ("retrospective", True), ("human_confirmed", False)):
            record = observation(); record[key] = value
            with self.assertRaises(ValueError): validate_observation(record)

    def test_bad_date_and_wrong_local_day_rejected(self):
        for value in ("banana", "2026-13-09", "2026-12-10"):
            record = observation(); record["date"] = value
            with self.assertRaises(ValueError): validate_observation(record)

    def test_duplicate_or_missing_top_five_rejected(self):
        for items in ([{"id": "fixture-0"}]*5, [{"id": f"fixture-{i}"} for i in range(4)]):
            record = observation(); record["outputs"]["discover"] = items
            with self.assertRaises(ValueError): validate_observation(record)

    def test_unknown_item_and_missing_model_output_rejected(self):
        record = observation(); record["outputs"]["plain_model"] = copy.deepcopy(record["outputs"]["plain_model"])
        record["outputs"]["plain_model"][0]["id"] = "invented"
        with self.assertRaises(ValueError): validate_observation(record)
        record = observation(); record["model_metadata"].pop("raw_output")
        with self.assertRaises(ValueError): validate_observation(record)

    def test_misses_must_be_assessed(self):
        record = observation(); record["misses_reviewed"] = False
        with self.assertRaises(ValueError): validate_observation(record)

    def test_category_results_include_denominators(self):
        record = observation()
        record["category_ratings"] = [{"system": "discover", "category": "AI agents", "usefulness": 4}]
        result = evaluate_records([record])
        self.assertEqual(result["category_results"]["AI agents:discover"], {"n": 1, "mean_usefulness": 4.0})

    def test_duplicate_category_system_does_not_inflate_denominator(self):
        for duplicate_name in ("AI agents", " ai AGENTS "):
            record = observation()
            record["category_ratings"] = [
                {"system": "discover", "category": "AI agents", "usefulness": 2},
                {"system": "discover", "category": duplicate_name, "usefulness": 5},
            ]
            result = evaluate_records([record])
            self.assertEqual(result["valid_observations"], 0)
            self.assertEqual(len(result["rejected"]), 1)
            self.assertEqual(result["category_results"], {})

    def test_mutated_source_identity_for_known_id_is_rejected(self):
        for field, value in (("title", "Different source title"), ("url", "https://example.org/invented"),
                             ("source_id", "different-source"), ("excerpt", "Invented source facts"),
                             ("content_hash", "different-hash")):
            record = observation()
            record["outputs"]["plain_model"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_observation(record)

    def test_packet_does_not_share_mutable_snapshot_or_metadata(self):
        existing = observation()
        snapshot = existing["frozen_snapshot"]
        metadata = existing["model_metadata"]
        packet = make_packet(snapshot, existing["outputs"]["plain_model"], metadata, "test", existing["created_at"])
        original = packet["frozen_snapshot"]["candidates"][0]["title"]
        snapshot["candidates"][0]["title"] = "Modified after packet creation"
        metadata["model"] = "Modified model"
        self.assertEqual(packet["frozen_snapshot"]["candidates"][0]["title"], original)
        self.assertEqual(packet["model_metadata"]["model"], "test-only-model")

    def test_hash_and_snapshot_mirrors_are_checked(self):
        for mutation in (
            lambda r: r["frozen_snapshot"].update(message="Changed snapshot"),
            lambda r: r.update(candidate_evidence_hash="0" * 64),
            lambda r: r.update(algorithm_version="changed-version"),
            lambda r: r["candidates"][0].update(title="Changed candidate"),
            lambda r: r["profile"].update(interests=["Changed interest"]),
        ):
            record = observation()
            mutation(record)
            with self.assertRaises(ValueError):
                validate_observation(record)

    def test_generic_newest_five_tie_order_is_checked_at_creation(self):
        ready = observation()
        snapshot = copy.deepcopy(ready["frozen_snapshot"])
        snapshot["generic_items"].reverse()
        with self.assertRaises(ValueError):
            make_packet(snapshot, ready["outputs"]["plain_model"], ready["model_metadata"], "test", ready["created_at"])

    def test_replay_or_invalid_commit_is_rejected_at_packet_creation(self):
        ready = observation()
        for key, value in (("replay", True), ("code_commit", "not-a-commit"), ("generated_at", "2026-12-09T09:02:00+08:00")):
            snapshot = copy.deepcopy(ready["frozen_snapshot"])
            snapshot[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                make_packet(snapshot, ready["outputs"]["plain_model"], ready["model_metadata"], "test", ready["created_at"])

    def test_plain_prompt_and_raw_response_must_match_frozen_context(self):
        for key, value in (("prompt", "An unrelated task"), ("raw_output", "Unstructured text"),
                           ("generated_at", "2026-12-09T08:00:00+08:00")):
            record = observation()
            record["model_metadata"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_observation(record)

    def test_prompt_neutral_order_excludes_treatment_fields(self):
        ready = observation()
        snapshot = copy.deepcopy(ready["frozen_snapshot"])
        snapshot["candidates"].reverse()
        snapshot["previous_items"] = copy.deepcopy(snapshot["items"])
        prompt = comparison_prompt(snapshot)
        context = json.loads(prompt.split("\n", 1)[1])
        self.assertEqual([item["id"] for item in context["candidates"]], sorted(item["id"] for item in snapshot["candidates"]))
        for item in context["candidates"] + context["previous_digest"]:
            self.assertTrue(set(item).isdisjoint({"score", "reason", "summary", "change", "feedback", "topics"}))
        self.assertEqual(context["profile"], snapshot["profile"])

    def test_invalid_category_type_is_rejected_without_aggregation_crash(self):
        for value in (123, [], {}, None):
            record = observation()
            record["category_ratings"] = [{"system": "discover", "category": value, "usefulness": 4}]
            result = evaluate_records([record])
            self.assertEqual(result["valid_observations"], 0)
            self.assertEqual(len(result["rejected"]), 1)

    def test_omitted_cutoff_uses_current_time_and_rejects_future(self):
        record = observation("2026-12-13")
        real_datetime = dt.datetime
        class FixedDatetime(real_datetime):
            @classmethod
            def now(cls, timezone=None):
                return real_datetime(2026, 12, 9, tzinfo=dt.timezone.utc)
        with patch("discover.evaluation.dt.datetime", FixedDatetime):
            result = _evaluate_records([record])
        self.assertEqual(result["valid_observations"], 0)


if __name__ == "__main__":
    unittest.main()
