# Leader handoff

Direct-use follow-up: [captured-news replay and browser evidence](backtest_validation.md) passed 87 replay assertions, 175 regression tests and 21 HTTP checks, plus independent evidence/containment checks. Chrome actions verified Useful, Skip, Refresh, Undo, original-article navigation and return. Only Discover tools/docs changed in this cycle; production ranking and original team files are unchanged. Five controlled dates are technical replay, not a completed human study. [Blank study forms](five_day_evaluation_checklist.md) are available.

Current-source follow-up: [recommendation evidence](fresh_input_validation.md) verifies actual current TLDR and NASA transcript inputs. Both appear in the focused two-input view; in the mixed 43-candidate view they rank 7 and 39 and are not in the top five. No ranking weight or timestamp was changed to force selection. Feed refreshes now preserve explicit imported text instead of replacing it with previews. Independent regression passes 175/175 and current-input checks pass 24/24; the known host platform failures and all remaining participant/integration dependencies remain explicit.

Latest follow-up: [actual input and date validation](input_date_validation.md). Real public EFF newsletter and MIT VTT imports are verified; these historical inputs are not current recommendations or participant observations. Reddit RSS has been retired and approved access is unavailable. Date comparison fixes preserve ordinary daily baselines and immutable snapshots. Existing team files and the unapplied integration boundary are unchanged.

## Scope and ownership

Authoring scope: Hoon's Discover component only. Baseline: `4ba4af338f0fbfec2bf5f794a2cdb7435d38bb8b`. Branch: `codex/discover`. All original tracked team files remain unchanged.

Live-validation update: see [actual source results and remaining work](live_validation.md). BBC/Guardian defaults now pass real collection and feedback checks. Safe HTTP diagnostics, BBC RSS URL normalization, immediate cached Undo and comma-separated CLI interests are included. Original Reddit/YouTube examples remain optional; Reddit returned 404. BBC IDs can differ from older tracker-bearing URLs, so do not claim seamless migration of old study feedback.

The component runs independently using `python -m discover serve`. Shared integration is supplied as `discover/integration.patch` and is **not applied**. The leader owns integration and merge coordination.

## Integrate on a review branch

1. Compare the current team revision with the pinned baseline. Do not force an old patch onto changed shared code.
2. Review the diff in `discover/integration.patch`: new import; cached Discover news adapter in `build_brief`; Discover-only rendering and early GET/POST routes in `serve`. Learning's `choose_stories` and shared feed collection are unchanged.
3. Run `git apply --check discover/integration.patch`. Apply only after ownership review with `git apply discover/integration.patch`.
4. Run the Discover checks, original team checks and a complete demo-machine smoke test. The generated in-memory integration tests help before application; they do not replace the real integrated run.
5. Start `python -m discover daily --time 07:30` in a process that remains running. This component does not install an OS scheduler. Ensure the team's morning briefing occurs after Discover refresh or explicitly coordinate its time.
6. Verify Overview uses the cached digest; Discover refresh does not fetch Learning; opening Discover does not write the shared briefs table; all protected pages still work.

The host integration follows the existing CSRF handling. The standalone server has additional Host/Origin/form-size controls. The original host server's broader security and request-parsing behavior remain leader-owned.

## Known team-level issues

- The original scheduler uses shared brief rows as completion evidence, and page requests can create those rows. Discover avoids that mechanism, but the leader must review the shared morning-brief behavior.
- The baseline original test suite has two Apple Calendar failures on Windows and one POSIX permissions assertion failure. These are pre-existing; do not silently change another owner's code. Verify Apple Calendar on the leader's Mac.
- A clean Windows environment may need timezone data for other modules. Discover has a documented Singapore fallback. This change does not alter team dependencies.
- Some existing teammate UI content is non-English. New Discover work is English; global translation requires the corresponding owner's coordination.
- Live RSS availability was verified in this environment; demonstration-machine source checks, the remaining named source types, real participant consent/ratings and final submission remain pending.

## Work sequence

| Owner | Next action | Completion evidence |
| --- | --- | --- |
| Hoon | Run source smoke test; inspect actual top-five evidence | Source statuses, snapshot ID, real input provenance |
| Hoon + consenting participant | Complete actual daily comparison, December 9–13 if feasible | One validated observation per actual local date |
| Leader | Review and apply integration on a branch | Scoped diff, app smoke test, no protected-page regression |
| Each module owner | Validate own module and share genuine failures | Reproducible evidence and attribution |
| Leader + Hoon | Prepare interim slides before December 10, 17:00 | Actual sample size and limitations stated |
| Team | Demo December 11; complete final package by December 13, 23:59 | Presented slides preserved; later evaluation results separate |

## Prepared coordination message — not sent

> Discover is ready for component review on the codex/discover branch. All existing team files are unchanged. The discover/ package includes feed/file ingestion, personalized digest ranking, feedback, daily snapshots, a standalone UI, tests and evaluation tooling. Actual BBC/Guardian collection and feedback checks passed, and all 145 regression tests passed. The shared integration is an unapplied patch for your review. Please coordinate changes to personal_agent.py and verify the integrated demo on your Mac before merging. Real five-day participant ratings, remaining named input types and demonstration-machine checks remain separate completion tasks. No API key, raw publisher feed body or participant data is included.

## Merge and data precautions

Do not copy `data/`, local audit profiles or private evaluation inputs into Git. No key file is needed. A key was disclosed in the earlier chat; its owner should rotate it. This package neither stores nor uses that key.

A passing component review is an internal engineering acceptance, not a predicted professor score or a claim that the whole team project is ready for submission.
