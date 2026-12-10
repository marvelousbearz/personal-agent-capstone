# Independent review of captured-corpus replay

Reviewed December 9, 2026, Asia/Singapore. The accepted scope is offline forward replay and its isolated browser-preview mechanism. Human evaluation and browser operation are separate evidence streams.

## Result

The reviewer independently ran the frozen backtest helper with the existing reviewed runtime. **87/87 assertions passed** in `data/discover-backtests/replay-bf8n47b6/backtest_report.json`. The subsequent guarded Discover suite passed **175/175 tests**, with zero errors, failures or skips, recorded in `data/discover-checks/backtest_final_tests.json`.

No unresolved P0, P1 or P2 finding remains within this reviewed technical scope. This cycle changed test helpers and documentation, not production ranking or teammate functionality. The earlier integration baseline remains separate; it was not rerun or relabelled as fully passing here.

## Corpus, clocks and findings

The replay imports 54 actual Articles from the previously verified six-resource collection `input-27qyqler`: BBC/Guardian feeds, the TLDR AI issue and NASA transcript, with supporting publication evidence. Original source dates and content remain unchanged. The first clock is the latest original retrieval timestamp, `2026-12-08T18:04:25.774716+00:00`, which is December 9 in Singapore.

The main timeline advances that clock through five local dates using the same corpus. Deliberate Open, Useful, Skip and Undo actions exercise feedback and restart behavior. No articles are newly fetched between these dates; December 10-13 are future controlled dates relative to the review date.

| Controlled Singapore date | Eligible / excluded from 54 | Selected items | Generic-overlap count |
| --- | --- | ---: | ---: |
| December 9 | 43 / 11 | 5 | 4 |
| December 10 | 42 / 12 | 5 | 3 |
| December 11 | 42 / 12 | 5 | 2 |
| December 12 | 42 / 12 | 5 | 3 |
| December 13 | 41 / 13 | 5 | 3 |

Overlap is descriptive set overlap, not accuracy, satisfaction or measured novelty. A story marked new to a selected digest may have been in the captured pool all along; reranking after feedback does not represent a new publisher arrival. The report records zero publisher arrivals and zero publisher updates on all five dates.

The first draft's ranking oracle inspected only candidates returned by production code. This could miss a silently omitted eligible record. That **P2 gap is closed**: the final oracle derives eligibility and exclusion reasons from all 54 immutable originals, verifies complete coverage and unique IDs, and checks expected scripted feedback independently. It proves this fixed corpus has no canonical-URL or exact-text deduplication collisions, then calculates weights, scores and both ranking orders from original evidence. It does not call production ranking/profile methods to construct expected results.

Separate databases test before-capture exclusion, exact 14-day expiry, missing local days, scheduler timing/retry/restart, and explicitly simulated content changes. Failed sources no longer contribute incoming articles to the partial-recovery simulation. Fabricated changed/new records have explicit simulation source, kind, evidence kind and provenance. Their database and report section are separate from the actual-corpus timeline. These corrections avoid treating artificial transport outcomes or fabricated text as publisher observations.

All main-timeline snapshots retain replay lineage, and the prospective-evaluation validator rejects them. No human ratings, plain-model responses or usefulness measurements were created. There were zero new network requests and zero paid calls. The script verified network, subprocess, unrelated-read and input-write denials before loading project code.

## Artifact verification

The reviewer independently verified every recorded code hash and all seven generated database hashes. The original collection hash, preview database hash and captured-batch hash also match. The input corpus SHA-256 is `b692b433747fa1bf9268340c2131e322d6414fd3cfaad5ccccdf08661afd50dd`.

The accepted backtest helper SHA-256 is `0271c540bbf5e744fbcbbfa704e88713c0e65d56e0a7340aedc882f5bbd05451`. The final report binds the other five reviewed module hashes and records unchanged code at completion. Source capture manifest and payload hashes are checked again after replay.

The browser seed is `data/discover-backtests/replay-bf8n47b6/preview`. Its manifest SHA-256 is `3a098c6f313e24f95ea83fa26edf1b98cad02a5cb5098c45afe59d2e204d7061`. Its source database SHA-256 is `187c315e4799f2ed451d1e50cded00a46cc5413c3f95eae9a46e5f2cf24463e2`. The preview is at the original capture clock, independent of future-clock scenarios and their automated feedback.

## Preview mechanism review

The reviewer read `tools/replay_preview.py` without operating its browser. Its initial missing source-database binding was a **P2 issue**, now closed. Before replay it requires the expected raw database hash, copies from a read-only immutable SQLite URI, closes both backup connections, and validates the copied snapshot ID/hash/clock/profile. The seed must contain exactly one snapshot, no feedback/events/scheduled runs, the exact captured Article table, complete frozen candidate/exclusion evidence and the expected source inventory. Wrong snapshot and missing/duplicate corpus probes must fail.

The replay app uses production web actions and rendering with a fixed-clock captured-input refresh adapter. It explicitly labels replay and simulated source-health checks. Writes stay in a new disposable profile. The guard permits only its selected loopback port and denies external DNS/networking and process execution. End checks bind the source database, manifest, captured batch and executed code. HTTP smoke checks inspect Open redirects without following the destination.

This is Python-level containment, not an OS sandbox, and it does not constrain a separately launched browser. The orchestrator's HTTP/browser observations must be recorded separately with their own profile/report paths. Static acceptance of this helper does not itself assert that a browser action or external article navigation occurred.

## Human-study forms

The [five-day checklist](../five_day_evaluation_checklist.md) and [blank daily record](../five_day_evaluation_record.md) were prepared against the actual version-2 protocol and validator. All participant answers, ratings, confirmation fields and completion boxes remain blank. They require a fresh study state, one consenting person across five distinct actual local dates, frozen Discover/generic/plain-model outputs, raw model provenance, written ratings, important-miss assessment and applicable category records.

Original unscored packets and archived revisions stay outside the evaluator's completed-observation directory, preventing duplicate or incomplete files from being counted accidentally. Automated replay evidence cannot be copied into those forms or used to satisfy five days of human observation. Actual source availability over time, subjective usefulness, demonstration-machine operation and leader integration remain outside this technical acceptance.
