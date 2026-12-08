# Discover

For the leader's development review, start with the [English materials index](docs/submission_materials.md): code walkthrough, individually analyzed development failures, contribution statement with Codex disclosure, and a demo runbook. The PowerPoint, slide authoring source, presentation script and presentation-only reviews are delivered separately from this development PR. These materials retain the distinction between engineering checks and the pending actual participant evaluation. The [historical independent materials review](https://github.com/marvelousbearz/personal-agent-capstone/blob/d54d26d7fbb2befef27d50a22a4609c1a2552b49/discover/docs/reviews/materials_review.md) is archived outside the current development tree; this immutable link preserves the original documentation review outcome.

Hoon's isolated news and reading digest for the Personal Agent capstone. It normalizes supported public feeds or user-supplied newsletter/transcript files, ranks relevant recent stories, explains selections, and learns from Open, Useful, Skip and Undo. It uses only Python's standard library and makes no paid model calls.

Start the leader review with the [pre-PR responsibility audit](docs/pre_pr_review.md) and [handoff](docs/handoff.md). The [captured-news replay and direct-use results](docs/backtest_validation.md) and [current newsletter/transcript results](docs/fresh_input_validation.md) preserve dated evidence. Actual TLDR and NASA inputs appear in the focused two-item view; mixed-feed ranks are reported honestly. Technical checks are separate from the required real daily participant study.

**Release boundary:** this directory is new. The existing team application has not been edited. The leader must review and apply [integration.patch](integration.patch) to connect the team application. Until then, use the separate Discover preview.

December 9 direct-use validation: [captured-news replay results](docs/backtest_validation.md) record 87 passing replay assertions, 175 passing regression tests, and actual browser feedback/refresh/Open checks. The five controlled dates preserve one real captured corpus; they are not five days of human evaluation. Use the [English checklist](docs/five_day_evaluation_checklist.md) and [blank record](docs/five_day_evaluation_record.md) for genuine future participant observations.

## Start

From the repository root, with the team's existing Python 3.12 environment:

```text
uv run python -m discover view
uv run python -m discover serve
```

Open http://127.0.0.1:8766/discover. The first page is intentionally empty. **Refresh sources** explicitly downloads the feeds in `discover/sources.example.json`. GET requests only display cached data. External feeds may be unavailable; the page reports source health and retains the last successful digest.

No API key is required. Do not add credentials to source URLs or files. The default sources are BBC Technology and The Guardian Technology, verified in the December 9 live run. `sources.optional.json` contains the YouTube metadata example. Reddit ended RSS support on November 13, 2026; `sources.retired.json` is a negative diagnostic example, not a working feed. Approved Reddit access remains an external prerequisite. Recheck active providers on the demonstration machine.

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

`daily` must remain running. It checks once every 30 seconds, generates at most one scheduled success per local date, and retries failed attempts after five minutes. It does not install a background service or an operating-system scheduled task. The preview and daily process may share the same data directory.

Global options go before the command: `--data-dir path`, `--timezone Asia/Singapore`, `--as-of aware-ISO-time`. Use a separate data directory for fixtures or replay. Replayed evidence stays marked and cannot become prospective evaluation data. The Singapore timezone has an explicit UTC+08 fallback; other unavailable timezones fail with an error.

Set interests with one comma-separated argument, for example `python -m discover --interests "AI,technology,research" serve`. Use the same option for refresh/daily/serve processes. Interests are configuration, not persisted GUI settings; the integrated host currently uses its default interests. Undo after a refresh appends a cached restoration revision without fetching sources or altering the earlier rated snapshot.

Cached revisions are never selected as the previous ordinary daily digest. A stale view names the saved dates explicitly, and its host adapter does not claim fresh changes since yesterday. "New to this digest" compares the selected top five with the previous selected top five; it does not mean first published today.

Explicitly imported newsletter/transcript text survives a later feed preview of the same URL. Feed health still updates; reimport permitted text explicitly when its body changes. A fresh import is eligible only with a verified current publication time, and eligibility does not guarantee a top-five rank.

## Workflows

1. **Read:** visit Discover -> read the saved top five, source timestamps, selection reasons and change labels -> Open the original.
2. **Personalize:** mark Useful or Skip -> immediately hide skipped stories -> Undo if needed -> generate the next digest to observe ranking changes.
3. **Acquire:** Refresh approved RSS/Atom feeds, or import a permitted file -> validate and deduplicate -> retain source provenance -> build an immutable digest.
4. **Evaluate:** save a real digest and code commit -> create a neutral plain-model prompt -> obtain an actual model response -> prepare a packet -> a consenting person rates all three outputs -> aggregate only validated observations.
5. **Integrate:** leader reviews the narrow patch and ownership report -> checks it against the current team revision -> applies and tests on the demonstration machine.

See [evaluation protocol](docs/evaluation_protocol.md), [architecture](docs/architecture.md), [tool specification](docs/tool_spec.md), [requirements coverage](docs/requirements.md), and [leader handoff](docs/handoff.md).

The [archived work plan](https://github.com/marvelousbearz/personal-agent-capstone/blob/d54d26d7fbb2befef27d50a22a4609c1a2552b49/discover/docs/work_plan.md) preserves the 20-task development history and AI-use disclosure draft. Both this plan and the historical materials review are preserved separately and excluded from the current branch files and PR diff; earlier Git history remains accessible through the immutable links. For current responsibilities, use the [pre-PR review](docs/pre_pr_review.md) and [leader handoff](docs/handoff.md).

## Verify

```text
uv run python -I discover/tools/run_checks.py --report data/discover-checks/final_tests.json
uv run python -I discover/tools/run_checks.py --suite baseline --report data/discover-checks/baseline_tests.json
uv run python -I discover/tools/run_checks.py --suite integrated --report data/discover-checks/integrated_baseline_tests.json
git apply --check discover/integration.patch
```

The integrated suite evaluates a proposed patch in memory, without applying it. The constrained harness denies external network access, credential files, subprocesses and writes outside its disposable data directory. It is a Python audit guard, not an OS sandbox. See [review report](docs/review_report.md) for actual outcomes and limitations.

For an offline synthetic preview, run `python -I discover/tools/preview_fixture.py`. It starts only a loopback fixture server, blocks external networking in the Python process, and labels the data as replay evidence. Do not follow the placeholder external story links. Use `--state empty`, `--state sparse`, `--state errors` or `--state stale` for other states; `--http-only` stops after local smoke checks. This preview never supplies real study data.

## Data and limitations

Private state lives in `data/discover.sqlite3`, separate from the team's database. Public excerpt content and personal feedback are stored locally; imported newsletters may be private. Keep raw evidence and participant identifiers under ignored `data/`, obtain consent, and redact before sharing. Do not commit the database or actual observation files.

Ranking is deterministic and explainable, not a trained semantic recommender. Summaries are cleaned source excerpts, not invented AI summaries. Non-Latin text is screened, but this is not a complete English-language classifier. Unknown dates, future-dated items and items older than 14 days are excluded with counts. Sparse sources produce fewer than five stories honestly. No browser scraping, mailbox access, calendar writes, automatic full transcript retrieval, or paid API integration is added.
