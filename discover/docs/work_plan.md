# Discover work plan and next cycle

Current review and remaining-owner checklist: [pre-PR responsibility audit](pre_pr_review.md) and [leader handoff](handoff.md). The dated milestones below preserve earlier evidence and test counts; they are not all the latest release.

December 9 direct-use update: [backtest and browser results](backtest_validation.md) cover 54 actual articles across five controlled local dates, with 87 replay assertions and 175 regression tests passing. Production browser actions and 21 HTTP checks passed. Independent review closed two verification-tool gaps; production behavior needed no new correction. [Human-study checklist](five_day_evaluation_checklist.md) and [blank record](five_day_evaluation_record.md) are ready but unfilled. Actual human evaluation and leader integration remain pending.

December 9 current-input update: a current TLDR AI issue and NASA transcript with exact official video publication time now pass actual recommendation checks. Focused selection is 2/2; mixed ranks are 7/43 and 39/43, outside the ordinary top five. Corrected imported-text loss on feed refresh. Independent suite: 175/175; actual current-input checks: 24/24. See [current-source results](fresh_input_validation.md). Recurring collection, real participant evidence and leader integration remain pending.

December 9 input/date follow-up: real EFF newsletter and MIT YouTube-associated VTT input are now verified in an isolated replay profile; historical or unknown dates remain excluded. Singapore midnight, cached Undo baselines and scheduler restart behavior have dedicated regressions. Reddit RSS retirement is an external unmet requirement. See [current evidence and remaining dependencies](input_date_validation.md); earlier pending-real-input statements below are historical.

Historical December 9 live-validation milestone: D04 and the RSS portion of the real-source feasibility cycle gained actual HTTPS evidence, plus native-browser feedback checks. That release had 145 passing tests. See [the recorded live results](live_validation.md). The original 132-test development milestone below is also historical; real multi-day participant evaluation is still pending.

## Completed component tasks

Hoon is the student owner. The agents are implementation/review assistants, not additional team members. Hoon should read the code and reproduce the demonstration before claiming the contribution in the presentation.

| ID | Work item | File or evidence | Status |
| --- | --- | --- | --- |
| D01 | Reconcile course requirements, leader brief and ownership | requirements.md, handoff.md | Complete; study/integration gates separated |
| D02 | Pin and inspect repository before execution | Baseline 4ba4af3; external security audit | Complete with documented coverage limits |
| D03 | Define shared Discover data contracts | contracts.py, CONTRACT.md | Complete |
| D04 | Parse RSS/RDF/Atom and normalize safe URLs | ingestion.py | Complete; mocked transport and real BBC/Guardian HTTPS verified |
| D05 | Import permitted newsletters and transcripts with honest dates | ingestion.py, CLI | Historical EFF/MIT and current TLDR/NASA inputs verified; recurring fresh inputs remain an operational task |
| D06 | Deduplicate and retain source provenance | ingestion.py | Complete |
| D07 | Keep state separate from the team database | service.py | Complete |
| D08 | Rank the full eligible pool and explain selections | service.py | Complete |
| D09 | Freeze daily revisions and compare prior-day content | service.py | Complete |
| D10 | Record Open/Useful/Skip/Undo idempotently | service.py, web.py | Complete |
| D11 | Handle source failures, sparse feeds and excluded dates honestly | service.py, ui.py | Complete |
| D12 | Run an independent daily process with owned leases | service.py, CLI | Complete; actual long-running deployment pending |
| D13 | Render English desktop/mobile UI and accessible native forms | ui.py | Complete; Chrome interaction verified |
| D14 | Produce fair generic/plain-model evaluation packets | evaluation.py | Complete; actual plain-model responses pending |
| D15 | Reject replay, altered evidence and inflated denominators | evaluation.py, independent tests | Complete |
| D16 | Prepare shared integration without editing shared code | integration.py, integration.patch | Complete; leader application pending |
| D17 | Run independent adversarial review and author corrections | reviews/independent_review.md | Complete; all identified P1/P2 closed |
| D18 | Verify ownership, tests and synthetic HTTP/browser flows | verification.json | Complete |
| D19 | Document operations, study procedure and handoff | README.md and docs/ | Complete |
| D20 | Collect real prospective study results and integrated demo evidence | evaluation_protocol.md | Pending external participation/integration |

## Agent coordination used

Ingestion/evaluation, state/UI, and independent security/acceptance review ran in parallel where ownership did not overlap. Root owned contracts, CLI/web adapters, integration, final verification and packaging. A worker could identify a defect in another file but returned it to the file owner for correction. The independent reviewer wrote adversarial tests and withheld acceptance while concrete release blockers remained. Root then verified the combined suite, original-file hashes, in-memory integration and native-browser flow.

The independent reviewer measured 131 passing tests; root added a response-header regression and measured the final 132 passing tests. This sequence is preserved rather than rewriting earlier results. No feedback score or failure-case count was invented to meet the course requirements.

## Next cycle: recurring inputs and integration

BBC/Guardian, dated newsletter and transcript feasibility checks are complete in the reviewed environment. Hoon still needs recurring permitted inputs and checks on the actual demonstration machine. Preserve successful and failed source statuses; require at least five eligible stories before a full daily comparison. Resolve approved Reddit access or agree on its course treatment. Do not represent technical previews as participant evidence.

Parallel work after that checkpoint:
- Hoon reproduces the verified source/date/feedback path on the demonstration machine and explains the implementation.
- The leader reviews the proposed shared patch and owns integration changes.
- A consenting participant completes daily ratings using the frozen packet.
- Other owners test their modules and provide genuine failures/contribution notes.

Root or a designated integration reviewer compares the current upstream revision, reviews only the proposed diff, reruns component and host checks, and verifies the complete user path. Merge coordination follows the team's notification rule; the prepared handoff message is not automatically sent.

## Next cycle: study and submission

Run one genuine comparison per actual local date. Keep the same participant and record any implementation, model or source changes. Never backfill missed dates. By the December 10 materials deadline, show actual interim results. Keep the slides shown on December 11 unchanged in the final package; place later study results in the final evaluation document.

The final reviewer should reject unsupported completion claims, mismatched snapshots, fabricated participant ratings, overwritten raw responses or untested integrated behavior. A shortfall is reported as a limitation, with the actual count and reason.

## AI-use disclosure draft

> Hoon used Codex agents to implement and review the isolated Discover component. Parallel assistants worked on ingestion, state/UI, and independent adversarial review under fixed file ownership. An orchestrator integrated the new component, reran tests, inspected native-browser behavior and preserved existing teammate files. Hoon remains responsible for understanding the implementation, validating real sources, coordinating integration and collecting genuine participant evidence. Automated tests and synthetic previews are reported separately from real-user evaluation.

This describes the development process in this session. It is not a claim that Hoon has already performed the pending personal review or study.
