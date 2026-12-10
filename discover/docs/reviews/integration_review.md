# Independent Discover integration review

Review date: 2026-12-09, Asia/Singapore. Reviewer: independent review agent, with no runtime implementation ownership. Repository writing is limited to this review record.

## Current verdict

Accept the Discover tab integration, automated checks and recorded synthetic-browser workflow for leader review. Two concrete P2 findings were raised, fixed by the implementer, and independently rechecked. No unresolved P0/P1/P2 runtime finding remains in the reviewed Discover integration scope. Merge readiness remains conditional on the leader's actual demonstration-machine check and coordination. This review does not authorize or perform a main-branch merge and does not establish course completion.

## Ownership and compatibility

- Compared the candidate against the pinned original host and latest upstream commit `423ecb8f0e7e42445eedb47c0a03cb73d27b11ba`.
- Outside `discover/`, the runtime implementation changes only the host import, Discover rendering branch, early Discover GET dispatch and early Discover POST dispatch. A subsequently requested presentation edit is a separate, explicitly authorized task outside this runtime review.
- Independent AST comparison found only `render` and `serve` changed; no function was added. Baseline reconstruction passed its pinned SHA-256 check, and the actual host exactly matched the generated narrow patch.
- The original rendering signature, `build_brief`, shared scheduler, Overview behavior and other team functions remain intact. Existing host shell configuration reads remain; the review does not claim the whole application never reads configuration or credentials. Host CLI startup still owns its existing credential-loading behavior.
- Discover GET uses a cached, read-only view. Refresh and feedback use Discover state. The route helper validates Discover requests before the legacy parser and does not change that parser for other endpoints.
- The profile uses only supported source kinds and bounded public URLs. Settings are immutable per process, with restart required for edits. Invalid profiles do not fall back to fetching bundled sources.

## Findings and resolutions

| Finding | Severity | Resolution and evidence |
| --- | --- | --- |
| The first integration indexed `brief['_discover_view']` unconditionally, breaking existing direct `render(brief, page='/discover')` callers and a core test. | P2 | The Discover branch now uses the supplied private view or a read-only adapter fallback. The function signature remains unchanged. The actual core suite now has exactly the baseline's three Windows failures and no additional failure. |
| A canonical public URL with a Unicode path raised `UnicodeEncodeError` while constructing the HTTP `Location` header, after Open feedback had been recorded. | P2 | The response helper validates and converts the target to an ASCII URI before emitting headers, preserving existing percent escapes. The reviewer independently repeated the original pure in-memory reproduction with the real `BaseHTTPRequestHandler` header encoder; the Korean path encoded successfully and an already escaped path remained unchanged. New tests also cover Unicode/preescaped targets and invalid redirects before headers. |

Review feedback additionally corrected the profile-example allowlist and strengthened the HTTP test scenarios. Malformed framing checks send no body and require early rejection, avoiding Windows TCP-reset races from deliberately invalid headers with separately transmitted bodies. Expected source-cache read attempts remain denied and explicitly recorded; they are not hidden or permitted.

## Evidence inspected

| Evidence | Result | Qualification |
| --- | --- | --- |
| `data/discover-checks/final-discover.json` | 206/206 tests passed; zero skips | Includes four additional containment regressions after the earlier 202-test snapshot. |
| `data/discover-checks/first-baseline.json` | 21 tests; 18 passed; three platform failures | Two Apple Calendar tests require macOS; one test asserts POSIX `0600` permissions unavailable in this Windows observation. |
| `data/discover-checks/first-integrated.json` | Same 21 tests and exact same three failure IDs/categories/messages | Actual on-disk candidate; no new core regression. |
| `data/discover-checks/host-http-final.json` | 108/108 checks; four actual listeners closed | Real nested team request handler on ephemeral loopback ports, synthetic data and fixed dates, no publisher redirect followed. |
| `data/discover-checks/browser-session.json` and the orchestrator's browser observation record | Native Refresh, Useful, Skip, refresh-after-Skip and cached Undo; six-page navigation; desktop/narrow layout and keyboard focus | Actual integrated host using synthetic data. Bound host hash matches; listener stopped. |
| Fresh public-feed validation | 13/13 checks passed; 53 articles received, 42 eligible, five selected | BBC and Guardian source requests succeeded. Automated interactions are technical checks, not a human study. |

The actual HTTP report covers refresh, Open, Useful, Skip, Undo, repeated event IDs, source failures and recovery, date transition markers, invalid configuration, invalid request shapes, shared-state isolation and baseline-versus-candidate legacy behavior. It reports six containment denial canaries and nine denied reviewed-source bytecode-cache probes, with no other post-preflight denial. It hashes the production code and test helpers before and after execution. The guard is Python-level containment, not an operating-system sandbox.

The reviewer inspected the recorded browser observations and session metadata; the reviewer did not conduct a second browser session. The recorded 390px-wide viewport had a 375px document scroll width and no checked Discover heading, paragraph or button text overflow. Keyboard focus had a visible outline. The existing shared bookmark strip remains horizontally scrollable. An unrelated injected-wallet browser-extension error was distinguished from app-origin errors. Open redirect behavior was verified by actual HTTP without navigating to a publisher. This is targeted functional/layout evidence, not accessibility certification.

Live public-source validation and the synthetic same-server/browser checks are separate evidence. The reviewer recalculated all ten code/helper hashes bound to the HTTP report and all six code hashes bound to the live report; every value matched the current files. No raw publisher content, private profile or credential is included in this review.

Bindings inspected:

- Normalized original host SHA-256: `50c6309bf40eddf6337097656d75f7406d4dca9a94d6c7d2df39934aefcdc421`.
- Normalized candidate host SHA-256: `c2cac3a6950f8196eab9a24f33c4c7d57a1c47e845c2c979b09a245ed3eff009`.
- Actual HTTP report SHA-256: `48089d42e0dc00c1e39723ebef917fcef5fe6919d8c13210bfb5dba3f5bd1cdb`.
- Final Discover regression report SHA-256: `f068005a06e58dc14d301a18f0b77b9011e37db702ddfefbd0bc385bb3f399b6`.
- Browser session metadata SHA-256: `28694556ef63284e91782bf44ddfd3132251c5a8b49b5cdad0afe3a641ab1b8e`.
- Live-feed report SHA-256: `847b6add1429b9543497168f00a44d347824d38a33ef5d1ca7e383469aec3383`.

## Remaining limits

- Windows and synthetic fixtures cannot validate the leader's macOS calendar permissions, actual startup environment or clean `uv` reproduction.
- Controlled date transitions and automated feedback are not five actual days of participant/model comparison. Human observations remain zero in these technical checks.
- Approved Reddit access, accepted newsletter/transcript source treatment, actual scheduled operation and final team deliverables remain separate course tasks.
- This tab-only integration intentionally does not feed Discover results into Overview or the shared morning scheduler.
- The separately requested team presentation edit is outside this runtime review and requires its own scope and content checks.
