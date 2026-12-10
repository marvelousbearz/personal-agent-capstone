# Discover code walkthrough

Prepared for Hoon's component explanation on December 9, 2026. The ranking/state explanation builds on standalone source `a712489df142e59c703c9b936946cd1fcdc31e38`; configuration and host-connection sections describe the current integration branch. This guide separates inspected implementation from dated verification. Consult [integration validation](integration_validation.md) for current candidate results and independent review. A completed participant study or target-machine team demonstration is not inferred.

## The explanation to give first

Discover turns permitted source evidence into a short reading list. It records where an item came from, excludes evidence with unsuitable dates, removes conservative duplicates, ranks up to five items using recency and local preferences, and explains each selection. Open, Useful, Skip and Undo change local reading state. Saved digest revisions preserve the evidence used at generation time.

The current recommender is deterministic Python. It does not call an LLM, use embeddings, infer semantic topics, or train a statistical model. The optional plain ChatGPT/Claude comparison belongs to the evaluation workflow. Those actual model outputs and real participant ratings are still missing.

## 1. Follow a refresh through the modules

```mermaid
flowchart LR
    A[Explicit Refresh or daily tick] --> B[ingestion.py: fetch and parse]
    B --> C[Article and SourceStatus]
    C --> D[service.py: ingest into Discover SQLite]
    D --> E[Eligibility and conservative deduplication]
    E --> F[Deterministic ranking and append-only snapshot]
    F --> G[ui.py: cached reading view]
    G --> H[Explicit feedback POST]
    H --> D
    F --> I[evaluation.py: frozen comparison evidence]
```

| Module | Functions or classes to explain | Responsibility |
| --- | --- | --- |
| [contracts.py](../contracts.py) | `Source`, `Article`, `SourceStatus`, `RefreshBatch` | Shared data shapes. `Article` keeps publication and retrieval times, source URLs, evidence kind and provenance separately. |
| [config.py](../config.py) | `DiscoverSettings`, `resolve_settings`, `read_sources` | Validated read-only Discover profile and immutable process settings shared by CLI and integration. |
| [ingestion.py](../ingestion.py) | `canonical_url`, `fetch_sources`, `parse_feed`, `import_newsletter`, `import_transcript`, `deduplicate` | Bounded feed fetching, source normalization, local imports and conservative duplicate handling. |
| [service.py](../service.py) | `DiscoverService` | Owns `discover.sqlite3`: ingest, eligibility, ranking, immutable snapshots, feedback and daily execution state. |
| [web.py](../web.py) | `DiscoverWeb`, `handler_for`, `make_server` | Loopback HTTP adapter. GET reads; validated POST performs refresh or feedback. |
| [ui.py](../ui.py) | `standalone_document` and its rendering helpers | English HTML, source details, explanations, feedback forms and visible failure/cached-state messages. |
| [evaluation.py](../evaluation.py) | `comparison_prompt`, `make_packet`, `validate_observation`, `evaluate_records` | Freezes comparison context, validates actual observations and reports results with denominators. |
| [__main__.py](../__main__.py) | `main` | Standalone CLI. Global options precede the subcommand. |
| [integration.py](../integration.py) | `get_bridge`, `host_discover_page`, `handle_host_get`, `handle_host_post` | Applied Discover-only bridge. It renders cached state inside the existing shell and separates Discover actions from legacy host handlers. |

The [integration patch](../integration.patch) reproduces the connection already applied on `codex/discover-integration`. It changes only host imports, the existing Discover content branch and early Discover GET/POST dispatch. `render()` keeps its original signature: the adapter supplies `_discover_view` inside a synthetic brief with empty legacy news. GET bypasses `build_brief`; Discover actions do not call legacy `/feedback` or rebuild shared briefs. Overview, the shared scheduler and other owners' handlers retain their existing behavior. The patch is not an instruction to apply it again or merge main.

## 2. Understand what the input actually contains

`fetch_sources` processes configured sources independently and returns article evidence plus per-source status. A failed source does not discard healthy results from other sources. It accepts at most 12 sources per refresh; the shared profile/CLI source parser now enforces the same limit. Feed parsing examines at most 200 entries per feed. Feed bytes are limited to 2,000,000, local newsletter/transcript input to 200,000 bytes.

The public transport has a 12-second overall deadline per source and at most four redirects. It validates resolved addresses, rejects any prohibited address in a DNS result, connects to a checked numerical address, validates HTTPS against the original hostname, rejects HTTPS-to-HTTP downgrade and rejects compressed responses. HTTP remains accepted as an input scheme; HTTPS sources should be preferred. These checks reduce exposure; they are not a claim of a complete OS sandbox.

RSS/RDF/Atom parsing handles source XML as data. Active HTML is stripped from source text, entity-defining XML is rejected, and individual malformed items are skipped. Publication dates without a usable timezone remain unknown. The latest `_published` fix catches UTC overflow near calendar-year boundaries, preserving healthy sibling entries. Explicit invalid import dates produce an error instead of guessing a date.

An article ID is `discover-` plus SHA-256 of its canonical URL. The content hash is SHA-256 of normalized title, a newline and normalized excerpt. Titles are bounded to 300 characters and excerpts to 2,400. Consequently, content changes outside the retained excerpt are not detected. The English filter checks Latin-script letters; it is not a reliable language-identification model.

Newsletter imports accept supplied UTF-8 text or readable EML bodies, ignore attachments and never access a mailbox. A valid EML Date takes precedence over an explicit fallback date. Transcript imports accept supplied text or WebVTT speech, removing caption control structures. A YouTube feed item is video metadata, not a transcript. Neither import interface downloads speech or proves permission to reuse it. Approved Reddit access and the course treatment of manually prepared newsletter/transcript input remain open gates; see [the responsibility review](pre_pr_review.md).

`ingest` protects explicitly imported newsletter/transcript evidence from later same-URL feed or video previews. A later explicit import may update that text. Source-health timestamps still update even when a preview is prevented from replacing imported evidence.

## 3. Explain eligibility and deduplication precisely

`generate_digest` reads the stored pool and records an exclusion reason for each item with an invalid/future retrieval time, missing/invalid publication time, future publication time, or age greater than 14 days. Exactly 14 days is still eligible. Retrieval time is never substituted for publication time. Older stored rows are not deleted merely because they become ineligible.

`deduplicate` applies two stages:

1. For one canonical URL, choose the maximum `(fetched_at, published_at-or-empty, content_hash)` tuple and merge provenance. The ingestion path supplies normalized timestamp strings. The URL-based article ID remains stable.
2. Across remaining URLs, collapse identical normalized title **and** excerpt pairs. Normalization uses Unicode NFKC, case folding and whitespace collapse. Empty excerpts do not justify cross-URL merging. The lexicographically smaller URL wins an exact-copy tie and provenance is merged.

Different stories with similar headlines remain separate. The service records exact copies as `conservative_duplicate` exclusions. It also retains the original EFF report when a recent EFF press release explicitly identifies that same eligible report in the feed. Both recommendations and baselines use the resulting candidate pool. The press release remains in stored evidence under `linked_publisher_report`. See the [publisher regression tests](../tests/test_publisher_quality.py) and [captured-feed validation](publisher_quality_validation.md).

## 4. Work through the ranking formula

`_tokens` lowercases ASCII alphanumeric tokens and removes a trailing `s` from tokens longer than three characters. `_topics` matches an interest only when every token in that interest appears somewhere in the title plus excerpt. It does not require phrase order or semantic similarity.

For an eligible item, `_ranking_fields` computes:

```text
score = round(30 - 2 * age_in_days
              + min(9, 3 * matched_interest_count)
              + affinity, 6)
affinity = clamp(source_weight + sum(matched_topic_weights), -8, 8)
```

Each story contributes one effective feedback weight: Useful = +2; Skip = -2; otherwise an opened story = +0.5; otherwise zero. These alternatives do not stack. `_profile` sums weights by source and matching interest, caps each source at [-4, 4] and each topic at [-3, 3], then the ranking formula caps combined affinity at [-8, 8]. Repeated opens do not accumulate extra weight.

Illustrative arithmetic only: a two-day-old story matching one interest, with source weight +2 and topic weight +2, scores `30 - 4 + 3 + 4 = 33`. This is a formula example, not an observed participant result.

Candidates sort by score descending, publication time descending, then story ID ascending. Discover selects the first five whose current choice is not Skip. Fewer than five is reported honestly. The frozen generic baseline uses the five newest eligible candidates, tied by ID; it does not use personalization or exclude skipped items. Explain that baseline distinction when interpreting comparisons.

The displayed summary collapses whitespace from the retained source excerpt and truncates it to 280 characters. The explanation states age at generation, matched interests and any local preference contribution. Neither is an LLM-written abstract. Relevant [service tests](../tests/test_service.py) include `test_rank_and_baseline_are_deterministic_under_reordered_input`, `test_full_pool_beyond_one_hundred_is_ranked` and `test_feedback_changes_future_source_and_topic_ranking_with_caps`.

## 5. Distinguish stored evidence from the live view

SQLite tables separate `articles`, `sources`, `metadata`, `snapshots`, `feedback`, `feedback_events` and `scheduled_runs`. Opening a service object or reading a first-use page does not create the database. Mutating operations use their own Discover database and transactional writes; they do not update the team's database.

Each generated snapshot appends a new revision containing selected items, eligible and excluded candidates, the generic baseline, profile/hash, algorithm version, source status and comparison context. Feedback does not rewrite this frozen payload. `get_discover_view` overlays current choices and cached-state labels onto the latest applicable snapshot.

Change labels compare each candidate with **selected items in the previous ordinary digest on an earlier local date**. A missing earlier selection means `new`; a changed retained content hash means `updated`; otherwise it is `unchanged`. No prior digest means `first_run`. A prior date gap names the actual date. Thus `new` means new to the selected digest, not necessarily newly published or globally novel.

After a date change or total source failure, the view labels cached evidence as stale. It anchors age explanations to snapshot generation time. The retained `legacy_news()` compatibility helper sets `new_since_yesterday` only for a ready current-day view, an actual yesterday comparison and a new/updated item; the applied tab-only integration does not wire that helper into Overview or the shared brief. See `test_singapore_midnight_dates_cached_comparison_without_rewriting_evidence` and `test_failed_same_day_refresh_cannot_claim_new_since_yesterday` in [test_service.py](../tests/test_service.py).

## 6. Explain feedback and the special Undo revision

Feedback requires a valid action, event ID, saved snapshot and corresponding selected story. Duplicate delivery of the same event returns its saved result without counting again; reusing its ID for a different action is rejected. Open sets an opened flag and redirects to the stored snapshot URL. Useful does not imply that the article was opened. Skip hides the story immediately; a later generation can fill the gap with another eligible story.

Undo reverses the last not-yet-undone Useful/Skip choice for that story. It does not undo the opened flag. Repeating an unchanged rating does not add another effective rating to reverse. After regeneration has displaced a skipped story, `_restore_cached_story` may append an explicit saved-reading revision to restore it. It can force that eligible restored story into the five displayed positions, and marks the selection `undo_restore`.

That cached Undo revision is marked `retained=True` and `cached_revision=True`, preserves the original content day, fetches no sources, and is excluded from prospective study packets and subsequent ordinary-day comparisons. Undo cannot restore an expired or missing candidate from outside the frozen eligible pool. See `test_cached_undo_explains_restoration_below_new_top_five` and `test_undo_does_not_restore_expired_or_absent_frozen_candidates` in [test_service.py](../tests/test_service.py).

## 7. Explain scheduling and HTTP boundaries

`resolve_settings` reads `<data-dir>/discover-profile.json` without creating a directory, database or network request. Version `1`, timezone, interests and sources are required; invalid shapes, duplicate fields/source IDs, unsupported versions and unsafe URLs fail with sanitized errors. The returned dataclass and its source tuple are immutable. Existing explicit CLI options override a fully validated profile, then absent-profile defaults apply. The host bridge caches its first result per project root. Restart the host and any Discover preview/daily process after changes; there is no hot reload or settings endpoint. A broken profile produces a Discover-only 503 page without forms instead of falling back to fetching defaults.

Removing a configured source prevents future collection but does not delete its previously stored eligible articles. Existing snapshots and feedback remain unchanged. Configuration changes do not reopen a completed scheduled date. Use an explicit manual Refresh when a new digest is wanted after restarting with updated settings.

`tick` checks a configured local `HH:MM` time, then claims a per-date `scheduled_runs` row with a unique run token. Completion is separate from manual generation or page reads. A failed or unfinished attempt can be retried after five minutes. Ingest, generation and completion check ownership, so an expired worker cannot replace the newer worker's result. A completed date stays completed across process restart. This is a running-process scheduler, not an installed Windows task or a guarantee that a sleeping laptop executes on time. The CLI daily loop checks every 30 seconds.

`make_server` binds to `127.0.0.1`. GET renders cached results. POST validates Host, an Origin when supplied, CSRF token, bounded form data and one value per field. The action adapter accepts only Refresh, feedback and Open paths. Refresh has a nonblocking lock, and error responses avoid reflecting arbitrary source exceptions. Source strings are escaped by the UI. Loopback and CSRF protection are not multi-user authentication; this component is designed for local single-user use.

The integrated host calls the same Discover-specific parsing/response helpers before its original POST parser, only for the Discover namespace. Other routes retain the old parser and action logic. The normal host CLI still loads its key and the shared shell reads its display-name configuration; Discover does not initiate an additional team-config read or a paid model call. The shared morning scheduler remains unchanged and does not launch Discover's independent daily process.

Scheduler race checks are in [test_independent_review.py](../tests/test_independent_review.py), including both `test_expired_failed_scheduler_worker_cannot_overwrite_winner` and `test_expired_successful_scheduler_worker_cannot_duplicate_winner`. Native form Origin handling is covered by [test_web.py](../tests/test_web.py), `test_response_preserves_native_post_origin_without_cross_site_referrers`.

## 8. Reproduce and explain the evidence

Run commands from the repository root using an existing reviewed Python environment. These instructions do not install dependencies. The checks write their report into ignored local data; use a fresh report filename when preserving a prior run.

```text
python -I -B discover/tools/run_checks.py --report data/discover-checks/walkthrough-tests.json
python -I -B discover/tools/run_checks.py --suite integrated --report data/discover-checks/walkthrough-host.json
python -I -B discover/tools/integration_http_check.py --report data/discover-checks/walkthrough-http.json
git apply --reverse --check discover/integration.patch
python -m discover --data-dir data/discover-walkthrough --timezone Asia/Singapore --interests "AI,technology,science" view
```

`view` is read-only and should report an empty state for a genuinely new directory. Reverse-check verifies that the documented patch is already present without applying or removing it. Integrated checks load the actual on-disk host; baseline mode separately reconstructs the pinned original. The HTTP check exercises the real nested team handler using isolated synthetic host paths and a designated loopback port. Current outcomes belong to [integration validation](integration_validation.md). The following optional command starts a separate local UI, and its Refresh action explicitly reads the configured public feeds:

```text
python -m discover --data-dir data/discover-walkthrough --timezone Asia/Singapore --interests "AI,technology,science" serve --sources discover/sources.live-check.json
```

Open `http://127.0.0.1:8766/discover`. Check sources, refresh, inspect dates and reasons, then exercise Useful, Skip and Undo. Stop the server with Ctrl+C. The configured YouTube source provides metadata, not caption text. Keep test profiles separate from prospective participant state.

`--as-of` marks supported replay generation/import paths as replay evidence; that provenance survives later normal generation and export. It cannot create a legitimate past human observation. Real-study instructions are in [evaluation_protocol.md](evaluation_protocol.md). `comparison_prompt` supplies neutral-ID-ordered evidence and shared context; it excludes Discover candidate ranking fields. `make_packet` requires the actual model response and leaves all ratings blank. Validation checks hashes, source identity, chronological dates, real-response consistency and unique participant/date observations. Category outputs include denominators. Hash consistency does not authenticate a participant or prevent a wholly fabricated packet with recomputed hashes.

Historical [pre-PR verification](pre_pr_verification.json) records 177/177 Discover tests and 87/87 replay checks with 54 original captured articles. The earlier proposed integration passed 18/21 in memory with the exact three original Windows failures. Browser evidence at release `f53f52d` and the later standalone publication-time fix belong to those dated milestones. They are not new runs for the applied integration. Human observations remain zero, and recommendation usefulness superiority has not been measured.

## Questions to be ready to answer

| Question | Accurate answer |
| --- | --- |
| Where is the personalization? | Explainable recency, exact interest-token matching and capped local feedback weights. No LLM or learned statistical model is required for this path. |
| Why can I trust the summary? | It is a bounded source excerpt with provenance and a link. It can omit context, so the source must still be inspected. |
| Why did a current input not appear in the top five? | Eligibility is necessary but not sufficient: every eligible story competes under the same score. There is no source quota forcing imported items into the list. |
| Does five-date backtesting satisfy five days of user evaluation? | No. It replays one fixed corpus with controlled time and automated actions. The participant comparison remains uncompleted. |
| Is the baseline a completed ChatGPT comparison? | No. The newest-five baseline is implemented; actual same-context ChatGPT/Claude outputs and human ratings are still needed. |
| What happens if sources fail? | Partial failure preserves healthy arrivals; total failure retains the last good snapshot and shows its stale status. It does not invent fresh news. |
| Is it already part of the team app? | The Discover tab is connected on the integration branch. Consult current validation for tested behavior and merge conditions. Main merge, the actual demo machine and the complete team journey are separate gates; the shared scheduler is intentionally unchanged. |
| What is the biggest remaining limitation? | Source-policy/access decisions, genuine prospective usefulness evidence and target-machine verification. Passing unit tests does not settle these questions. |

