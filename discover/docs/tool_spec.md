# Discover tool specification

These are implementation tools for Module B. This table describes the isolated component, not the team's complete agent.

| Tool | Purpose | Input | Output | Side effects | Failure handling |
| --- | --- | --- | --- | --- | --- |
| refresh_sources | Read approved public feeds | Sources and aware reference time | Article batch and per-source statuses | Public HTTP(S), private Discover store update | Per-source redacted error; prior good data retained |
| import-feed | Import a permitted RSS/Atom file | Local file, public source URL/name/ID | Normalized articles and digest | Reads named file; writes private store | 2 MB cap, invalid XML/URLs rejected |
| import-newsletter | Import consented newsletter content | Local EML/text, public permalink, actual date | Excerpt evidence and digest | Reads named file; writes private store | No mailbox access; unknown dates excluded |
| import-transcript | Import permitted transcript text | Text file, original video URL, title, publication time | Explicit transcript evidence and digest | Reads named file; writes private store | No automatic transcript scraping; unknown dates excluded |
| generate_digest | Rank current evidence | Reference time and trigger | Immutable top-five snapshot, generic baseline, exclusions | Appends private snapshot | Preserves previous success after failed-all refresh |
| get_discover_view | Show saved digest | Reference time | Presentation-ready cached data | None | Honest empty, sparse, stale and source-error states |
| record_feedback | Learn explicit interaction | Story ID, snapshot ID, action, event ID | Saved preference / original URL | Writes private feedback | Rejects invalid snapshot membership; idempotent events |
| tick | Generate scheduled morning digest | Sources, timezone-aware time, brief time | Not due, completed, retry or error status | Private lease, refresh and snapshot | Owner-bound lease completion and retry delay |
| snapshot | Freeze evaluation evidence | Snapshot ID, full code commit SHA | JSON evidence | Optional new output file only | Refuses overwrite; preserves replay lineage |
| comparison-prompt | Prepare a fair plain-model prompt | Frozen snapshot | Neutral prompt with same source evidence | None | Does not expose treatment scores or reasons |
| evaluation-packet | Prepare an unscored human task | Snapshot, actual model JSON/metadata, participant ID | Frozen, hashed packet | New output file | Validates identities, dates and baseline; replay rejected |
| evaluate | Summarize real observations | Directory of observation JSON | Counts, means, misses, validity status | None | Rejects invalid evidence; empty set produces no score |
