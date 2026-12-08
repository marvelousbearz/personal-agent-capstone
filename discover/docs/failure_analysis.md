# Discover failure analysis

Prepared December 9, 2026, Asia/Singapore, against code revision `a712489df142e59c703c9b936946cd1fcdc31e38`. Owner: Hoon, Discover (Track 1 Module B).

This document analyzes **15 distinct closed engineering defects** supported by retained development evidence. Most were reproduced with synthetic adversarial inputs; one was directly observed through Chrome. They are genuine implementation failures found during development, not invented user incidents, participant ratings, or 15 failed real-news recommendations. Related manifestations of one cause are grouped into one case. Source-access failures and verification-helper gaps are listed separately and do not increase that count.

The cases are contribution material for the team's `Evaluation.pdf`. Spec v2 page 5 requires at least ten individually analyzed failures, but this document does not certify that a development-defect ledger alone satisfies the instructor's intended evaluation coverage. The team must select and contextualize cases, disclose development use, and include actual recommendation-quality misses when those are measured. No human study has been completed.

## Evidence and interpretation

- The [initial independent review](reviews/independent_review.md) records IR-01 through IR-12, their reproductions and closure. Its initial run had 98 test methods, 11 failure records and 3 error records; subtests make those counts different from defect counts.
- The [live review](reviews/live_validation_review.md), [date review](reviews/input_date_review.md), [current-input review](reviews/fresh_input_review.md), [backtest review](reviews/backtest_review.md), and [pre-PR review](pre_pr_review.md) preserve later findings.
- The latest retained [verification index](pre_pr_verification.json) binds the code and local result hashes: **177/177 Discover tests**, **87/87 fixed-corpus replay checks**, and **18/21 host integration tests with the exact three original Windows failures**. Older counts below refer to their own milestones.
- Paths beginning `data/` are ignored local audit records available in the owner's checkout; they are not shipped in this public PR. Public report and source-code links remain reviewable without those files. Raw publisher bodies, databases and participant records are not copied here.
- P1 and P2 are local engineering triage labels from the recorded reviews. They are neither professor grades nor claims of an exploited security vulnerability. No P0 was identified in those reviews.
- This writing pass inspected retained reports, failure records and current code/tests. It does not claim a new execution of the historical buggy versions or a new live-source run.

## Case index

| Case | Failure | Discovery context | Priority | State |
| --- | --- | --- | --- | --- |
| F01 | Altered source evidence and baseline order accepted | Synthetic independent evaluation tests | P1 | Closed |
| F02 | Expired scheduler worker overwrote a newer winner | Controlled overlapping workers | P1 | Closed |
| F03 | Ordinary export erased replay provenance | Controlled CLI sequence | P1 | Closed |
| F04 | Plain-model prompt exposed Discover treatment output | Synthetic independent prompt inspection | P2 | Closed |
| F05 | Later caller mutation changed a frozen packet | Synthetic object-mutation test | P2 | Closed |
| F06 | Invalid category type crashed aggregation | Synthetic malformed observation | P2 | Closed |
| F07 | Invalid CLI setup escaped as a traceback | Synthetic invalid timestamp/timezone | P2 | Closed |
| F08 | Non-ASCII request token caused an exception | Synthetic web-action test | P2 | Closed |
| F09 | Native browser feedback was rejected | Direct Chrome interaction | P1 | Closed |
| F10 | Undo after regeneration did not restore visible reading | Live-flow development and synthetic regression | Not assigned in source review | Closed |
| F11 | Cached digest retained a misleading current comparison | Controlled dates and source failure | Not assigned in source review | Closed |
| F12 | Post-midnight Undo became the daily comparison baseline | Controlled-clock regression | Not assigned in source review | Closed |
| F13 | Frozen reasons displayed relative ages as current | Synthetic same-day and stale reads | P2 | Closed |
| F14 | Feed metadata overwrote explicitly imported evidence | Synthetic collision and actual-input preservation check | P1 | Closed |
| F15 | Extreme date offset discarded healthy feed siblings | Synthetic year-boundary regression | P2 | Closed |

## F01 - Altered evidence was accepted for an existing story ID

**Trigger and expected behavior.** Build an evaluation observation, keep a selected ID, but replace its URL; separately reverse the generic newest-five order. A valid record must retain the exact frozen source identity and baseline.

**Observed failure.** Each altered URL still produced one valid observation, and the reversed baseline was accepted. The initial local run contains `AssertionError: 1 != 0` for these tests. This could make an evaluation compare changed evidence or a different baseline under an apparently valid identity.

**Cause and correction.** Membership was checked by ID without complete evidence binding. [evaluation.py](../evaluation.py) now compares the complete Article evidence, validates snapshot/profile mirrors and hashes, recalculates the generic newest-five ID order, and checks preserved model prompt/raw response consistency.

**Verification.** `IndependentAcceptanceTests.test_changed_output_source_identity_is_rejected` and `test_generic_baseline_order_cannot_be_relabelled` in [test_independent_review.py](../tests/test_independent_review.py). Before: `data/discover-checks/independent_review_initial.json`; historical finding: IR-01.

**Residual limit and lesson.** Hashes establish consistency, not human authenticity. Someone could fabricate an entirely consistent record. Preserve actual source/model evidence and contemporaneous human observations as well as structural validation.

## F02 - An expired scheduler worker overwrote the winner

**Trigger and expected behavior.** Start one daily worker; let a second start six minutes later, beyond the five-minute lease; then allow the old worker to fail or succeed. Only the current lease owner may publish or complete the run.

**Observed failure.** The stale failed worker overwrote the newer worker's completed run state; a subsequent `tick` returned `retry_wait` instead of `already_completed`. `retry_wait` is the API response observed by the assertion, not a stored scheduler status. The stale successful worker changed the winning snapshot and created extra output. Both outcomes were reproduced in the initial independent run. These are two manifestations of one lease-ownership defect, counted once.

**Cause and correction.** Completion and generation were insufficiently bound to the winning run. [service.py](../service.py) now checks `(day, run_token)` before ingestion and generation, and completes through an update requiring the same token and `status='running'`. Superseded work preserves the newer result.

**Verification.** `test_expired_failed_scheduler_worker_cannot_overwrite_winner` and `test_expired_successful_scheduler_worker_cannot_duplicate_winner` in [test_independent_review.py](../tests/test_independent_review.py). Both require exactly one snapshot. Before: `data/discover-checks/independent_review_initial.json`; finding: IR-02.

**Residual limit and lesson.** The tests inject overlapping execution; they do not establish unattended multi-day uptime on the demo computer. A timer needs ownership at every state-changing boundary, not just at startup.

## F03 - Ordinary export erased replay provenance

**Trigger and expected behavior.** Generate with a controlled `--as-of` clock, then export the snapshot without `--as-of`. The exported evidence must remain identified as replay.

**Observed failure.** Replay generation did not persist its origin, so an ordinary later export could set `replay=False`. This weakened the separation between automated testing and prospective participant evidence.

**Cause and correction.** Export behavior depended on the current command flags instead of durable lineage. [service.py](../service.py) now stores sticky `replay_seen` metadata and snapshot lineage. [__main__.py](../__main__.py) exports stored replay OR explicit replay, and [evaluation.py](../evaluation.py) rejects replay snapshots at packet creation.

**Verification.** `test_cli_normal_export_cannot_erase_replay_generation` in [test_independent_review.py](../tests/test_independent_review.py); `test_replay_provenance_is_frozen_and_survives_later_normal_generation` in [test_service.py](../tests/test_service.py). Historical reproduction and closure: IR-03 in the [independent review](reviews/independent_review.md).

**Residual limit and lesson.** A fresh real-study profile is still required. Provenance belongs to stored evidence and must survive later commands; it is not a presentation option.

## F04 - The plain-model comparison prompt leaked treatment output

**Trigger and expected behavior.** Export the comparison prompt from a ranked snapshot. The plain model should receive the same legitimate evidence and user context without Discover's scores or recommendations.

**Observed failure.** The prompt exposed ranked candidate order and treatment fields such as score, explanation and feedback. The independent initial test also showed reversed candidate IDs instead of neutral sorted IDs. This was a biased comparison design; no actual model advantage or measured change in quality was observed.

**Cause and correction.** The exporter reused enriched treatment objects. `comparison_prompt` in [evaluation.py](../evaluation.py) now projects original Article fields, sorts by stable ID and includes legitimate profile/previous-digest context without Discover's generated treatment annotations.

**Verification.** `test_plain_prompt_has_neutral_order_and_no_treatment_fields` in [test_independent_review.py](../tests/test_independent_review.py) and `test_prompt_neutral_order_excludes_treatment_fields` in [test_evaluation.py](../tests/test_evaluation.py). Before: `data/discover-checks/independent_review_initial.json`; finding: IR-04.

**Residual limit and lesson.** Actual ChatGPT/Claude output and human comparisons remain pending. Neutral input formatting makes a comparison defensible; it does not itself supply a baseline result.

## F05 - A packet shared mutable evidence with its caller

**Trigger and expected behavior.** Create a packet, then change the caller's original snapshot candidate title. The already-created packet must remain unchanged.

**Observed failure.** The packet title became `Mutated after packet creation`, rather than retaining the original synthetic title. A supposed frozen record could silently change during later application processing.

**Cause and correction.** Nested lists/dictionaries were aliased. `make_packet` in [evaluation.py](../evaluation.py) now takes independent JSON copies of snapshot, candidates, outputs and metadata, with evidence hashes checked during validation.

**Verification.** `test_packet_does_not_share_mutable_snapshot_memory` in [test_independent_review.py](../tests/test_independent_review.py), plus `test_packet_does_not_share_mutable_snapshot_or_metadata` in [test_evaluation.py](../tests/test_evaluation.py). Before: `data/discover-checks/independent_review_initial.json`; finding: IR-05.

**Residual limit and lesson.** An independent copy is not an immutable external archive or a signature. Freeze values at creation and retain the original exported file separately from later observations.

## F06 - A numeric category crashed the evaluation summary

**Trigger and expected behavior.** Supply a category rating with `category=42`. Reject that malformed observation and continue reporting other records.

**Observed failure.** Aggregation attempted `row['category'] + ':' + row['system']` and raised `TypeError`. One malformed record could stop the report rather than appearing in the rejected-record list.

**Cause and correction.** Validation did not enforce the nested category type before aggregation. [evaluation.py](../evaluation.py) now checks category/system structure and rating bounds; invalid records are rejected before aggregation. Duplicate category/system rows also have a separate guard.

**Verification.** `test_category_wrong_type_is_rejected_without_crashing_summary` in [test_independent_review.py](../tests/test_independent_review.py), and `test_invalid_category_type_is_rejected_without_aggregation_crash` in [test_evaluation.py](../tests/test_evaluation.py). Before: `data/discover-checks/independent_review_initial.json`; finding: IR-07.

**Residual limit and lesson.** A well-typed category does not make its rating true. Validate nested inputs before arithmetic, and publish denominators and rejected-record reasons.

## F07 - Invalid CLI setup produced a traceback

**Trigger and expected behavior.** Invoke `view` with `--as-of not-a-timestamp` or an unavailable timezone. Return a short English error and a failure exit code without creating study state.

**Observed failure.** Timestamp parsing and timezone construction raised exceptions outside the command handler, exposing a Python traceback instead of a controlled response. Both cases are retained as error records in the initial run.

**Cause and correction.** Setup ran before the `try` block. [__main__.py](../__main__.py) now constructs interests, service and reference time inside the handled execution boundary. The test expects exit code 1, `Discover command failed`, and no `Traceback`.

**Verification.** `test_invalid_cli_setup_is_a_handled_english_error` in [test_independent_review.py](../tests/test_independent_review.py). Before: `data/discover-checks/independent_review_initial.json`; finding: IR-08.

**Residual limit and lesson.** This does not install missing timezone data or certify a clean `uv` environment. User-input validation must include initialization, not only the requested operation.

## F08 - A non-ASCII request token raised an exception

**Trigger and expected behavior.** Call a web action with a malformed token containing a non-ASCII character. Reject with HTTP-style status 403 and no data writes.

**Observed failure.** Comparing Unicode strings through `hmac.compare_digest` raised `TypeError` before the action error handler. The 128-test recheck retained this exact error after other corrections.

**Cause and correction.** The comparison assumed ASCII string inputs. [web.py](../web.py) now checks types and compares UTF-8 byte sequences; a malformed token returns `Invalid request token` before storage creation.

**Verification.** `test_non_ascii_csrf_is_forbidden_without_creating_storage` in [test_independent_review.py](../tests/test_independent_review.py). Before: `data/discover-checks/independent_review_recheck.json`; finding: IR-09.

**Residual limit and lesson.** No exploited attack or external exposure is claimed. A defensive rejection path must itself tolerate hostile input types and characters.

## F09 - Chrome rejected native feedback submissions

**Trigger and expected behavior.** Click feedback in the actual standalone browser page. A valid local form and token should update state and redirect back.

**Observed failure.** Native form POSTs were rejected with `Origin:null` while programmatic HTTP smoke tests had passed. The root orchestrator observed this in Chrome during the initial synthetic preview; this report attributes that observation rather than claiming a new browser run.

**Cause and correction.** `Referrer-Policy: no-referrer` interacted with the browser's form-origin behavior and the local origin guard. [web.py](../web.py) now returns `Referrer-Policy: same-origin`, preserving local form origins while avoiding cross-site referrers. The guard still rejects hostile explicit origins.

**Verification.** `WebTests.test_response_preserves_native_post_origin_without_cross_site_referrers` in [test_web.py](../tests/test_web.py), IR-12 in the [independent review](reviews/independent_review.md), and the attributed native Skip/Undo observations in [verification.json](verification.json). The later [backtest report](backtest_validation.md) records additional browser steps for its own dated release.

**Residual limit and lesson.** The latest parser-only fix did not rerun those browser steps. An HTTP test client cannot substitute for the browser behavior it omits.

## F10 - Undo did not immediately restore a story after regeneration

**Trigger and expected behavior.** Skip a selected story, regenerate so it leaves the selected list, then Undo. A still-eligible saved story should return on the next view without another refresh.

**Observed failure.** Undo changed the preference but the current snapshot still omitted the story. An early live pilot called generate again after Undo, masking the actual user-flow gap.

**Cause and correction.** Preference state and visible saved selection diverged. `record_feedback` and `_restore_cached_story` in [service.py](../service.py) now append an atomic cached restoration revision from eligible frozen candidates. It preserves original snapshots, caps the list at five, explains explicit restoration and marks the revision `retained=true` and `cached_revision=true`.

**Verification.** `test_undo_after_regeneration_restores_immediate_cached_view_not_study_evidence` in [test_independent_review.py](../tests/test_independent_review.py) and `test_one_click_undo_after_regeneration_restores_saved_story` in [test_web.py](../tests/test_web.py). The [live review](reviews/live_validation_review.md) records the discovery and closure; local final live evidence is `data/discover-live-checks/live-y5drc_8g/live_report.json`.

**Residual limit and lesson.** Expired, excluded or absent candidates cannot be forced back. A cached restoration is not a new daily observation. Assert the visible next step without an extra operation that repairs the state implicitly.

## F11 - Cached comparison text implied current news

**Trigger and expected behavior.** Read yesterday's saved digest after midnight, or retain a same-day digest after all sources fail. The view must identify saved dates and avoid claiming current changes since yesterday.

**Observed failure.** Cached views retained relative comparison language, and the proposed host adapter could mark old items as `new_since_yesterday`. The before-fix run includes failures for midnight, stale first digest and failed same-day refresh.

**Cause and correction.** Presentation reused frozen comparison context as if its reference date were now. `get_discover_view` in [service.py](../service.py) names the saved digest and actual comparison dates when stale; `legacy_news` requires a ready current-day view and the yesterday comparison kind before exposing the novelty flag.

**Verification.** `test_singapore_midnight_dates_cached_comparison_without_rewriting_evidence`, `test_stale_first_digest_has_no_relative_or_invented_comparison`, and `test_failed_same_day_refresh_cannot_claim_new_since_yesterday` in [test_service.py](../tests/test_service.py). Before: `data/discover-checks/date_boundary_before_fix.json`; closure: [date review](reviews/input_date_review.md).

**Residual limit and lesson.** These are controlled-clock checks. New to the selected digest still does not mean newly published or absent from the previous entire pool. Freshness is a view-time claim that must account for failure and time passage.

## F12 - Post-midnight Undo displaced the ordinary daily baseline

**Trigger and expected behavior.** Skip, regenerate, cross midnight, Undo, then generate the next ordinary digest. Compare with the previous ordinary daily selection, not a reading-restoration revision.

**Observed failure.** A cached Undo revision could become the previous-day baseline, changing the meaning of the next change summary. The regression failed before correction.

**Cause and correction.** Prior-snapshot selection did not exclude non-daily saved-reading revisions. `generate_digest` in [service.py](../service.py) now skips both `cached_revision` and `retained` entries when finding the previous available ordinary digest. Missing days name their actual previous date.

**Verification.** `test_post_midnight_undo_is_not_the_previous_daily_digest` and `test_previous_digest_skips_either_revision_flag_and_names_real_gap` in [test_service.py](../tests/test_service.py). Before: `data/discover-checks/date_boundary_before_fix.json`; closure: [date review](reviews/input_date_review.md).

**Residual limit and lesson.** The behavior was simulated with an application clock. A reading-state revision and a daily comparison point need separate semantics even when stored in the same table.

## F13 - Frozen ranking reasons showed misleading relative ages

**Trigger and expected behavior.** Read a snapshot eight hours or two days after generation. A reason saved as `Published 0.0 hours ago` must identify its original reference time.

**Observed failure.** Correcting the comparison heading alone left that reason looking current. The independent date review reproduced both delayed-read cases.

**Cause and correction.** Relative age text was frozen without a visible time anchor. `get_discover_view` in [service.py](../service.py) now prefixes the displayed reason with the original timezone-aware `generated_at`. It copies the item for presentation and leaves stored reason, score, article times and database bytes unchanged.

**Verification.** `test_saved_ranking_reasons_are_time_anchored_without_mutating_evidence` in [test_independent_review.py](../tests/test_independent_review.py). Historical finding: [date review](reviews/input_date_review.md). The intermediate `data/discover-checks/date_reason_after_fix.json` ran 162 tests and retained one unrelated caption-control assertion failure; it was not an all-green run. Final closure is `data/discover-checks/input_date_independent_final.json`: 162/162 passed, with no failures, errors or skips.

**Residual limit and lesson.** An Undo revision intentionally recomputes its own ranking fields at revision time and identifies cached source evidence. Separate recorded calculations from claims about the current world.

## F14 - Metadata refresh erased explicitly imported source text

**Trigger and expected behavior.** Import a newsletter body or transcript, then refresh a feed containing the same canonical URL. Preserve the explicit text and its evidence identity while updating feed health.

**Observed failure.** URL-derived IDs collided as designed, but unconditional replacement changed the stored excerpt, source, kind, hash and retrieval timestamp to the shorter feed/video preview. Both newsletter and transcript subtests failed in the retained before-fix run.

**Cause and correction.** Article updates had no evidence-priority rule. `ingest` in [service.py](../service.py) now retains an existing `user_provided_transcript` or `user_provided_newsletter` wholesale when same-URL `video_metadata` or `feed_excerpt` arrives. Explicit reimports can update text; metadata-first records can be upgraded; ordinary feed updates remain possible.

**Verification.** `test_feed_refresh_cannot_replace_explicit_import_and_still_updates_source_health` in [test_service.py](../tests/test_service.py), and `test_metadata_refresh_cannot_retime_or_downgrade_explicit_speech` in [test_fresh_input_check.py](../tests/test_fresh_input_check.py). Before: `data/discover-checks/import_preservation_before_fix.json`. The [current-input review](reviews/fresh_input_review.md) also verifies the real captured 15-entry YouTube feed leaves the imported NASA transcript unchanged in a separate preservation profile.

**Residual limit and lesson.** This does not imply a publisher license or automatic transcript downloading. Decide update precedence by evidence type before applying a same-ID overwrite.

## F15 - UTC conversion overflow dropped healthy feed entries

**Trigger and expected behavior.** Mix a healthy RSS item with a local date near year 1 or 9999 whose timezone conversion exceeds Python's UTC range: `0001-01-01T00:00:00+14:00` or `9999-12-31T23:59:59-12:00`. Preserve the healthy item; treat the unrepresentable publication date as unknown.

**Observed failure.** The timestamp parsed, but an unguarded `astimezone(UTC)` raised `OverflowError`, causing the source batch to fail. The pre-PR review reproduced this artificial boundary failure; no claim is made that a real publisher supplied such a date.

**Cause and correction.** Parsing errors were handled but normalization errors were not. `_published` in [ingestion.py](../ingestion.py) now catches `ValueError` and `OverflowError` around UTC conversion and returns `None`. Unknown dates remain ineligible. Explicit imports already caught overflow; their error now explains that a representable UTC value is required.

**Verification.** `test_extreme_publication_offsets_do_not_discard_healthy_feed_entries` and `test_explicit_import_dates_reject_utc_rollover_with_actionable_error` in [test_ingestion.py](../tests/test_ingestion.py). The mixed-feed test requires a successful source with both parsed records and the correct healthy date. Closure: [pre-PR review](pre_pr_review.md), `data/discover-checks/prepush-ingestion-boundary-tests.json` and [verification hashes](pre_pr_verification.json).

**Residual limit and lesson.** These two calendar boundaries do not exhaust all malformed feed formats. Normalize within the error boundary, and contain an item-level defect so healthy siblings survive.

## Verification-helper gaps - separate from the 15 component cases

| Gap | What was observed or found | Correction and evidence | Remaining limit |
| --- | --- | --- | --- |
| V01 - Conflicting video identity accepted | A synthetic official-feed-shaped entry had a target video ID but an unrelated Atom ID; the 175-test pre-fix run failed `test_transcript_rejects_conflicting_entry_identity_and_permalink`. | The fixed preparation helper requires consistent unique root/entry/video/channel/author/permalink/publication evidence. See [fresh_input_check.py](../tools/fresh_input_check.py), [test_fresh_input_check.py](../tests/test_fresh_input_check.py), [review](reviews/fresh_input_review.md), and local `data/discover-checks/fresh_independent_before_fix.json`. | Publisher-specific extraction assumptions still need review after layout changes. |
| V02 - Replay oracle trusted production candidate coverage | The first oracle checked only returned candidates, so an omitted eligible original could escape detection. This was a review-detected coverage gap, not an observed production omission. | The oracle derives coverage, eligibility, exclusions, feedback and ranking independently from all 54 immutable originals. See [backtest_check.py](../tools/backtest_check.py) and [review](reviews/backtest_review.md). | The fixed corpus has no deduplication collisions and is not a representative human-quality benchmark. |
| V03 - Preview source database was not bound to the manifest | Review found that accepting the manifest without proving the database contents could preview the wrong state. No actual user-data substitution is claimed. | Require source DB hash, read-only copy, exact snapshot/profile/clock, empty interaction history and exact Article/candidate/source inventory. See `validate_copied_evidence` in [replay_preview.py](../tools/replay_preview.py), [review](reviews/backtest_review.md), and [87-check/preview evidence](backtest_validation.json). | Hashes prove local consistency, not external trust or human authenticity. |

These gaps are useful lessons about test reliability, but are not added to the component-defect total or presented as extra failed recommendations.

## External source failures - unresolved availability is disclosed

| Source event | Actual observation | Response | Acceptance status |
| --- | --- | --- | --- |
| Original Reddit RSS | The first four-source probe returned HTTP 404; the subsequent retained administrator notices documented retirement. | Keep working BBC/Guardian defaults; diagnose the retired Reddit feed before transport and in redirects; retain negative examples in `sources.retired.json`. See [live report](live_validation.md) and subsequent [date review](reviews/input_date_review.md). The historical live report's optional-source placement predates that retirement cleanup. | Approved Reddit access or a course scope decision is still required. Parser support is not working provider access. |
| Initial JPL transcript endpoint | The recorded `input-hzhdnnu2` collection returned HTTP 403. | Respect the denial; use the separately published NASA Science transcript for the successful bounded follow-up. See [current-input review](reviews/fresh_input_review.md). | Technical access to public HTML does not establish permission or course acceptance under the official-API/RSS wording. That decision remains open. |

## Correct rejections and unrelated failures are not extra defect cases

- Historical EFF text was older than 14 days; the MIT video's exact publication time was unknown. Their exclusion was correct, not an ingestion bug or a failed attempt to make old news look current.
- The latest current-input study has two imported stories at mixed-feed ranks 7 and 39. Both were eligible but outside the ordinary top five. Their focused two-input appearance is not evidence of ordinary top-five placement or recommendation superiority.
- Malformed URLs, private destinations, replay packets and fabricated/future observations being rejected after the fixes are successful defenses, not new failures to inflate this ledger.
- The two macOS Calendar tests and the Windows POSIX-permission assertion predate Discover. Their three failures remain in the host baseline and are outside Hoon's edit scope.
- A corrected reviewer assertion about retrieval provenance and a test-owned SQLite cleanup issue were test mistakes, not production defects.

## Presentation selection and next evaluation work

For a short presentation, use **F14** to explain evidence preservation, **F02** to explain persistent daily execution, and **F15** to explain fault isolation. F09 is a concise example of why real browser checks complemented unit tests. Show the trigger, the observed failure, the fix and the specific regression evidence; do not display private source bodies or claim human outcomes.

The engineering lesson is that visible results, evidence lineage and scheduling state all need explicit contracts. The remaining evaluation work is one consenting participant across five real dates, actual generic/plain-model outputs, usefulness and novelty ratings, important misses, category results and development-versus-held-out disclosure. Controlled five-date replay and these closed defects do not supply that missing evidence.
