"""Isolated, deterministic Discover state and ranking; never reads team credentials.

Snapshots are append-only evidence. Reads never initialise a database. Singapore
alone has an explicit fixed UTC+08 fallback for Windows without IANA tzdata.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sqlite3
import uuid
from dataclasses import asdict
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .contracts import ALGORITHM_VERSION, DEFAULT_INTERESTS, Article, RefreshBatch, SourceStatus


UTC = dt.timezone.utc
MAX_AGE_DAYS = 14
RETRY_MINUTES = 5
SCHEMA = """
CREATE TABLE IF NOT EXISTS articles(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots(
 id TEXT PRIMARY KEY, day TEXT NOT NULL, generated_at TEXT NOT NULL,
 payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feedback(
 story_id TEXT PRIMARY KEY, choice TEXT, opened INTEGER NOT NULL DEFAULT 0,
 article TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feedback_events(
 event_id TEXT PRIMARY KEY, story_id TEXT NOT NULL, snapshot_id TEXT NOT NULL,
 action TEXT NOT NULL, created_at TEXT NOT NULL, previous_choice TEXT,
 undone INTEGER NOT NULL DEFAULT 0, result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scheduled_runs(
 day TEXT PRIMARY KEY, status TEXT NOT NULL, attempted_at TEXT NOT NULL,
 snapshot_id TEXT, message TEXT NOT NULL DEFAULT '', run_token TEXT);
"""


def resolve_timezone(name):
    """Resolve a configured zone, with an explicit Singapore-only fixed offset."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
        if name == "Asia/Singapore":
            return dt.timezone(dt.timedelta(hours=8), "Asia/Singapore fixed UTC+08:00")
        raise ValueError(
            f"Timezone {name!r} is unavailable. Install IANA tzdata in the approved "
            "environment or select an available timezone; no UTC fallback was applied."
        ) from exc


def _aware(value):
    if not isinstance(value, dt.datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("The reference time must be a timezone-aware datetime.")
    return value


def _stamp(value):
    return _aware(value).astimezone(UTC).isoformat()


def _parse(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def _json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _safe_url(value):
    """Do not persist or expose credentials accidentally embedded in source URLs."""
    try:
        from .ingestion import canonical_url
        return canonical_url(value)
    except (ValueError, TypeError):
        return ""


def _message(value):
    value = re.sub(r"https?://\S+", "[source URL omitted]", str(value))
    value = re.sub(r"sk-[A-Za-z0-9_-]+", "[credential omitted]", value)
    return re.sub(r"[\x00-\x1f\x7f]", " ", value)[:240]


def _tokens(text):
    return {word[:-1] if len(word) > 3 and word.endswith("s") else word
            for word in re.findall(r"[a-z0-9]+", text.lower())}


class DiscoverService:
    """Manage only ``data_dir/discover.sqlite3`` with injected clocks and fetching."""

    def __init__(self, data_dir, timezone="Asia/Singapore", interests=DEFAULT_INTERESTS):
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / "discover.sqlite3"
        self.timezone = timezone
        self.zone = resolve_timezone(timezone)
        self.interests = tuple(dict.fromkeys(str(item).strip() for item in interests if str(item).strip()))

    def _read(self):
        if not self.path.is_file():
            return None
        con = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        return con

    def _write(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=5)
        con.row_factory = sqlite3.Row
        con.executescript(SCHEMA)
        con.execute("BEGIN IMMEDIATE")
        if "run_token" not in {row[1] for row in con.execute("PRAGMA table_info(scheduled_runs)")}:
            con.execute("ALTER TABLE scheduled_runs ADD COLUMN run_token TEXT")
        con.commit()
        return con

    def _day(self, as_of):
        return _aware(as_of).astimezone(self.zone).date().isoformat()

    @staticmethod
    def _meta(con, key, default=None):
        row = con.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    @staticmethod
    def _set_meta(con, key, value):
        con.execute("INSERT OR REPLACE INTO metadata VALUES (?,?)", (key, _json(value)))

    @staticmethod
    def _owns_lease(con, lease):
        if lease is None:
            return True
        row = con.execute("SELECT status,run_token FROM scheduled_runs WHERE day=?", (lease[0],)).fetchone()
        return bool(row and row["status"] == "running" and row["run_token"] == lease[1])

    @staticmethod
    def _latest(con, as_of=None):
        if as_of is None:
            row = con.execute("SELECT payload FROM snapshots ORDER BY generated_at DESC, rowid DESC LIMIT 1").fetchone()
        else:
            row = con.execute("SELECT payload FROM snapshots WHERE generated_at<=? ORDER BY generated_at DESC, rowid DESC LIMIT 1", (_stamp(as_of),)).fetchone()
        return json.loads(row[0]) if row else None

    def get_snapshot(self, snapshot_id=None):
        """Return full immutable evidence without creating or modifying any file."""
        con = self._read()
        if con is None:
            return None
        try:
            if snapshot_id is None:
                return self._latest(con)
            row = con.execute("SELECT payload FROM snapshots WHERE id=?", (snapshot_id,)).fetchone()
            return json.loads(row[0]) if row else None
        finally:
            con.close()

    def get_article(self, story_id):
        con = self._read()
        if con is None:
            return None
        try:
            row = con.execute("SELECT payload FROM articles WHERE id=?", (story_id,)).fetchone()
            return json.loads(row[0]) if row else None
        finally:
            con.close()

    def refresh_sources(self, sources, as_of, fetcher=None, replay=False, _lease=None):
        """Fetch and ingest only. The caller explicitly requests digest generation."""
        _aware(as_of)
        from .ingestion import fetch_sources
        sources = list(sources)
        if not sources:
            return {"status": "empty", "successful_sources": 0, "failed_sources": 0,
                    "articles_received": 0, "message": "No Discover sources are configured."}
        return self.ingest(fetch_sources(sources, as_of, fetcher=fetcher), as_of, replay=replay, _lease=_lease)

    def ingest(self, batch, as_of, replay=False, _lease=None):
        _aware(as_of)
        if not isinstance(batch, RefreshBatch):
            raise TypeError("Expected a RefreshBatch.")
        articles = list(batch.articles)
        statuses = list(batch.statuses)
        if not statuses and articles:
            grouped = {}
            for article in articles:
                grouped.setdefault(article.source_id, []).append(article)
            statuses = [SourceStatus(key, rows[0].source_name, rows[0].source_url,
                                     "ok", _stamp(as_of), len(rows), "Imported local source evidence.")
                        for key, rows in sorted(grouped.items())]
        if not statuses:
            return {"status": "empty", "successful_sources": 0, "failed_sources": 0,
                    "articles_received": 0, "message": "No source results were supplied."}
        successful = sum(status.status in ("ok", "empty", "success") for status in statuses)
        con = self._write()
        try:
            with con:
                con.execute("BEGIN IMMEDIATE")
                if not self._owns_lease(con, _lease):
                    return {"status": "superseded", "successful_sources": 0, "failed_sources": 0,
                            "articles_received": 0, "message": "A newer scheduled run owns this refresh."}
                if replay:
                    self._set_meta(con, "replay_seen", True)
                for status in statuses:
                    previous = con.execute("SELECT payload FROM sources WHERE id=?", (status.source_id,)).fetchone()
                    old = json.loads(previous[0]) if previous else {}
                    payload = asdict(status)
                    payload["url"] = _safe_url(status.url)
                    payload["message"] = _message(status.message)
                    payload["checked_at"] = _stamp(as_of)
                    payload["last_success_at"] = (_stamp(as_of) if status.status in ("ok", "empty", "success") else old.get("last_success_at"))
                    con.execute("INSERT OR REPLACE INTO sources VALUES (?,?)", (status.source_id, _json(payload)))
                for article in articles:
                    if not isinstance(article, Article):
                        raise TypeError("Batch articles must use the Article contract.")
                    payload = article.to_dict()
                    if not _safe_url(payload["url"]) or not _safe_url(payload["source_url"]):
                        raise ValueError("Article and source URLs must be HTTP(S) URLs without credentials.")
                    if not article.id or not article.title:
                        raise ValueError("Articles require a stable ID and a title.")
                    if article.evidence_kind in ("video_metadata", "feed_excerpt"):
                        stored_row = con.execute("SELECT payload FROM articles WHERE id=?", (article.id,)).fetchone()
                        stored = json.loads(stored_row[0]) if stored_row else None
                        if (stored and stored.get("evidence_kind") in ("user_provided_transcript", "user_provided_newsletter")
                                and _safe_url(stored.get("url")) == _safe_url(payload["url"])):
                            # A feed preview cannot replace explicitly imported
                            # source text or renew its original evidence dates.
                            # Source health above still records this refresh.
                            continue
                    con.execute("INSERT OR REPLACE INTO articles VALUES (?,?)", (article.id, _json(payload)))
                self._set_meta(con, "last_refresh", {"at": _stamp(as_of), "all_failed": successful == 0,
                               "successful_sources": successful, "failed_sources": len(statuses) - successful})
        finally:
            con.close()
        return {"status": "error" if not successful else "partial" if successful < len(statuses) else "ok",
                "successful_sources": successful, "failed_sources": len(statuses) - successful,
                "articles_received": len(articles),
                "message": "All sources failed; the last successful digest is retained." if not successful else "Source evidence saved. Generate a digest to review it."}

    def _topics(self, article):
        words = _tokens(article.get("title", "") + " " + article.get("excerpt", ""))
        return [interest for interest in self.interests if _tokens(interest) <= words]

    def _profile(self, con):
        source_weights, topic_weights, state = {}, {}, {}
        for row in con.execute("SELECT * FROM feedback ORDER BY story_id"):
            item = dict(row)
            article = json.loads(item.pop("article"))
            state[item["story_id"]] = item
            weight = 2.0 if item["choice"] == "useful" else -2.0 if item["choice"] == "skip" else 0.5 if item["opened"] else 0.0
            source_id = article["source_id"]
            source_weights[source_id] = source_weights.get(source_id, 0.0) + weight
            for topic in self._topics(article):
                topic_weights[topic] = topic_weights.get(topic, 0.0) + weight
        source_weights = {key: max(-4.0, min(4.0, value)) for key, value in source_weights.items()}
        topic_weights = {key: max(-3.0, min(3.0, value)) for key, value in topic_weights.items()}
        profile = {"interests": list(self.interests), "source_weights": source_weights,
                   "topic_weights": topic_weights, "feedback": state}
        return profile, hashlib.sha256(_json(profile).encode()).hexdigest()

    def _ranking_fields(self, article, profile, as_of):
        topics = self._topics(article)
        age_days = max(0.0, (as_of - _parse(article["published_at"])).total_seconds() / 86400)
        affinity = profile["source_weights"].get(article["source_id"], 0.0)
        affinity += sum(profile["topic_weights"].get(topic, 0.0) for topic in topics)
        affinity = max(-8.0, min(8.0, affinity))
        reason = f"Published {age_days * 24:.1f} hours ago"
        if topics:
            reason += "; matches " + ", ".join(topics)
        if affinity:
            reason += f"; local reading preference {affinity:+.1f}"
        return {"topics": topics,
                "score": round(30.0 - age_days * 2.0 + min(9.0, len(topics) * 3.0) + affinity, 6),
                "reason": reason + ".",
                "feedback": profile["feedback"].get(article["id"], {}).get("choice")}

    def _restore_cached_story(self, con, article, as_of):
        """Append a saved-reading revision within the feedback transaction.

        This is an explicit Undo selection, not a newly fetched daily digest.
        Keeping retained=True prevents it from becoming prospective evaluation
        evidence. Frozen article evidence and the original content day survive.
        """
        current = self._latest(con, as_of)
        if current is None or any(item["id"] == article["id"] for item in current["items"]):
            return None
        candidates, excluded = {}, list(current["excluded_candidates"])
        for frozen in current["candidates"]:
            published, fetched = _parse(frozen.get("published_at")), _parse(frozen.get("fetched_at"))
            reason = ("missing_invalid_or_future_fetch_time" if fetched is None or fetched > as_of else
                      "missing_or_invalid_publication_time" if published is None else
                      "future_publication_time" if published > as_of else
                      "older_than_14_days" if (as_of - published).total_seconds() > MAX_AGE_DAYS * 86400 else None)
            if reason:
                excluded.append({**frozen, "exclusion_reason": reason})
            else:
                candidates[frozen["id"]] = dict(frozen)
        # Undo changes a preference; it cannot make an excluded, expired or
        # unknown story eligible or borrow unranked evidence from another pool.
        if article["id"] not in candidates:
            return None
        profile, profile_version = self._profile(con)
        ranked = []
        for item in candidates.values():
            item.update(self._ranking_fields(item, profile, as_of))
            ranked.append(item)
        ranked.sort(key=lambda item: (-item["score"], -_parse(item["published_at"]).timestamp(), item["id"]))
        restored = next(item for item in ranked if item["id"] == article["id"])
        if restored["feedback"] == "skip":
            return None
        # Undo must restore the requested story even if other preferences have
        # changed since it was skipped. Explain that explicit selection.
        restored["selection_reason"] = "undo_restore"
        restored["reason"] += " Restored from saved reading by Undo."
        items = [item for item in ranked if item["feedback"] != "skip"][:5]
        if all(item["id"] != article["id"] for item in items):
            items = items[:4] + [restored]
        refresh = self._meta(con, "last_refresh", {})
        stale = bool(refresh.get("all_failed")) or current["day"] != self._day(as_of)
        counts = {}
        for item in excluded:
            counts[item["exclusion_reason"]] = counts.get(item["exclusion_reason"], 0) + 1
        message = "Story restored from saved reading. No sources were fetched; this is a cached revision."
        if refresh.get("all_failed"):
            message += " The last source refresh failed."
        if current["day"] != self._day(as_of):
            message += " Source evidence remains cached from " + current["day"] + "."
        revision = {**current, "snapshot_id": uuid.uuid4().hex, "generated_at": _stamp(as_of),
                    "status": "stale" if stale else "ready", "trigger": "undo",
                    "retained": True, "cached_revision": True,
                    "parent_snapshot_id": current["snapshot_id"], "restored_story_id": article["id"],
                    "profile": profile, "profile_version": profile_version,
                    "items": items, "candidates": ranked, "candidate_count": len(ranked),
                    "excluded_candidates": excluded, "excluded_count": len(excluded), "exclusion_counts": counts,
                    "generic_items": sorted(ranked, key=lambda item: (-_parse(item["published_at"]).timestamp(), item["id"]))[:5],
                    "sources": [json.loads(row[0]) for row in con.execute("SELECT payload FROM sources ORDER BY id")],
                    "message": message}
        con.execute("INSERT INTO snapshots VALUES (?,?,?,?)", (revision["snapshot_id"], revision["day"], revision["generated_at"], _json(revision)))
        return revision["snapshot_id"]

    def generate_digest(self, as_of, trigger="manual", replay=False, _lease=None):
        _aware(as_of)
        if trigger not in ("manual", "scheduled", "evaluation", "import"):
            raise ValueError("Unknown digest trigger.")
        from .ingestion import deduplicate, linked_eff_release_ids
        con = self._write()
        try:
            con.execute("BEGIN IMMEDIATE")
            if not self._owns_lease(con, _lease):
                con.rollback()
                return {"status": "superseded", "snapshot_id": None, "items": [],
                        "message": "A newer scheduled run owns digest generation."}
            refresh = self._meta(con, "last_refresh", {})
            if refresh.get("all_failed"):
                previous = self._latest(con, as_of)
                con.rollback()
                if previous:
                    return {**previous, "status": "stale", "retained": True}
                return {"status": "error", "snapshot_id": None, "items": [], "candidates": [],
                        "generic_items": [], "message": "No successful digest is available; all sources failed."}
            stored = [Article(**json.loads(row[0])) for row in con.execute("SELECT payload FROM articles ORDER BY id")]
            eligible, excluded = [], []
            for article in stored:
                item = article.to_dict()
                published = _parse(article.published_at)
                fetched = _parse(article.fetched_at)
                reason = None
                if fetched is None or fetched > as_of:
                    reason = "missing_invalid_or_future_fetch_time"
                elif published is None:
                    reason = "missing_or_invalid_publication_time"
                elif published > as_of:
                    reason = "future_publication_time"
                elif (as_of - published).total_seconds() > MAX_AGE_DAYS * 86400:
                    reason = "older_than_14_days"
                if reason:
                    excluded.append({**item, "exclusion_reason": reason})
                else:
                    eligible.append(article)
            unique = deduplicate(eligible)
            selected_ids = {article.id for article in unique}
            # Use the same pre-ranking candidate pool for Discover and both baselines.
            linked_duplicates = linked_eff_release_ids(unique)
            for article in eligible:
                if article.id not in selected_ids:
                    excluded.append({**article.to_dict(), "exclusion_reason": "conservative_duplicate"})
                elif article.id in linked_duplicates:
                    excluded.append({**article.to_dict(), "exclusion_reason": "linked_publisher_report"})
            unique = [article for article in unique if article.id not in linked_duplicates]
            profile, profile_version = self._profile(con)
            day = self._day(as_of)
            previous = None
            previous_rows = con.execute("SELECT payload FROM snapshots WHERE day<? AND generated_at<=? ORDER BY day DESC, generated_at DESC, rowid DESC", (day, _stamp(as_of)))
            for previous_row in previous_rows:
                candidate = json.loads(previous_row[0])
                # Saved-reading revisions keep their original content day.
                # They are not a daily digest, even when Undo happens later.
                if not candidate.get("cached_revision") and not candidate.get("retained"):
                    previous = candidate
                    break
            replay = bool(replay or self._meta(con, "replay_seen", False) or (previous and previous.get("replay")))
            if replay:
                self._set_meta(con, "replay_seen", True)
            previous_by_id = {item["id"]: item for item in previous["items"]} if previous else {}
            candidates = []
            for article in unique:
                item = article.to_dict()
                old = previous_by_id.get(article.id)
                change = ("first_run" if previous is None else "new" if old is None else
                          "updated" if old["content_hash"] != article.content_hash else "unchanged")
                summary = re.sub(r"\s+", " ", article.excerpt).strip()
                if len(summary) > 280:
                    summary = summary[:277].rstrip() + "..."
                item.update(summary=summary or "No source excerpt was provided.", change=change,
                            **self._ranking_fields(item, profile, as_of))
                candidates.append(item)
            candidates.sort(key=lambda item: (-item["score"], -_parse(item["published_at"]).timestamp(), item["id"]))
            items = [item for item in candidates if item["feedback"] != "skip"][:5]
            generic = sorted(candidates, key=lambda item: (-_parse(item["published_at"]).timestamp(), item["id"]))[:5]
            previous_day = previous["day"] if previous else None
            yesterday = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
            comparison = ("First digest; no previous comparison is available." if not previous else
                          "Changes since yesterday's digest." if previous_day == yesterday else
                          f"Changes since the previous available digest on {previous_day}.")
            exclusion_counts = {}
            for item in excluded:
                key = item["exclusion_reason"]
                exclusion_counts[key] = exclusion_counts.get(key, 0) + 1
            message = "Fewer than five eligible stories are available." if len(items) < 5 else "Today's five stories are ready."
            if excluded:
                message += f" {len(excluded)} candidate(s) were excluded; inspect the recorded exclusion reasons."
            snapshot = {"status": "ready", "snapshot_id": uuid.uuid4().hex, "day": day,
                        "timezone": self.timezone, "generated_at": _stamp(as_of), "trigger": trigger,
                        "algorithm_version": ALGORITHM_VERSION, "profile_version": profile_version,
                        "replay": replay,
                        "profile": profile, "items": items, "candidates": candidates,
                        "excluded_candidates": excluded, "generic_items": generic,
                        "excluded_count": len(excluded), "exclusion_counts": exclusion_counts,
                        "candidate_count": len(candidates),
                        "previous_day": previous_day, "comparison_label": comparison,
                        "previous_items": previous["items"] if previous else [],
                        "comparison_kind": "first_run" if not previous else "yesterday" if previous_day == yesterday else "previous_available",
                        "sources": [json.loads(row[0]) for row in con.execute("SELECT payload FROM sources ORDER BY id")],
                        "message": message}
            con.execute("INSERT INTO snapshots VALUES (?,?,?,?)", (snapshot["snapshot_id"], day, snapshot["generated_at"], _json(snapshot)))
            con.commit()
            return snapshot
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def get_discover_view(self, as_of):
        day = self._day(as_of)
        empty = {"status": "empty", "day": day, "snapshot_id": None, "generated_at": None,
                 "previous_day": None, "items": [], "sources": [], "undo_story_id": None,
                 "message": "Refresh Discover sources to create your first digest.",
                 "comparison_label": "First digest; no previous comparison is available."}
        con = self._read()
        if con is None:
            return empty
        try:
            sources = [json.loads(row[0]) for row in con.execute("SELECT payload FROM sources ORDER BY id")]
            snapshot = self._latest(con, as_of)
            refresh = self._meta(con, "last_refresh", {})
            if snapshot is None:
                return {**empty, "sources": sources, "status": "error" if refresh.get("all_failed") else "empty",
                        "message": "All sources failed. Retry refresh; no successful digest is cached." if refresh.get("all_failed") else empty["message"]}
            state = {row["story_id"]: dict(row) for row in con.execute("SELECT story_id,choice,opened,updated_at FROM feedback")}
            items = []
            for item in snapshot["items"]:
                choice = state.get(item["id"], {}).get("choice")
                if choice != "skip":
                    items.append({**item, "feedback": choice})
            skips = [item for item in state.values() if item["choice"] == "skip"]
            skips.sort(key=lambda item: (item["updated_at"], item["story_id"]), reverse=True)
            stale = bool(refresh.get("all_failed")) or snapshot["day"] != day
            comparison_label = snapshot["comparison_label"]
            for item in items:
                item["reason"] = f"At digest generation on {snapshot['generated_at']}: {item['reason']}"
            if stale:
                comparison_label = (f"Cached digest from {snapshot['day']}; compared with the digest from {snapshot['previous_day']}."
                                    if snapshot.get("previous_day") else
                                    f"Cached digest from {snapshot['day']}; no previous comparison is available.")
            message = ("Source refresh failed; showing the last successful digest." if refresh.get("all_failed") else
                       "Showing a cached digest from " + snapshot["day"] + ". Refresh to update it." if snapshot["day"] != day else
                       "Some stories are hidden by your feedback. Undo a skip or generate a new digest." if len(items) < len(snapshot["items"]) else snapshot["message"])
            return {**snapshot, "status": "stale" if stale else "ready", "snapshot_day": snapshot["day"],
                    "day": day, "items": items, "sources": sources, "message": message,
                    "comparison_label": comparison_label,
                    "undo_story_id": skips[0]["story_id"] if skips else None}
        finally:
            con.close()

    def record_feedback(self, story_id, action, snapshot_id, as_of, event_id=None):
        _aware(as_of)
        if action not in ("open", "useful", "skip", "undo"):
            raise ValueError("Unknown Discover feedback action.")
        event_id = event_id or uuid.uuid4().hex
        if not isinstance(event_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", event_id):
            raise ValueError("Feedback event IDs must contain 1-128 letters, digits, hyphens or underscores.")
        con = self._write()
        try:
            con.execute("BEGIN IMMEDIATE")
            existing = con.execute("SELECT * FROM feedback_events WHERE event_id=?", (event_id,)).fetchone()
            if existing:
                if (existing["story_id"], existing["snapshot_id"], existing["action"]) != (story_id, snapshot_id, action):
                    raise ValueError("This event ID was already used for a different action.")
                con.rollback()
                return {**json.loads(existing["result"]), "idempotent": True}
            row = con.execute("SELECT payload FROM snapshots WHERE id=?", (snapshot_id,)).fetchone()
            if not row:
                raise ValueError("The referenced Discover snapshot does not exist.")
            snapshot = json.loads(row[0])
            if _parse(snapshot["generated_at"]) > as_of:
                raise ValueError("Feedback cannot precede the referenced snapshot.")
            article = next((item for item in snapshot["items"] if item["id"] == story_id), None)
            if article is None and action == "undo":
                past = con.execute("SELECT article FROM feedback WHERE story_id=? AND choice='skip'", (story_id,)).fetchone()
                article = json.loads(past[0]) if past else None
            if article is None:
                raise ValueError("This story does not belong to the referenced digest.")
            url = _safe_url(article["url"])
            if not url:
                raise ValueError("This story does not have a safe HTTP(S) destination.")
            old = con.execute("SELECT * FROM feedback WHERE story_id=?", (story_id,)).fetchone()
            choice, opened = (old["choice"], old["opened"]) if old else (None, 0)
            previous_choice = choice
            if action == "open":
                opened = 1
            elif action in ("useful", "skip"):
                choice = action
            else:
                previous = con.execute("SELECT event_id,previous_choice FROM feedback_events WHERE story_id=? AND action IN ('useful','skip') AND undone=0 ORDER BY rowid DESC LIMIT 1", (story_id,)).fetchone()
                if previous:
                    choice = previous["previous_choice"]
                    con.execute("UPDATE feedback_events SET undone=1 WHERE event_id=?", (previous["event_id"],))
            con.execute("INSERT OR REPLACE INTO feedback VALUES (?,?,?,?,?)", (story_id, choice, opened, _json(article), _stamp(as_of)))
            unchanged_rating = action in ("useful", "skip") and choice == previous_choice
            result = {"status": "ok", "story_id": story_id, "snapshot_id": snapshot_id,
                      "event_id": event_id, "action": action, "feedback": choice, "opened": bool(opened),
                      "idempotent": False, "message": "Reading feedback saved locally."}
            if action == "undo" and previous_choice == "skip" and choice != "skip":
                restored_snapshot_id = self._restore_cached_story(con, article, as_of)
                if restored_snapshot_id:
                    result.update(restored_snapshot_id=restored_snapshot_id,
                                  message="Story restored from saved reading without fetching sources.")
            if action == "open":
                result["url"] = url
            con.execute("INSERT INTO feedback_events VALUES (?,?,?,?,?,?,?,?)", (event_id, story_id, snapshot_id, action, _stamp(as_of), previous_choice, int(unchanged_rating), _json(result)))
            con.commit()
            return result
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def tick(self, sources, as_of, brief_time="07:30", fetcher=None, replay=False):
        local = _aware(as_of).astimezone(self.zone)
        if not isinstance(brief_time, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", brief_time):
            raise ValueError("The daily brief time must be HH:MM in the configured timezone.")
        if local.strftime("%H:%M") < brief_time:
            return {"status": "not_due", "day": local.date().isoformat()}
        day = local.date().isoformat()
        run_token = uuid.uuid4().hex
        con = self._write()
        try:
            con.execute("BEGIN IMMEDIATE")
            previous = con.execute("SELECT * FROM scheduled_runs WHERE day=?", (day,)).fetchone()
            if previous and previous["status"] == "complete":
                con.rollback()
                return {"status": "already_completed", "day": day, "snapshot_id": previous["snapshot_id"]}
            if previous and as_of < _parse(previous["attempted_at"]) + dt.timedelta(minutes=RETRY_MINUTES):
                con.rollback()
                return {"status": "in_progress" if previous["status"] == "running" else "retry_wait", "day": day}
            con.execute("INSERT OR REPLACE INTO scheduled_runs(day,status,attempted_at,snapshot_id,message,run_token) VALUES (?,?,?,NULL,'',?)", (day, "running", _stamp(as_of), run_token))
            con.commit()
        finally:
            con.close()
        snapshot_id, successful, message = None, False, ""
        try:
            refresh = self.refresh_sources(sources, as_of, fetcher, replay=replay, _lease=(day, run_token))
            if refresh["successful_sources"]:
                snapshot = self.generate_digest(as_of, trigger="scheduled", replay=replay, _lease=(day, run_token))
                snapshot_id = snapshot.get("snapshot_id")
                successful = bool(snapshot_id) and not snapshot.get("retained")
            if not successful:
                message = "Scheduled refresh did not succeed; retry is available after five minutes."
        except Exception:
            message = "Scheduled Discover generation failed; cached evidence is preserved. Retry after five minutes."
        con = self._write()
        try:
            with con:
                updated = con.execute("UPDATE scheduled_runs SET status=?,snapshot_id=?,message=? WHERE day=? AND run_token=? AND status='running'", ("complete" if successful else "failed", snapshot_id, message, day, run_token))
                if updated.rowcount != 1:
                    winner = con.execute("SELECT snapshot_id FROM scheduled_runs WHERE day=?", (day,)).fetchone()
                    return {"status": "superseded", "day": day,
                            "snapshot_id": winner["snapshot_id"] if winner else None,
                            "message": "A newer scheduled run owns completion; its results were preserved."}
        finally:
            con.close()
        return {"status": "generated" if successful else "failed", "day": day,
                "snapshot_id": snapshot_id, "message": message}

    def legacy_news(self, as_of):
        """Adapt cached Discover items without touching the shared application DB."""
        view = self.get_discover_view(as_of)
        return [{**item, "source": item["source_name"], "published": item["published_at"],
                 "new_since_yesterday": view.get("status") == "ready" and view.get("snapshot_day") == view["day"]
                 and view.get("comparison_kind") == "yesterday" and item["change"] in ("new", "updated")}
                for item in view["items"]]
