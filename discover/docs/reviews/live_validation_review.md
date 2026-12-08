# Independent live-validation review

**Decision: accepted for the bounded Discover handoff and the reviewed public-feed validation scope.** No identified P1/P2 defect remains open in the reviewed changes. This acceptance does not certify the five-day human study, permanent source availability, public deployment, or the complete team's platform-dependent integrations.

Date: December 9, 2026, Asia/Singapore. This report supplements and preserves [the earlier independent review](independent_review.md). No fresh numeric grade is assigned.

## What was independently verified

The reviewer statically inspected the live harness and source configuration, the updated ingestion transport, the cached Undo revision, web adapter and CLI. The reviewer ran the constrained regression harness and inspected recorded live evidence and capture hashes. The orchestrator performed the actual live network runs and browser actions; those observations are explicitly attributed below.

Measured regression command:

`python -I -B discover/tools/run_checks.py --suite discover --report data/discover-checks/independent_live_phase_regression.json`

Result: **145/145 tests passed**, with zero failures, errors or skips. This includes **27 independent adversarial test methods**. The four new independent methods cover:

- Comma-separated interests followed by the view subcommand, without swallowing the subcommand or creating storage.
- Separate, trimmed interest labels in a generated profile.
- Empty, excessive and overlong interests rejected before storage.
- Immediate Undo restoration after a regenerated digest, without fetching or calling daily generation; a five-item cap, immutable source evidence and old snapshots, idempotency, and rejection of the cached revision as prospective study evidence.

The independent tests remain synthetic and are not participant observations. The test runner uses credential-free disposable data, blocked network/process operations and filesystem bounds. Python audit hooks are not an operating-system sandbox.

## Changes reviewed and closed findings

| Area | Finding | Resolution and verification |
| --- | --- | --- |
| Live capture durability | A filename based only on source ID could be overwritten by a later preview refresh, invalidating an earlier report's capture hash. | Captures use source-ID and full payload-hash filenames, exclusive creation, and no overwrite of an existing payload. Independent hashes and byte counts match the latest report. |
| Study separation | Automated feedback over real news initially produced ordinary study-eligible snapshots. | Technical-check ingestion marks sticky replay provenance. Reports explicitly state real_public_sources=true, automated_interactions=true, study_eligible=false, human_observations=0 and paid_api_calls=0. Source content is real; interactions are automated. |
| Source-file boundary | The source file was initially read before enforcing the intended path restriction. | Its resolved path must stay inside discover/, use a bounded sources*.json file, and contain one to twelve sources. Source records are canonicalized before logging. Credential-bearing or secret-query URLs are rejected. |
| Undo after regeneration | Undo changed a preference but did not immediately restore a story excluded by a later digest. The first live pilot's extra generate call masked this UI gap. | Undo now appends an explicit cached revision in the same feedback transaction. It restores the requested eligible story immediately, preserves the original source timestamps/content and prior snapshots, and sets retained=true/cached_revision=true. The new independent test directly verifies the current view without another generation call. |
| CLI interests | Global nargs='+' consumed the view subcommand in ordinary --interests AI view usage. | The public CLI now accepts one comma-separated argument, with one to twelve nonempty labels of at most 100 characters each. The independent parser/profile/bounds tests pass. |
| Feed errors | A generic error hid the meaningful upstream HTTP status. | Only validated numeric status values and fixed English guidance are returned. Untrusted reason text, headers or response bodies are not reflected. |
| BBC RSS tracking | BBC RSS tracking parameters produced avoidable URL/identity variants. | Only at_campaign/at_medium values equal to RSS are removed, and only on bbc.com/bbc.co.uk or their real subdomains. Other hosts, parameters and values retain their meaning. |

The Undo revision uses only the latest frozen eligible candidate pool. It cannot restore an expired, excluded or unrelated story by borrowing different evidence. It recomputes the local preference explanation and identifies an explicit Undo selection when restoration changes the top five. The revision is not a newly fetched daily digest. Evaluation rejects retained revisions, including this one, rather than silently counting them as a prospective observation.

The BBC normalization can change article IDs for URLs previously stored with those tracking parameters. Validation therefore used fresh technical profiles. No migration or continuity across an existing real participant study is claimed; prior frozen evidence must remain unchanged if such a study exists elsewhere.

## Latest real-source evidence

Primary inspected evidence:

- data/discover-live-checks/live-y5drc_8g/live_report.json
- data/discover-live-checks/live-y5drc_8g/network_events.jsonl
- data/discover-live-checks/live-y5drc_8g/captures.jsonl
- The two content-addressed XML files referenced by that report.

Process ID: **32580**. Observation window: **01:06:33-01:06:35 SGT**, December 9, 2026. Runtime: existing Python 3.12.16 and OpenSSL 3.5.9. No dependency was installed for this validation.

The inspected default configuration contained BBC Technology and The Guardian Technology. Both succeeded: BBC returned HTTP 200; Guardian followed a same-host HTTP 302 redirect and then returned HTTP 200. Recorded outbound HTTP requests were GET requests to the selected feed hosts over validated public addresses on port 443. The code retains hostname/certificate verification and address pinning; this evidence is Python-process instrumentation, not host-wide packet capture.

| Measured result | Value |
| --- | --- |
| Successful / failed configured sources | 2 / 0 |
| Parsed items received | 52 |
| Eligible candidates | 41 |
| Items excluded as older than 14 days | 11 |
| Selected digest items | 5 |
| Automated functional checks passed | 13 / 13 |
| Human study observations | 0 |
| Paid API calls | 0 |

All thirteen checks passed, including immediate Undo after regeneration, appending a cached revision, no fetch during Undo, immutable original snapshot evidence, feedback effects on ranking, pure cached reads and persistence across service instances. The final snapshot has retained=true and cached_revision=true; both initial and final snapshots retain replay=true. These checks demonstrate technical behavior, not human-rated usefulness.

All six recorded production-file hashes (contracts.py, ingestion.py, service.py, web.py, ui.py and __main__.py) match the files inspected after the run. The continuous network journal contains 15 valid records, matching the report's 15 events; the capture journal contains two records, matching its two captures.

The raw file lengths and SHA-256 values were independently recomputed:

| Capture | SHA-256 | Result |
| --- | --- | --- |
| BBC Technology | f94f6daf7e34c172b18d91a11e0942948877feca2d785c60318e5bff2d8cc030 | Hash and byte count match |
| Guardian Technology | 1bc1474a7f856ecbe3b5523b1ddee0d11ec97c4de815dc2a6408a30a35a62eef | Hash and byte count match |

The earlier broader pilot, live-pj9si4gc, tested four configured sources: BBC, Guardian and the configured YouTube feed succeeded; Reddit returned **HTTP 404**. Its three captures also passed independent hash/length checks. That pilot received 67 items, retained 44 eligible candidates and excluded 23 older items. Its eleven functional checks included an extra generation after Undo and therefore did not prove immediate UI restoration. The later thirteen-check run closes that specific gap. Reddit was preserved as an optional source and was not silently reclassified as successful. The default two-source success does not establish that every optional source is available.

## Browser evidence and observation limits

The orchestrator reports this sequence against the real-news preview:

1. Skip reduced five items to four.
2. Refresh returned five items without the skipped title.
3. Undo immediately restored the title while keeping five items.
4. Useful displayed aria-pressed=true.
5. Open navigated to the corresponding BBC source page; the destination URL and title were verified.

These are orchestrator-observed browser results. This reviewer did not independently operate that browser and does not present them as first-hand computer-use observations.

The saved data/discover-live-checks/live-c2xhmvpm/browser_state_check.json was independently read. It records a five-item cached revision, replay=true, saved Useful/Open state and successful BBC/Guardian source status, with real_human_study=false. This corroborates persisted technical state but does not replace the browser observation itself.

The earlier --serve process was interrupted before its final preview_report.json persisted. That aggregate report is unavailable; its absence must not be described as successful complete preview logging. Raw captures remained content-addressed and the read-only browser-state check was saved. The final harness now flushes network and capture metadata continuously to JSONL, and the later one-shot run verifies those journals. It does not retroactively reconstruct missing events from the earlier browser session. Browser traffic remains outside the Python network guard.

## Security and ownership boundary

The reviewed live path clears credential-bearing environment variables, reads only reviewed Discover/runtime/profile files after preflight, writes only to an isolated technical profile, restricts DNS to selected feed hosts, allows connections only to validated public addresses on port 443, and rejects additional networking/external execution. Optional serving is limited to the selected loopback address/port. The four recorded containment probes cover unlisted DNS, a prohibited connection, an unrelated read and an outside-profile write.

The harness wraps the real production fetcher to observe requests and save returned bytes; it does not supply a fake fetcher. It imports no teammate application module and does not read the team's API, email or calendar credentials. The separate runtime/security review still governs residual OpenSSL/host-defense/advisory limitations. Successful TLS requests do not prove the runtime has no vulnerability.

All **12 original team files** were independently rechecked against the audit's raw local SHA-256 values and remain unchanged:

.gitignore, README.md, apple_calendar.js, config.example.json, evaluate.py, evaluation/digest_ratings.csv, evaluation/email_labels.csv, evaluation/failure_cases.csv, personal_agent.py, pyproject.toml, tests/test_core.py and uv.lock.

## Final bounded signoff

The reviewed Discover changes, updated public CLI and cached Undo behavior are accepted, with no identified unresolved P1/P2 defect in this scope. The latest one-shot run demonstrates successful real fetching and technical behavior for the two default feeds. The optional Reddit failure, runtime-security limits, prior interrupted preview-report gap and article-ID transition are documented rather than counted as passes.

The remaining work outside this signoff is leader application/review of the integration patch, complete team-platform verification, future source availability checks as needed, and genuine prospective participant evaluation. **No real human-study requirement is certified complete.**
