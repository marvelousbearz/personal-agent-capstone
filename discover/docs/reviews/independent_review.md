# Independent Discover review

Status: **Accepted for controlled component handoff.** All concrete P1/P2 findings below are closed. This is an independent engineering review, not a professor's predicted grade, public-deployment approval or proof that the course study is complete.

Review date: December 9, 2026, Asia/Singapore. Baseline team commit: 4ba4af338f0fbfec2bf5f794a2cdb7435d38bb8b. The reviewer authored only this report and tests/test_independent_review.py. Production-code corrections belong to their original owners.

## Scope and method

Read service.py, evaluation.py, web.py, __main__.py, integration.py, contracts.py, CONTRACT.md, integration.patch, tools/run_checks.py and the new ui.py. Read the existing evaluation/state tests and relevant ingestion code for API-boundary context. Reviewed the revised schema-v2 evaluation implementation after its owner applied corrections. This review does not certify unexecuted live networking, actual human ratings or Apple Calendar behavior.

Tests run through the existing bundled Python with -I -B and tools/run_checks.py. The harness clears credential-bearing environment variables, redirects the profile and data to disposable paths, audits file access, and denies DNS/socket/subprocess activity before target imports. Its read/write denial canaries and allowlisted paths are now recorded. This is Python-level containment, not an OS sandbox. No paid API, real mailbox, real calendar or user credential was used.

Command: python -I -B discover/tools/run_checks.py --suite discover --report data/discover-checks/independent_review_initial.json

Initial result: 98 total tests; 11 failure records and 3 error records, including subtests. All failures/errors were exposed by independent adversarial tests. Nineteen independent test methods were present in that run; a twentieth replay-lineage test was added afterward. Existing shared baseline results supplied by the orchestrator are 18 passes and 3 pre-existing Windows/platform failures out of 21 tests (two macOS Calendar guards and a POSIX permission expectation). Those failures must remain separately labelled.

## Concrete findings and acceptance conditions

| ID | Severity | Reproduction and consequence | Acceptance condition | Current state |
| --- | --- | --- | --- | --- |
| IR-01 | P1 | Evaluation checked output membership by ID only. Changing a selected URL or reversing the generic baseline still yielded a valid daily observation. | Bind full source identity to frozen candidate evidence; preserve snapshot/versions/profile; verify the actual newest-five generic selection/order; preserve and match plain-model prompt/raw output. | Closed; independently verified schema v2 |
| IR-02 | P1 | A scheduler worker that outlived its five-minute lease overwrote a newer completion. A stale successful worker also created another snapshot. Both cases reproduced deterministically. | Lease/run-token checks before generation and compare-and-swap completion; a superseded worker cannot change winner state or add a second snapshot. | Closed; both race tests pass |
| IR-03 | P1 | Replay generation did not persist replay provenance. A later normal snapshot export set replay=False, removing the warning through ordinary CLI use. | Persist replay provenance on generated/imported evidence, preserve it on later generation, and export stored replay OR export replay. Prospective packet creation must reject it. | Closed; normal export preserves replay |
| IR-04 | P2 | Plain-model prompt included Discover score, explanation, feedback and ranked candidate order. | Provide neutral-ID-ordered Article evidence and legitimate shared profile/previous-digest context; exclude treatment ranking fields. | Closed; neutral prompt and previous_items verified |
| IR-05 | P2 | Packet shared mutable lists/dicts with the caller; later snapshot mutations changed already-created packet evidence. | Defensive deep copy at packet creation and consistency/hash validation thereafter. | Closed; independent mutation test passes |
| IR-06 | P2 | Packet accepted a future snapshot timestamp, replay=True at the library boundary and arbitrary nonempty commit text. | Validate aware chronological generation/packet/observation times, local day, replay status and full 40-hex commit provenance. | Closed; independent boundary tests pass |
| IR-07 | P2 | Numeric category name passed validation then crashed aggregation. | Invalid nested category types reject the record without crashing the report. | Closed; malformed category rejected |
| IR-08 | P2 | Invalid --as-of or --timezone setup ran outside the CLI error handler and escaped as tracebacks. | Return a concise English failure and exit code 1, with no traceback or untrusted-value echo. | Closed; both CLI cases pass |
| IR-09 | P2 | Non-ASCII CSRF text raised TypeError in compare_digest before request error handling. | Reject malformed tokens with 403 and no state writes. | Closed; independent Unicode-token test and real HTTP smoke pass |
| IR-10 | P2 | The public evaluation function skipped the future-time guard when its optional reference_time was omitted. | Default to current aware UTC; permit explicit fixed time only for controlled replay/tests. | Closed; controlled-clock independent test passes |
| IR-11 | P2 | Repeated category/system ratings within one participant/day inflate category denominators and means. | Reject duplicates, including whitespace/case variants, before aggregation. | Closed; independent and owner duplicate tests pass |
| IR-12 | P1 | Root browser testing found native form POSTs rejected for Origin:null under Referrer-Policy:no-referrer, despite passing programmatic HTTP smoke tests. | Preserve valid same-origin form Origin while rejecting hostile origins; verify native feedback in an actual browser. | Closed; same-origin policy reviewed, root verified Chrome Skip/Undo, and HTTP smoke covers Useful |

No P0 finding was identified. P1 means an important correctness/evidence gate that must close before engineering acceptance; it does not imply a confirmed externally exploitable vulnerability.

## Behaviors already verified by the initial independent run

- Useful, duplicate-event replay and Undo preserve the stored snapshot and do not double-count the same rating.
- Reusing an interaction event ID for a different action is rejected.
- Partial source failure retains healthy stories and source-error provenance.
- An all-failed refresh preserves the last good snapshot.
- An unsafe article URL is rejected without corrupting the saved digest.
- The host Discover GET adapter can render without initializing storage or calling the shared host brief/database builder.
- Future observations are rejected when an explicit reference time is supplied.
- Valid synthetic structural fixtures are labelled as test fixtures, do not count as five real days, and expose the authentication limitation.

## Limits of evidence and course readiness

Local snapshot hashes detect inconsistent edits; they do not authenticate a participant or prevent a person from fabricating an entire packet and recomputing hashes. Real participant involvement, contemporaneous capture and retained source/model evidence must support any study claim. Test fixtures and model-generated ratings must never enter the observation directory.

If no earlier real study data exists, December 9-13 is the first possible five-date window under the stated schedule. The December 10 upload and December 11 presentation can contain only clearly labelled interim results. Even the final December 13 claim depends on an actual fifth observation occurring before the submission cutoff. No number of tests, repeated same-day records or backdated files meets that requirement.

A separate leader-approved integration patch remains unapplied. Passing isolated tests establishes the component's tested contracts; it does not prove that the team's complete running application is integrated or that platform-specific features work.

## Final acceptance checklist

Final independent code run: **131/131 Discover tests pass**, zero failures/errors/skips, including 23 independent adversarial methods. Evidence: data/discover-checks/independent_release_final.json. This count is the reviewer's measured run; the orchestrator may append further response-header regression checks and publish a larger final count. No earlier successful count is being substituted for an unresolved failure.

The orchestrator separately reports successful native Chrome feedback after the header correction: Skip reduces five stories to four and exposes Undo; Undo restores the first title and five stories. Desktop and 390-by-844 mobile screenshots were inspected, with no observed horizontal overflow; keyboard Tab reached a labelled source control. No app console error was observed; an unrelated pre-existing wallet-extension error was separated from app findings. No external article link was followed. These browser observations are attributed to the orchestrator, not falsely claimed as this reviewer's direct computer use.

Independent correction run before IR-11/IR-12 closure: 129/129 Discover tests pass, including 22 independent methods, with zero skips. Evidence: data/discover-checks/independent_discover_final.json. The independent in-memory integration run reports 18/21 passes; the same exact three test names fail as the unchanged Windows baseline. Evidence: independent_integrated_final.json and baseline_tests.json. All 12 original files still match the audited raw local SHA-256 values. A test-owned SQLite connection was explicitly closed after Windows exposed the review fixture's cleanup issue; no production leak was attributed to that fixture failure.

The synthetic preview harness was reviewed and hardened separately: only the requested loopback bind and actual bound-port connects are permitted; external DNS, legacy DNS, UDP and process execution are denied; filesystem writes remain inside its disposable profile. Four denial canaries pass. The populated HTTP smoke report records 13 passing checks and only 127.0.0.1:8766 bind/connect events. This observed Python-process traffic is not host-wide packet capture. Browser traffic is outside the Python guard; external story links must not be followed during synthetic preview verification. The first sandbox attempt was blocked by Windows socket permissions; the same guarded scope was used for the later loopback run. No firewall settings were changed.

- Close and independently rerun every P1/P2 test above.
- Run the relevant Discover regression suite and compare baseline/integrated host regression results without relabelling pre-existing failures.
- Verify the final diff touches only owned Discover artifacts and keeps all original team files unchanged.
- Preserve English documentation, source provenance, zero-secret/no-paid-call boundaries and the isolation evidence.
- Record final engineering score only after these gates, with the score explicitly separate from external integration and the real five-day course study.

## Internal engineering assessment

**92/100 for controlled component handoff; accepted.** This rubric rates the implementation and the evidence available in this review. It does not predict a professor's grade.

| Dimension | Score | Basis and remaining limit |
| --- | --- | --- |
| State, ranking and feedback correctness | 25/25 | Determinism, failure retention, undo/idempotency and both scheduler races independently verified |
| Evaluation integrity and baseline fairness | 24/25 | Frozen evidence, deterministic generic baseline, neutral plain-model context, replay lineage and denominator checks verified; human provenance remains external |
| Security and isolation evidence | 17/20 | Reviewed URL/input boundaries, no credential or paid-model use, verified denial canaries and restricted loopback; Python guards are not an OS sandbox and full host/advisory coverage is incomplete |
| Regression and user-flow verification | 16/20 | 131 tests, unchanged baseline failure set, HTTP smoke and attributed real-browser flows; production external feeds and cross-platform team integrations were not exercised |
| Ownership and handoff boundaries | 10/10 | All 12 original team files unchanged; module isolation and unapplied narrow integration patch preserved |

No open P0/P1/P2 defect identified by this review remains in the accepted component. This statement is bounded by the inspected code and tests, not a claim that undiscovered defects cannot exist.

The remaining **external completion gates** are leader review/application of the integration patch, real configured-source validation under the approved runtime/network scope, final team-platform testing, and the prospective human study. The course evidence requirement is **not certified complete**. No real participant ratings were inspected or created in this review. If earlier real observations exist outside the reviewed repository, they must be verified separately; otherwise the five-day deadline constraint above still applies.
