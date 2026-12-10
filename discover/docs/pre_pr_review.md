# Discover responsibility and Draft PR review

> **Historical standalone pre-PR record.** The body below preserves its original release, ownership boundary and measured counts. It predates the user's later authorization to connect Discover on a separate integration branch. Its references to an unapplied patch, unchanged original host files and 177/87/18-of-21 results describe that earlier state, not the current candidate. For the applied Discover-only connection, fresh evidence, independent review and merge conditions, read [integration validation](integration_validation.md) and the [current handoff](handoff.md). Do not apply the patch again based on this historical record. No main merge or completed human study is implied.

Reviewed December 9, 2026, Asia/Singapore. **Accepted for an isolated Draft PR review. Full course completion is not established.** The latest production correction and documents received independent review; no unresolved P0/P1/P2 code blocker remains within that reviewed scope.

## Assignment and source hierarchy

Hoon owns Discover: news recommendations, corresponding to Track 1 Module B. The source is the leader's one-page requirements PDF, page 1, SHA-256 `e12a8dffc056d385f81e5a11febf2ca6b32ad80455ab5611b10e90746a9a039b`. Its text and rendered page were rechecked. It forbids changes to other owners' modules/framework and requires group notice before any eventual merge. Its relative phrase "tomorrow evening" is not a dated course deadline. The user authorized publishing the owned branch and creating an English Draft PR, with no main or teammate edits.

Tracks v2 pages 1-2 define the required Personal Agent core and Module B. Spec v2 pages 3-5 define implementation, tools and evaluation; pages 2-4 and 6 cover presentation and submission. Course requirements take precedence over an informal suggestion that a working interface alone is sufficient. The original source PDFs and private chat screenshots are not included in this public contribution.

## Ownership and publication boundary

- The checked GitHub main head is `4ba4af338f0fbfec2bf5f794a2cdb7435d38bb8b`, matching the reviewed base. The local branch is `codex/discover`.
- Every proposed path is under `discover/`. All 12 original team-file hashes match the initial checkout. No dependency, shared database, framework, calendar, inbox, learning or scheduling-owner file is modified.
- [integration.patch](../integration.patch) is an unapplied proposal. Adding or merging this directory alone does not wire Discover into the existing team UI. Applying shared changes remains a separate leader-owned action.
- The pre-push scan covered all 94 historical Discover blobs then present, plus the current working files, for credential patterns. It found no matching secrets. No raw captured publisher bodies, SQLite state, API files, actual model replies or participant records are tracked. Targeted pattern checks are not a guarantee that every possible secret form is detectable.
- The branch publication and Draft PR do not authorize merge, auto-merge, a group message, or edits to another branch.

## Complete assignment checklist

| Responsibility | Implemented evidence | Remaining acceptance |
| --- | --- | --- |
| News ingestion | Actual BBC/Guardian RSS; RSS/RDF/Atom parser and bounded public transport | Recurring fresh input and demonstration-machine availability |
| Named Reddit input | Explicit unavailable/retired-source diagnostic | Approved working access or an instructor-approved scope decision |
| Newsletter and YouTube transcript input | Explicit file import; current TLDR/NASA evidence verified and retained against metadata refresh | Permission/source-policy treatment and recurring current input. Technical preparation used fixed public HTML extraction; this is distinct from official API/RSS refresh |
| Deduplication and grounding | Canonical URL and exact normalized title-plus-excerpt matching, provenance and source excerpts | Human inspection of real ambiguous duplicates and source fidelity |
| Daily top five and change summary | Deterministic ranking, independent daily process, immutable prior-selected comparisons and stale labels | Actual successive-day operation; "new to this digest" is not a new publisher event |
| Learn from reading | Open/Useful/Skip/Undo persistence, bounded influence, immediate hiding/restoration | Actual user preference observations |
| Usable interface | English desktop/mobile component; direct browser reading/feedback path verified | Leader integration and target-machine demonstration |
| Generic comparison over at least five days | Frozen newest-five baseline, record validation and blank study forms | One person's actual observations on five distinct dates, with important misses. Current human observations: zero |
| Plain-model and category evaluation | Neutral same-context prompt, actual-response validation, category denominators | Actual ChatGPT/Claude output, usefulness/novelty ratings, per-category report and development/held-out disclosure |
| Tools, failures and reproducibility | Bounded tool table, tests, source hashes, technical failure evidence and handoff | Team-wide minimum ten genuine individually analyzed failures; clean-checkout/uv and demo-machine checks |
| Required core and final delivery | Cached news adapter proposal and contribution documentation | Leader's integrated scheduled brief, calendar/confirmation path, at least three chosen modules, slides, videos, exact final files and public working links |

The [tool table](tool_spec.md) now includes the explicit "what it does not do" field required by Spec page 4. The [evaluation protocol](evaluation_protocol.md) uses fresh study state, consistent interests/timezone/sources, non-overwriting evidence exports, separate unscored packets and exactly one selected completed observation per person/date. Schema-optional category fields do not waive the Spec page 5 category-report requirement.

## Defect corrected before publication

**P2: one extreme publication date could discard an otherwise healthy feed.** A local timestamp near year 1 or year 9999 can parse successfully but overflow when converted to UTC. The unguarded conversion previously raised `OverflowError` for the entire feed. The corrected parser treats that item's date as unknown, preserving healthy siblings; unknown dates remain ineligible for a current digest. Explicit import dates fail with an actionable representable-UTC validation error. Two regression methods cover both boundaries and newsletter/transcript imports.

Historical review wording was also corrected: 132/145/175-test milestones retain their dates, current handoff reports the latest 177, and previous Reddit parsing is not presented as working access. Prior reports remain available rather than being rewritten as new observations.

## Verification and practical limits

| Evidence | Observed result |
| --- | --- |
| Latest guarded Discover suite | **177/177 passed**, zero failures/errors/skips |
| Latest unchanged-corpus replay | **87/87 passed**, 54 original articles, all original dates retained |
| Proposed host integration in memory | **18/21**, exact same three original Windows failures; no additional failures |
| Unapplied patch | `git apply --check discover/integration.patch` passes |
| Prior direct-use release `f53f52d` | 21 HTTP, 6 evidence-binding, 4 containment checks and 10 Chrome observations; see [dated report](backtest_validation.md) |
| Current production delta after that browser run | Publication-time overflow handling and its validation error only; UI/routes/ranking unchanged |
| Ownership | All 12 original files unchanged; only Discover paths proposed |

The three integration failures are two Apple Calendar tests that require macOS and one test expecting POSIX `0600` permissions on Windows. They predate Discover and remain the corresponding owner's responsibility. This is not a fully passing integrated application claim.

The latest replay is `data/discover-backtests/replay-ypn_o2c7/backtest_report.json`; regression and integrated results are `data/discover-checks/prepush-ingestion-boundary-tests.json` and `prepush-integrated-tests.json`. The public [verification index](pre_pr_verification.json) binds hashes and counts without publishing private raw input. The earlier live collection/current-input checks remain historical source evidence, not newly repeated network calls.

Five controlled dates use one captured corpus and deliberate automated feedback. They are not five observed days, five human ratings or a measure of recommendation quality. No actual plain-model comparison or paid API call was made. Earlier internal engineering scores are not a predicted professor's grade.

## Next actions by owner

1. **Hoon and leader:** review the Draft PR and agree on approved Reddit access and the course treatment of manually imported newsletter/transcript evidence.
2. **Leader with Hoon:** apply shared integration separately, verify the actual demonstration machine, coordinate scheduled execution and announce any eventual merge in the group.
3. **Hoon and one consenting participant:** collect genuine daily comparisons using the [checklist](five_day_evaluation_checklist.md) and [record](five_day_evaluation_record.md), preserving actual model replies, ratings, misses and categories.
4. **Hoon:** explain and reproduce the code, maintain current permitted sources and contribute this reproduced date-overflow failure plus other genuine cases to the team evaluation.
5. **Team:** finalize the tools table, at least ten analyzed failures, contribution/reflection and correctly named presentation/final artifacts, with public working repository/demo links.

Working deadlines are December 10 at 17:00 for presentation materials, December 11 at 18:30 for the presentation, and December 13 at 23:59 for final submission, using Asia/Singapore. The original PDFs do not specify a timezone; confirm the course announcement. Do not backfill observations or claim future evidence to meet these dates.
