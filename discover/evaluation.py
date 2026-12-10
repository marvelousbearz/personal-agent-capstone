"""Prospective evaluation records. Synthetic data never counts as human evidence."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import random
import re
from pathlib import Path


SYSTEMS = ("discover", "generic", "plain_model")
SCALE = {1: "Irrelevant", 2: "Slightly useful", 3: "Useful", 4: "Very useful", 5: "Highly useful"}
EVIDENCE_FIELDS = ("id", "title", "url", "source_id", "source_name", "source_url",
                   "published_at", "fetched_at", "excerpt", "content_hash", "kind",
                   "evidence_kind", "provenance")


def _timestamp(value):
    stamp = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("Evaluation timestamps must include a timezone offset.")
    return stamp


def _rating(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Ratings must be numeric values from 1 to 5.")
    if not math.isfinite(value) or not 1 <= value <= 5:
        raise ValueError("Ratings must be finite values from 1 to 5.")
    return value


def _canonical(value):
    try:
        return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, TypeError):
        raise ValueError("Evaluation evidence must be finite JSON data.") from None


def _copy(value):
    return json.loads(_canonical(value))


def _hash(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _evidence(item):
    if not isinstance(item, dict) or any(field not in item for field in EVIDENCE_FIELDS):
        raise ValueError("Every candidate requires complete frozen Article evidence.")
    for field in EVIDENCE_FIELDS:
        if field == "provenance":
            if not isinstance(item[field], (list, tuple)) or any(not isinstance(value, str) for value in item[field]):
                raise ValueError("Article provenance must contain strings.")
        elif not isinstance(item[field], str) or (field != "excerpt" and not item[field].strip()):
            raise ValueError("Article identity and timestamp fields must be nonempty strings.")
    from .ingestion import canonical_url
    canonical_url(item["url"])
    canonical_url(item["source_url"])
    _timestamp(item["published_at"])
    _timestamp(item["fetched_at"])
    return {field: _copy(item[field]) for field in EVIDENCE_FIELDS}


def _candidate_map(items):
    if not isinstance(items, list) or len(items) < 5:
        raise ValueError("The frozen pool needs at least five eligible candidates.")
    candidates = {}
    for item in items:
        evidence = _evidence(item)
        if evidence["id"] in candidates:
            raise ValueError("The candidate pool contains duplicate IDs.")
        candidates[evidence["id"]] = evidence
    return candidates


def _validate_digest(items, candidates, label):
    if not isinstance(items, list) or len(items) != 5:
        raise ValueError(f"{label} requires exactly five items for a complete daily observation.")
    identifiers = [item.get("id") for item in items if isinstance(item, dict)]
    if len(identifiers) != 5 or any(not isinstance(value, str) for value in identifiers) or len(set(identifiers)) != 5:
        raise ValueError(f"{label} requires five distinct story IDs.")
    if not set(identifiers).issubset(candidates):
        raise ValueError(f"{label} includes a story outside the frozen candidate pool.")
    for item in items:
        if _canonical(_evidence(item)) != _canonical(candidates[item["id"]]):
            raise ValueError(f"{label} changes the source evidence for a frozen story ID.")


def _plain_items(items, candidates):
    """Expand ID/summary/reason output with evidence; reject conflicting supplied facts."""
    if not isinstance(items, list):
        raise ValueError("Plain-model output requires an items array.")
    normalized = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item["id"] not in candidates:
            raise ValueError("Plain-model output includes an unknown story ID.")
        frozen = candidates[item["id"]]
        for field in EVIDENCE_FIELDS:
            if field in item and _canonical(item[field]) != _canonical(frozen[field]):
                raise ValueError("Plain-model output contradicts the frozen source evidence.")
        result = _copy(frozen)
        for field in ("summary", "reason"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError("Plain-model output requires an English summary and reason for each item.")
            result[field] = item[field]
        normalized.append(result)
    _validate_digest(normalized, candidates, "plain_model")
    return normalized


def _newest_ids(candidates):
    # This is the service's explicit generic baseline tie order.
    return [item["id"] for item in sorted(candidates.values(),
            key=lambda item: (-_timestamp(item["published_at"]).timestamp(), item["id"]))[:5]]


def _validate_snapshot(snapshot):
    if not isinstance(snapshot, dict):
        raise ValueError("A frozen digest snapshot is required.")
    required = ("snapshot_id", "day", "timezone", "generated_at", "algorithm_version", "profile_version", "code_commit")
    if any(not isinstance(snapshot.get(key), str) or not snapshot[key].strip() for key in required):
        raise ValueError("The snapshot needs its date, timezone, timestamps and complete version metadata.")
    if not re.fullmatch(r"[0-9a-f]{40}", snapshot["code_commit"]):
        raise ValueError("Record a full 40-character Git commit SHA.")
    if snapshot.get("replay", False) is not False or snapshot.get("retained", False) is not False:
        raise ValueError("Replayed or retained stale snapshots cannot create prospective observations.")
    if snapshot.get("status") != "ready":
        raise ValueError("A successfully generated digest snapshot is required.")
    from .service import resolve_timezone
    zone = resolve_timezone(snapshot["timezone"])
    generated = _timestamp(snapshot["generated_at"])
    day = dt.date.fromisoformat(snapshot["day"])
    if generated.astimezone(zone).date() != day:
        raise ValueError("The snapshot generation date does not match its local day.")
    if not isinstance(snapshot.get("profile"), dict) or _hash(snapshot["profile"]) != snapshot["profile_version"]:
        raise ValueError("The snapshot profile does not match its recorded profile version.")
    candidates = _candidate_map(snapshot.get("candidates"))
    for item in candidates.values():
        if _timestamp(item["published_at"]) > generated or _timestamp(item["fetched_at"]) > generated:
            raise ValueError("Candidate evidence cannot come from after snapshot generation.")
    for system, key in (("discover", "items"), ("generic", "generic_items")):
        _validate_digest(snapshot.get(key), candidates, system)
    if [item["id"] for item in snapshot["generic_items"]] != _newest_ids(candidates):
        raise ValueError("The generic baseline must be the deterministic newest five, tied by story ID.")
    if not isinstance(snapshot.get("sources", []), list):
        raise ValueError("Snapshot source status must be a list.")
    return candidates


def _validate_model_metadata(metadata, snapshot, plain_items, candidates, created):
    if not isinstance(metadata, dict) or any(not isinstance(metadata.get(field), str) or not metadata[field].strip()
            for field in ("model", "prompt", "raw_output", "generated_at")):
        raise ValueError("Plain-model metadata requires model, prompt, raw_output and generated_at.")
    generated = _timestamp(metadata["generated_at"])
    if not _timestamp(snapshot["generated_at"]) <= generated <= created:
        raise ValueError("Plain-model generation must follow the snapshot and precede the comparison packet.")
    if metadata["prompt"] != comparison_prompt(snapshot):
        raise ValueError("The plain-model prompt does not match the frozen task and context.")
    try:
        raw = json.loads(metadata["raw_output"])
    except (ValueError, TypeError):
        raise ValueError("Plain-model raw_output must preserve the actual JSON items response.") from None
    if not isinstance(raw, dict) or "items" not in raw:
        raise ValueError("Plain-model raw_output requires a JSON object with an items array.")
    if _canonical(_plain_items(raw["items"], candidates)) != _canonical(plain_items):
        raise ValueError("The plain-model comparison differs from its preserved raw response.")


def make_packet(snapshot, plain_model_items, model_metadata, participant_id, created_at):
    """Build an unscored comparison packet; never manufacture participant ratings."""
    if not isinstance(participant_id, str) or not participant_id.strip():
        raise ValueError("A pseudonymous participant ID is required.")
    created = _timestamp(created_at)
    snapshot = _copy(snapshot)
    candidates = _validate_snapshot(snapshot)
    from .service import resolve_timezone
    if created.astimezone(resolve_timezone(snapshot["timezone"])).date().isoformat() != snapshot["day"]:
        raise ValueError("A prospective packet must be created on the snapshot's local date.")
    outputs = {"discover": _copy(snapshot["items"]), "generic": _copy(snapshot["generic_items"]),
               "plain_model": _plain_items(plain_model_items, candidates)}
    _validate_model_metadata(model_metadata, snapshot, outputs["plain_model"], candidates, created)
    order = list(SYSTEMS)
    seed = hashlib.sha256((snapshot["snapshot_id"] + participant_id).encode()).hexdigest()
    random.Random(seed).shuffle(order)
    labels = dict(zip("ABC", order))
    return {
        "schema_version": 2, "participant_id": participant_id,
        "date": snapshot["day"], "timezone": snapshot.get("timezone", "Asia/Singapore"),
        "created_at": created.isoformat(), "snapshot_id": snapshot["snapshot_id"],
        "algorithm_version": snapshot["algorithm_version"], "profile_version": snapshot["profile_version"],
        "code_commit": snapshot["code_commit"], "snapshot_generated_at": snapshot["generated_at"],
        "profile": _copy(snapshot["profile"]), "source_status": _copy(snapshot.get("sources", [])),
        "candidates": _copy(snapshot["candidates"]), "outputs": outputs,
        "frozen_snapshot": snapshot, "frozen_snapshot_hash": _hash(snapshot),
        "candidate_evidence_hash": _hash(candidates),
        "presentation_order": order, "blind_labels": labels,
        "model_metadata": _copy(model_metadata), "rating_scale": dict(SCALE),
        "observed_at": None, "human_confirmed": False, "retrospective": False,
        "synthetic": False, "ratings": {name: {"usefulness": None, "novelty": None, "reason": ""} for name in SYSTEMS},
        "misses_reviewed": False, "important_misses": [], "category_ratings": [],
        "notes": "A real participant must complete this record. Do not fill missing observations with an agent.",
    }


def validate_observation(record, reference_time=None):
    """Validate structural evidence; this cannot authenticate a human's identity."""
    cutoff = dt.datetime.now(dt.timezone.utc) if reference_time is None else _timestamp(reference_time)
    required = ("participant_id", "snapshot_id", "algorithm_version", "code_commit", "timezone")
    if any(not isinstance(record.get(key), str) or not record[key].strip() for key in required):
        raise ValueError("Participant, snapshot, version, commit and timezone are required.")
    if record.get("schema_version") != 2:
        raise ValueError("A version 2 packet with frozen snapshot evidence is required.")
    snapshot = record.get("frozen_snapshot")
    candidates = _validate_snapshot(snapshot)
    if record.get("frozen_snapshot_hash") != _hash(snapshot) or record.get("candidate_evidence_hash") != _hash(candidates):
        raise ValueError("The frozen evidence does not match its recorded hash.")
    mirrors = {"snapshot_id": "snapshot_id", "date": "day", "timezone": "timezone",
               "algorithm_version": "algorithm_version", "profile_version": "profile_version",
               "code_commit": "code_commit", "snapshot_generated_at": "generated_at", "profile": "profile",
               "candidates": "candidates"}
    if any(_canonical(record.get(key)) != _canonical(snapshot.get(field)) for key, field in mirrors.items()):
        raise ValueError("Packet metadata or candidates contradict the frozen snapshot.")
    if _canonical(record.get("source_status")) != _canonical(snapshot.get("sources", [])):
        raise ValueError("Packet source status contradicts the frozen snapshot.")
    if record.get("synthetic") is not False or record.get("retrospective") is not False:
        raise ValueError("Synthetic or retrospective records cannot count as prospective daily use.")
    if record.get("human_confirmed") is not True:
        raise ValueError("Actual human participation must be explicitly confirmed.")
    date = dt.date.fromisoformat(record["date"])
    created, observed = _timestamp(record["created_at"]), _timestamp(record["observed_at"])
    from .service import resolve_timezone
    zone = resolve_timezone(record["timezone"])
    if observed.astimezone(zone).date() != date or created.astimezone(zone).date() != date:
        raise ValueError("Creation and observation must occur on the recorded local date.")
    if observed < created:
        raise ValueError("Observation precedes the comparison packet.")
    if _timestamp(snapshot["generated_at"]) > created:
        raise ValueError("Snapshot generation cannot follow packet creation.")
    if observed > cutoff:
        raise ValueError("An observation cannot be in the future.")
    if sorted(record.get("presentation_order", [])) != sorted(SYSTEMS):
        raise ValueError("Presentation order must contain each comparison system once.")
    if set(record.get("outputs", {})) != set(SYSTEMS):
        raise ValueError("All three paired outputs must be preserved.")
    for system in SYSTEMS:
        _validate_digest(record["outputs"][system], candidates, system)
        entry = record.get("ratings", {}).get(system, {})
        _rating(entry.get("usefulness")); _rating(entry.get("novelty"))
        if not isinstance(entry.get("reason"), str) or not entry["reason"].strip():
            raise ValueError("Each digest needs the participant's rating explanation.")
    if record.get("blind_labels") != dict(zip("ABC", record["presentation_order"])):
        raise ValueError("Blind labels do not match the preserved presentation order.")
    for system, field in (("discover", "items"), ("generic", "generic_items")):
        if _canonical(record["outputs"][system]) != _canonical(snapshot[field]):
            raise ValueError("A system digest differs from the preserved snapshot output.")
    if [item["id"] for item in record["outputs"]["generic"]] != _newest_ids(candidates):
        raise ValueError("The generic output is not the deterministic newest-five baseline.")
    _validate_model_metadata(record.get("model_metadata"), snapshot,
                             record["outputs"]["plain_model"], candidates, created)
    if record.get("misses_reviewed") is not True:
        raise ValueError("Important missed stories must be explicitly assessed.")
    from .ingestion import canonical_url
    if not isinstance(record.get("important_misses", []), list):
        raise ValueError("Important misses must be a list.")
    for missed in record.get("important_misses", []):
        if not isinstance(missed, dict):
            raise ValueError("Each important miss requires a record.")
        canonical_url(missed["url"])
        if missed.get("stage") not in ("ingestion", "selection") or not isinstance(missed.get("reason"), str) or not missed["reason"].strip():
            raise ValueError("Each important miss requires stage and reason.")
    if not isinstance(record.get("category_ratings", []), list):
        raise ValueError("Category ratings must be a list.")
    rated_categories = set()
    for rating in record.get("category_ratings", []):
        if not isinstance(rating, dict) or rating.get("system") not in SYSTEMS or not isinstance(rating.get("category"), str) or not rating["category"].strip():
            raise ValueError("Category ratings require a known system and category.")
        _rating(rating.get("usefulness"))
        identity = (rating["category"].strip().casefold(), rating["system"])
        if identity in rated_categories:
            raise ValueError("Each category/system pair may be rated only once per observation.")
        rated_categories.add(identity)
    return record


def evaluate_records(records, reference_time=None):
    reference_time = dt.datetime.now(dt.timezone.utc) if reference_time is None else _timestamp(reference_time)
    valid, rejected, identities = [], [], set()
    for index, record in enumerate(records):
        try:
            validate_observation(record, reference_time)
            identity = (record["participant_id"], record["date"])
            if identity in identities:
                raise ValueError("Duplicate participant/day; repeated rows do not create extra days.")
            identities.add(identity); valid.append(record)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            rejected.append({"record_index": index, "reason": str(exc)})
    participants = sorted({r["participant_id"] for r in valid})
    counts = {p: len({r["date"] for r in valid if r["participant_id"] == p}) for p in participants}
    by_system = {}
    for system in SYSTEMS:
        by_system[system] = {
            "observations": len(valid),
            "mean_usefulness": round(sum(r["ratings"][system]["usefulness"] for r in valid)/len(valid), 3) if valid else None,
            "mean_novelty": round(sum(r["ratings"][system]["novelty"] for r in valid)/len(valid), 3) if valid else None,
        }
    categories = {}
    for record in valid:
        for row in record.get("category_ratings", []):
            key = row["category"] + ":" + row["system"]
            categories.setdefault(key, []).append(row["usefulness"])
    return {
        "valid_observations": len(valid), "rejected": rejected,
        "days_per_participant": counts,
        "five_day_requirement_met": any(days >= 5 for days in counts.values()),
        "verification_limit": "Internal evidence consistency, hashes and self-attested human participation; not independent authentication. A wholly fabricated packet with recomputed hashes cannot be authenticated without external evidence.",
        "status": "Results unavailable" if not valid else "Prospective pilot results; inspect versions and limitations",
        "systems": by_system,
        "daily_differences": [{"date": r["date"], "participant_id": r["participant_id"],
            "discover_minus_generic": r["ratings"]["discover"]["usefulness"]-r["ratings"]["generic"]["usefulness"],
            "discover_minus_plain_model": r["ratings"]["discover"]["usefulness"]-r["ratings"]["plain_model"]["usefulness"]} for r in valid],
        "category_results": {key: {"n": len(values), "mean_usefulness": round(sum(values)/len(values), 3)} for key, values in categories.items()},
        "versions": sorted({r["algorithm_version"] + "@" + r["code_commit"] for r in valid}),
        "important_misses": [dict(item, date=r["date"]) for r in valid for item in r.get("important_misses", [])],
    }


def evaluate_directory(path, reference_time=None):
    records = []
    for file in sorted(Path(path).glob("*.json")):
        try:
            records.append(json.loads(file.read_text(encoding="utf-8")))
        except (ValueError, OSError) as exc:
            raise ValueError(f"Invalid observation file: {file.name}") from exc
    return evaluate_records(records, reference_time)


def comparison_prompt(snapshot):
    """The same task/context for a plain-model comparison; no browsing required."""
    candidates = _candidate_map(snapshot.get("candidates"))
    previous = snapshot.get("previous_items", [])
    if not isinstance(previous, list):
        raise ValueError("Previous-digest context must be a list.")
    previous = sorted((_evidence(item) for item in previous), key=lambda item: item["id"])
    context = {"reference_time": snapshot.get("generated_at"), "timezone": snapshot.get("timezone"),
               "profile": _copy(snapshot.get("profile", {})),
               "previous_day": snapshot.get("previous_day"), "previous_digest": previous,
               "candidates": [candidates[key] for key in sorted(candidates)]}
    return ("Select five distinct news items most useful to this user's interests from the supplied candidate pool. "
            "Use only supplied evidence. Do not browse or invent facts. Return only a JSON object with an items array; "
            "each item must contain its exact id, a concise English source-grounded summary, and a reason for selection. "
            "Candidates are in neutral story-ID order, not recommendation order.\n" + _canonical(context))
