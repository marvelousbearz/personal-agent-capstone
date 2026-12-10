# Discover

The [publisher and mobile validation](docs/publisher_quality_validation.md) covers the EFF duplicate fix, NASA APOD excerpts and the offline form at 320 and 390 CSS pixels.

Latest follow-up: [224-test regression, EFF/NASA live check, real-clock execution and offline evaluation form](docs/remaining_work_validation.md). This includes current source decisions, observed quality failures and remaining human/team tasks; earlier validation files retain their original release evidence.

For the leader's development review, start with the [English materials index](docs/submission_materials.md): code walkthrough, individually analyzed development failures, contribution statement with Codex disclosure, and a demo runbook. The PowerPoint, slide authoring source, presentation script and presentation-only reviews are delivered separately from this development PR. These materials retain the distinction between engineering checks and the pending actual participant evaluation. The [historical independent materials review](https://github.com/marvelousbearz/personal-agent-capstone/blob/d54d26d7fbb2befef27d50a22a4609c1a2552b49/discover/docs/reviews/materials_review.md) is archived outside the current development tree; this immutable link preserves the original documentation review outcome.

Hoon's isolated news and reading digest for the Personal Agent capstone. It normalizes supported public feeds or user-supplied newsletter/transcript files, ranks relevant recent stories, explains selections, and learns from Open, Useful, Skip and Undo. It uses only Python's standard library and makes no paid model calls.

Start the leader review with the [integration validation](docs/integration_validation.md) and [handoff](docs/handoff.md). The [historical pre-PR audit](docs/pre_pr_review.md), [captured-news replay and direct-use results](docs/backtest_validation.md) and [newsletter/transcript results](docs/fresh_input_validation.md) preserve dated evidence. Actual TLDR and NASA inputs appeared in the focused two-item view; mixed-feed ranks are reported honestly. Technical checks are separate from the required real daily participant study.

**Integration boundary:** the user authorized Discover-only integration on `codex/discover-integration`. The team app now contains Discover imports, its page-content branch and early Discover GET/POST dispatch. The shared renderer signature, Overview, brief generation, scheduler and other owners' handlers remain unchanged. [integration.patch](integration.patch) reproduces this already-applied change; do not apply it again. Current test results, independent-review disposition and merge conditions belong to [integration validation](docs/integration_validation.md). This branch is not evidence that main has been merged or the complete capstone accepted.

Historical December 9 direct-use validation: [captured-news replay results](docs/backtest_validation.md) record 87 passing replay assertions, 175 passing regression tests, and actual browser feedback/refresh/Open checks at that release. The later standalone pre-PR suite recorded 177 tests. These counts do not describe a new integration run. The five controlled dates preserve one real captured corpus; they are not five days of human evaluation. Use the [English checklist](docs/five_day_evaluation_checklist.md) and [blank record](docs/five_day_evaluation_record.md) for genuine future participant observations.

## Start

From the repository root, with the team's existing Python 3.12 environment:

```text
uv run python personal_agent.py serve
```

Open http://127.0.0.1:8765/discover for Discover inside the team app. Use the existing approved team demo environment. Its normal startup still calls the team's key loader; that unchanged host behavior is separate from Discover, which makes no paid requests. The shared page shell also reads its display-name configuration. Discover does not connect itself to the host morning brief or scheduler.

For the independent component preview instead:

```text
uv run python -m discover view
uv run python -m discover serve
```

Open http://127.0.0.1:8766/discover for that preview. With no saved digest the first page is intentionally empty. **Refresh sources** explicitly downloads the configured feeds, using `discover/sources.example.json` when no profile or explicit source list is supplied. GET requests only display cached data. External feeds may be unavailable; the page reports source health and retains the last successful digest.

No API key is required. Do not add credentials to source URLs or files. The current default/example and live-check sources are official EFF Updates and NASA RSS. New BBC/Guardian collection is paused pending applicable permission checks; their earlier technical results remain historical. Feed bylines are preserved, and EFF/NASA source credits and usage links are displayed. Read the [source-access decision](docs/source_access_decision.md), including third-party exceptions and the unresolved course scope. `sources.optional.json` contains a YouTube metadata example, not full captions. `sources.retired.json` is a negative Reddit diagnostic, not a working feed. Approved Reddit access remains an external prerequisite.

The course uses uv. This implementation was verified using an existing bundled Python 3.12 runtime without installing packages or running uv sync. Follow the local security audit before introducing new external software.

## Commands

```text
uv run python -m discover refresh
uv run python -m discover generate
uv run python -m discover daily --time 07:30
uv run python -m discover import-feed path/to/feed.xml --url https://example.org/feed --name "Example News" --source-id example
uv run python -m discover import-newsletter path/to/consented-newsletter.eml --url https://example.org/newsletter/issue --name "Newsletter" --source-id newsletter
uv run python -m discover import-transcript path/to/transcript.txt --url https://www.youtube.com/watch?v=VIDEO_ID --name "Video transcript" --source-id video --title "Original video title" --published-at 2026-12-09T00:00:00+00:00
```

These URLs and paths are placeholders, not verified data. A newsletter uses its actual Date header, with optional `--published-at` as fallback. Transcripts accept English plain text or WebVTT. Use a verified publication timestamp when available; missing timestamps stay unknown and cannot qualify for the current digest. YouTube feeds contain **video metadata**, not transcripts; permitted transcript material must be supplied separately.

`daily` must remain running. It checks once every 30 seconds, generates at most one scheduled success per local date, and retries failed attempts after five minutes. It does not install a background service or an operating-system scheduled task. The integrated Discover tab, independent preview and daily process may share the same data directory. The team's existing scheduler does not start this process or generate Discover digests.

Global options go before the command: `--data-dir path`, `--timezone Asia/Singapore`, `--as-of aware-ISO-time`. Use a separate data directory for fixtures or replay. Replayed evidence stays marked and cannot become prospective evaluation data. The Singapore timezone has an explicit UTC+08 fallback; other unavailable timezones fail with an error.

Set interests with one comma-separated argument, for example `python -m discover --interests "AI,technology,research" serve`. Explicit options apply to that process only. Use the profile below to keep integrated and independent processes consistent. Undo after a refresh appends a cached restoration revision without fetching sources or altering the earlier rated snapshot.

## Discover profile

Copy [profile.example.json](profile.example.json) to `data/discover-profile.json` and edit the local copy. For a separate CLI data directory, place the file beside that directory's `discover.sqlite3`. The ignored profile is local configuration, not a settings page or a team configuration-schema change. The example selects practical AI/digital tools, science/space, and privacy/security through the five keywords below; the no-profile fallback interests remain unchanged. Existing private profiles and explicit `--sources` arguments override the new feed examples, so inspect them before collection. Do not overwrite an existing profile without preserving its settings.

```json
{
  "version": 1,
  "timezone": "Asia/Singapore",
  "interests": ["AI", "science", "space", "privacy", "security"],
  "sources": [
    {"id": "eff-updates", "name": "Electronic Frontier Foundation", "url": "https://www.eff.org/rss/updates.xml", "kind": "feed"},
    {"id": "nasa-news", "name": "NASA", "url": "https://www.nasa.gov/news-release/feed/", "kind": "feed"}
  ]
}
```

All four top-level fields are required. Version is integer `1`; interests contain one to twelve nonempty strings of at most 100 characters each. Sources contain at most twelve unique IDs, names and public credential-free HTTP(S) URLs; supported refresh kinds are `feed`, `rss`, `atom`, `reddit` and `youtube`. An empty list is permitted for import-only use. Declaring a kind does not establish source availability or permission.

Existing explicit CLI `--timezone`, `--interests` and applicable `--sources` options override the validated profile, then bundled defaults apply when no profile exists. Keep the Discover timezone consistent with the intended team demo timezone. A present invalid profile fails without silently fetching defaults: the integrated tab returns 503 with a configuration explanation and no action forms; the CLI exits nonzero before creating storage or fetching. Fix it and restart.

Settings are loaded once per running process. **Restart both the team app and any Discover preview/daily process after edits**; there is no hot reload. Previously saved snapshots and feedback remain unchanged. Removing a source stops future fetching but does not purge its stored eligible articles from ranking. Changing settings does not rerun an already completed scheduled date; use an explicit Refresh to generate with the new settings.

Cached revisions are never selected as the previous ordinary daily digest. A stale view names the saved dates explicitly, and its host adapter does not claim fresh changes since yesterday. "New to this digest" compares the selected top five with the previous selected top five; it does not mean first published today.

Explicitly imported newsletter/transcript text survives a later feed preview of the same URL. Feed health still updates; reimport permitted text explicitly when its body changes. A fresh import is eligible only with a verified current publication time, and eligibility does not guarantee a top-five rank.

## Workflows

1. **Read:** visit Discover -> read the saved top five, source timestamps, selection reasons and change labels -> Open the original.
2. **Personalize:** mark Useful or Skip -> immediately hide skipped stories -> Undo if needed -> generate the next digest to observe ranking changes.
3. **Acquire:** Refresh approved RSS/Atom feeds, or import a permitted file -> validate and deduplicate -> retain source provenance -> build an immutable digest.
4. **Evaluate:** save a real digest and code commit -> create a neutral plain-model prompt -> obtain an actual model response -> prepare a packet -> a consenting person rates all three outputs -> aggregate only validated observations.
5. **Review integration:** inspect the minimal applied host diff and current validation -> reproduce on the demonstration machine -> coordinate any eventual merge. Overview and the shared morning brief keep their original news behavior.

See [evaluation protocol](docs/evaluation_protocol.md), [architecture](docs/architecture.md), [tool specification](docs/tool_spec.md), [requirements coverage](docs/requirements.md), and [leader handoff](docs/handoff.md).

The [archived work plan](https://github.com/marvelousbearz/personal-agent-capstone/blob/d54d26d7fbb2befef27d50a22a4609c1a2552b49/discover/docs/work_plan.md) preserves the 20-task development history and AI-use disclosure draft. Both this plan and the historical materials review are preserved separately and excluded from the current branch files and PR diff; earlier Git history remains accessible through the immutable links. For current responsibilities, use [integration validation](docs/integration_validation.md) and the [leader handoff](docs/handoff.md).

## Verify

```text
uv run python -I -B discover/tools/run_checks.py --report data/discover-checks/final_tests.json
uv run python -I -B discover/tools/run_checks.py --suite baseline --report data/discover-checks/baseline_tests.json
uv run python -I -B discover/tools/run_checks.py --suite integrated --report data/discover-checks/integrated_baseline_tests.json
uv run python -I -B discover/tools/integration_http_check.py --report data/discover-checks/integration-http.json
git apply --reverse --check discover/integration.patch
```

The integrated suite tests the actual on-disk host; baseline mode reconstructs and verifies the pinned original host. The separate HTTP check exercises the actual team's request handler on an isolated loopback server. The constrained harness uses synthetic host paths and state, blocks credentials/external networking/subprocesses, and restricts filesystem and SQLite access. HTTP mode allows only its designated local server. These are Python audit guards, not an OS sandbox. Reverse-check verifies that the documented patch is already present without changing a file. See [integration validation](docs/integration_validation.md) for run-specific results; the [earlier review report](docs/review_report.md) remains historical evidence.

For an offline synthetic preview, run `python -I discover/tools/preview_fixture.py`. It starts only a loopback fixture server, blocks external networking in the Python process, and labels the data as replay evidence. Do not follow the placeholder external story links. Use `--state empty`, `--state sparse`, `--state errors` or `--state stale` for other states; `--http-only` stops after local smoke checks. This preview never supplies real study data.

## Data and limitations

Private state lives in `data/discover.sqlite3`, separate from the team's database. Public excerpt content and personal feedback are stored locally; imported newsletters may be private. Keep raw evidence and participant identifiers under ignored `data/`, obtain consent, and redact before sharing. Do not commit the database or actual observation files.

Ranking is deterministic and explainable, not a trained semantic recommender. Summaries are cleaned source excerpts, not invented AI summaries. Non-Latin text is screened, but this is not a complete English-language classifier. Unknown dates, future-dated items and items older than 14 days are excluded with counts. Sparse sources produce fewer than five stories honestly. No browser scraping, mailbox access, calendar writes, automatic full transcript retrieval, or paid API integration is added.
