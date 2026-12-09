# Discover integration validation

Validation date: December 9, 2026 (Singapore). This record supersedes the earlier standalone integration proposal. Raw test data stays local; [verification metadata](integration_verification.json) binds the reports and reviewed code.

## Decision

The Discover tab is implemented in the actual team server and is ready for leader review. Automated tests and the synthetic browser workflow passed. Merge readiness remains conditional on the leader's target-machine check and coordination; no merge or final course submission is claimed.

The accepted scope is the Discover tab. Overview still uses the original host news source. The shared morning brief and scheduler are unchanged. The host shell retains its existing display-name configuration read and normal CLI credential-loading behavior; Discover itself makes no model calls.

## Current evidence

| Check | Observed result | Boundary |
| --- | --- | --- |
| Guarded Discover regression | 206/206 passed; no skips | Includes profile, parser, state, UI, integration and containment tests |
| Pinned original host | 18/21 passed | Three existing Windows failures below |
| Actual integrated host | 18/21 passed | Exact same failing test IDs, categories and final messages; no new failure |
| Real team HTTP server | 108/108 checks passed | Actual on-disk host, real ephemeral loopback sockets, synthetic feeds and state; four listeners closed |
| Fresh public feeds | 13/13 checks passed | BBC and Guardian returned 53 articles; 42 eligible; five selected; automated feedback, not human evaluation |
| Browser | Native Refresh, Useful, Skip, refresh-after-Skip and cached Undo passed | Synthetic actual-host profile, six page-navigation checks, desktop and 390px layout, keyboard focus; listener closed |
| Historical captured-corpus replay | 87/87 assertions, 54 original articles | Earlier fixed-corpus replay; not rerun or presented as five real user days |

The live-feed collection was observed at 2026-12-09T11:27:55Z (19:27 Singapore). Live collection and synthetic same-server HTTP verification are separate checks. The browser did not follow an external publisher link; Open persistence and redirect validation were tested through actual HTTP without following the redirect.

At 390px viewport width, the document scroll width was 375px and no checked Discover heading, paragraph or button had horizontal text overflow. Native keyboard focus had a visible solid outline. The existing host bookmark strip remains horizontally scrollable on a narrow screen. A browser extension emitted an unrelated injected-wallet error; no app-origin JavaScript error was observed. This is not a full accessibility certification.

## Failures found and corrected

1. An ordinary `render(brief, page="/discover")` call initially lacked the new private view field. The Discover branch now obtains a read-only view when the field is absent, preserving the existing signature and direct-call contract. A regression verifies that it creates no data directory and invokes no shared database or brief builder.
2. Unicode publisher paths could fail HTTP Location header encoding. Redirects are validated and encoded as ASCII URIs before any response headers are sent. Tests cover Unicode, existing percent escapes and rejected header-injection characters.
3. An older adapter test still expected a new renderer keyword argument. Its assertion now verifies the private brief field and the unchanged `page` keyword contract. The original ownership and no-storage assertions remain.

The existing host failures are:

- `test_apple_calendar_utc_event_appears_on_local_day`: Apple Calendar requires macOS.
- `test_calendar_sync_replaces_only_requested_month`: Apple Calendar requires macOS.
- `test_qq_sync_reads_without_marking_mail_and_saves_code_locally`: Windows mode `0666` differs from the POSIX `0600` expectation.

These tests were retained and executed. They are not counted as passing or silently skipped.

## Reproduction and isolation

From an existing reviewed Python environment, run:

```text
python -I -B discover/tools/run_checks.py --suite discover --report data/discover-checks/discover.json
python -I -B discover/tools/run_checks.py --suite baseline --report data/discover-checks/baseline.json
python -I -B discover/tools/run_checks.py --suite integrated --report data/discover-checks/integrated.json
python -I -B discover/tools/integration_http_check.py --report data/discover-checks/http.json
git apply --reverse --check discover/integration.patch
```

The patch is already applied; do not apply it again. The generator reconstructs and hashes the protected host baseline, then reproduces the exact narrow change. The normal test runner denies sockets; the separate HTTP runner allows only its registered ephemeral loopback server. Both redirect host paths and SQLite to disposable profiles. Six denial canaries verify containment. Explicitly denied source-bytecode cache reads fall back to reviewed source. These are Python-level restrictions, not an OS sandbox.

No package installation, paid API call, actual credential read, production mailbox/calendar operation, or real participant evaluation was part of these checks. The synthetic host is imported and served directly; this does not validate the production CLI's credential-loading path on the leader's machine.

## Remaining gates

- Leader: run the integrated app on the actual demonstration machine and check normal startup, permissions and the complete team flow. Windows tests cannot establish macOS Apple Calendar behavior.
- Team: coordinate any merge and the required group notice. This work publishes reviewable branches and updates a draft PR; it does not merge main.
- Evaluation: obtain permitted Reddit access or an explicit course scope decision, confirm imported-material treatment, and collect actual prospective participant/model comparisons across at least five dates. Actual participant observations remain zero.
- Delivery: integrate the Discover contribution into the shared presentation and required final team files. Presentation upload, main merge and official submission are distinct actions.

The presentation/backup-video deadline is December 10 at 17:00; final project submission is December 13 at 23:59. Final team identity, group-numbered filenames, GitHub/demo links and the team backup video require leader confirmation.
