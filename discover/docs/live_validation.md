# Live news validation — December 9, 2026

## Result

The real public-news collection, recommendation and feedback path passes with the updated Discover component. This is technical validation with automated interactions, not a participant study or evidence of recommendation usefulness.

The final observed run at **01:06:33–01:06:35 Asia/Singapore** used the actual production HTTPS fetcher, without a mocked payload. Both default sources were available. All **13 functional checks** passed. The complete independent regression suite passed **145/145**, with no skipped tests.

| Source | Observed response | Parsed items | Eligible final candidates |
| --- | --- | --- | --- |
| BBC Technology | HTTP 200 | 21 | 17 |
| The Guardian Technology | Same-host HTTP 302, then 200 | 31 | 24 |
| Total | Both available | 52 | 41 |

Eleven items older than 14 days were excluded, and five stories were selected. Actual publication and retrieval times were retained. There was no invented padding or backdating.

An earlier four-source probe received 67 items and retained 44 eligible candidates. The original Reddit Machine Learning URL returned **HTTP 404** in this environment. The configured YouTube feed returned 15 video-metadata entries; three were recent enough. YouTube metadata was not represented as a transcript.

At this historical milestone, the default sources were changed to the two verified news feeds; `sources.optional.json` then held the Reddit/YouTube examples and `sources.live-check.json` held the four-source probe. That configuration was superseded: the current optional file contains YouTube metadata only, `sources.retired.json` retains the negative Reddit example, and the current live-check preset has the two default feeds plus YouTube metadata. The observed runs and counts above retain their original scope. Availability is an observation at that time and location, not a future guarantee. The Guardian documents its section feeds in its [official RSS guidance](https://www.theguardian.com/help/feeds).

## Actual end-to-end checks

- Collected source XML, normalized dated articles, ranked the eligible pool, and displayed the top five with source evidence.
- Repeated cached reads left database bytes unchanged.
- Open returned the saved canonical article URL.
- Useful changed the frozen profile version and raised the tested article's score from **32.979212 to 36.979212** under the configured AI/technology/research profile. This measures algorithm behavior, not a human rating.
- Skip hid the story immediately and excluded it from a new digest.
- Undo after regeneration restored the story on the next view, without another generation call or network request.
- Earlier snapshots remained unchanged; state survived a new service instance.
- Raw capture lengths and SHA-256 values matched the retained files.
- Automated test lineage remained marked `replay=true` and `study_eligible=false`; no real human observations were created.

Native Chrome separately verified **Skip (four stories) -> Refresh (five other stories) -> Undo (the requested story restored immediately)**. Useful showed its pressed state after redirect. Open navigated to the expected BBC article and its matching page title. This was one explicit article-opening check; ingestion itself still fetches only feed endpoints. Browser requests are outside the Python network guard.

## Corrections made

| Problem | Correction | Boundary |
| --- | --- | --- |
| Original default feed returned 404; the other default supplied video metadata | Adopted working BBC/Guardian news defaults and preserved original sources as optional examples | No change to the team's shared config |
| HTTP failures hid the actual status | Fixed English diagnostics now distinguish 403, 404, 429 and other status groups | No server reason phrase, response body or credential reflection |
| BBC RSS tracker URLs could receive a different ID from the plain article URL | Remove observed RSS-valued at_campaign/at_medium fields only on BBC domains | Other hosts and non-RSS values remain intact |
| Skip -> refresh -> Undo did not immediately restore the story | Append an atomic cached restoration revision, preserving the old snapshots and source dates | No source fetch; stale/source-failure warnings retained |
| Global --interests swallowed the subcommand | Use one comma-separated, bounded argument | Existing constructor API unchanged; GUI settings are not added |
| Repeated preview refreshes could overwrite raw capture evidence | Content-addressed immutable XML captures and continuous metadata journals | Raw data remains ignored and excluded from releases |

A cached Undo revision may explicitly restore a still-eligible item below the normal top-five cutoff; its reason says so. It is marked `retained=true` and cannot become a prospective study packet. Missing or expired candidates are not forcibly reintroduced.

BBC URL-derived IDs can change when old tracking parameters are removed. All post-change live runs used fresh disposable databases. No migration of pre-existing participant feedback or study snapshots is claimed.

## Reproduce

From the repository root using the existing reviewed Python environment:

```text
uv run python -m discover --interests "AI,technology,research" refresh
uv run python -m discover --interests "AI,technology,research" serve
```

These commands use the normal personal profile. For a separate automated technical check, use:

```text
python -I -B discover/tools/live_check.py --sources discover/sources.example.json
python -I -B discover/tools/live_check.py --sources discover/sources.example.json --serve
```

The second command keeps a loopback preview running. It uses a fresh ignored test profile, never the personal-study database. The helper marks its snapshots ineligible for prospective evaluation even though source content and dates are real.

Local raw evidence:
- First four-source probe: `data/discover-live-checks/live-pj9si4gc/live_report.json`.
- Native-browser run: `data/discover-live-checks/live-c2xhmvpm/live_report.json` and `browser_state_check.json`.
- Final hashed-code run: `data/discover-live-checks/live-y5drc_8g/live_report.json`, `network_events.jsonl`, and `captures.jsonl`.
- Independent regression: `data/discover-checks/independent_live_phase_regression.json`.

The browser-run process was stopped through Windows console control before its final preview report could be written. Its original captures were immutable, and the stored feedback/source state was inspected read-only afterward. The final helper now flushes each network/capture metadata event as it occurs; it does not depend on graceful shutdown to preserve that evidence.

A portable content-free summary is in [live_validation.json](live_validation.json). Full publisher feed bodies, database files and participant material are not in the release.

## Execution scope

The current user explicitly requested live public-news validation. The controlled run permitted only selected HTTPS feed hosts, validated public addresses on port 443 and the chosen loopback preview. Proxy credentials, API keys and private account data were not used. Environment credentials were cleared, reads were limited to Discover/runtime/test files, writes stayed in a disposable profile, and four denial canaries passed. These are Python audit controls, not an OS sandbox or complete host-wide packet capture.

No software was installed or updated. Existing OpenSSL 3.5.9 was assessed against the known later fixes for this specific verified TCP/TLS client path; that assessment is not a claim that the runtime or host is fully patched. The existing wider security-audit limitations remain. Relevant primary references: [OpenSSL 3.5 release notes](https://openssl-library.org/news/openssl-3.5-notes/), [November 10 advisory](https://openssl-library.org/news/secadv/20261110.txt), [November 17 advisory](https://openssl-library.org/news/secadv/20261117.txt), [November 24 advisory](https://openssl-library.org/news/secadv/20261124.txt), [December 1 advisory](https://openssl-library.org/news/secadv/20261201.txt).

All 12 original team files remain unchanged. The leader integration patch still applies cleanly and remains unapplied. The in-memory host regression has the same three pre-existing Windows failures and no additional failure. No push, merge, external message, paid API call or operating-system scheduling change occurred.

## Hoon's remaining work

| Priority | Remaining task | Evidence needed |
| --- | --- | --- |
| Required | Recruit one consenting participant and fix their actual interests/source scope | Consent, pseudonym, chosen profile and sources |
| Required | Complete at least five genuine daily top-five vs generic comparisons; include the spec's plain-model baseline and important misses | Actual dated packets, original model responses, ratings/reasons, denominators, missed stories |
| Required | Complete the remaining source types named by Track 1 B | A valid official Reddit source or documented limitation; permitted real newsletter and actual YouTube transcript import checks. Video metadata alone is insufficient |
| Required | Coordinate the unapplied patch with the leader and validate the whole app on the demonstration machine | Integrated smoke test; protected pages unchanged |
| Required | Validate the morning process and a real date transition in the team environment | Scheduled execution, restart behavior and an actual prior-day comparison |
| Required | Complete Hoon's presentation, evaluation, failure-analysis and contribution sections | Actual results and source evidence; distinguish development failures from user-study failures |
| Optional usability improvement | Add GUI interest editing and persisted user settings | Currently interests are CLI/constructor configuration; the host adapter uses its defaults |

The module description on Tracks v2 p. 2 names RSS, Reddit, newsletters and YouTube transcripts. This live run verifies RSS and the configured video metadata feed; it does not certify the complete multi-source requirement.

Starting real ratings on December 9 permits five dates only on December 9–13. The December 10 slides and December 11 presentation must show the actual interim count. Do not reuse automated test profiles as study data or backfill dates. The presentation deadline does not remove the final five-day evaluation requirement.
