# Independent input and date review

Reviewed December 9, 2026, Asia/Singapore. This is a bounded engineering acceptance of the Discover follow-up, not a course-completion claim or a predicted grade. Earlier independent and live-validation reviews remain separate historical records.

## Decision

Accepted for controlled handoff at the hashes below. No unresolved P0, P1 or P2 finding was identified within this change review after the correction described below. The independent guarded Discover run passed **162/162 tests**, with no skips, errors or failures. This includes 30 independent acceptance methods, three added in this follow-up.

The in-memory integration run passed 18 of 21 original tests. Its two macOS-only Calendar errors and Windows POSIX-mode assertion failure exactly match the recorded original baseline. It is not an all-green integration result. All 12 original team files still match the initial audited SHA-256 manifest, including `personal_agent.py`, original tests, dependency files and evaluation templates. No team-file edit or integration-patch application was needed for these checks.

Local evidence:

- `data/discover-checks/input_date_independent_final.json`
- `data/discover-checks/input_date_integrated_final.json`
- `data/discover-checks/baseline_tests.json`
- `data/discover-input-checks/input-cpeb4l6b/collection.json`
- `data/discover-input-checks/input-cpeb4l6b/validation-o7zd1lzu/validation.json`

## Review inventory and ownership

Reviewed the changed production paths in `ingestion.py` and `service.py`, the complete `tools/source_input_check.py` helper, relevant CLI/UI call sites, the ingestion and service regression additions, and the independent test file. Reviewed the ingestion and input-validation documentation, actual collection/validation reports and journals, raw-capture integrity, selected publisher metadata and video/caption linkage. The review did not treat every downloaded page as a newly authored project requirement.

Reviewer edits are restricted to `tests/test_independent_review.py` and this report. Production fixes were made by the assigned owners. The reviewer did not collect another network sample, install dependencies, access actual credentials, call a paid API, modify teammate code or commit changes.

## Finding and correction

**P2, closed: frozen ranking explanations used unanchored relative ages.** `_ranking_fields` saves a reason such as "Published 0.0 hours ago." Both a same-day read eight hours later and a stale read two days later previously displayed that text as though it were current. Correcting the comparison heading alone did not correct this explanation.

`get_discover_view` now prefixes each displayed reason with the original aware `generated_at` timestamp. The stored reason, score, publication/retrieval times and evidence remain unchanged. The independent regression checks the same-day and two-day cases, saved snapshot equality and unchanged database bytes. It passes. The prefix is constructed on a fresh item copy, so repeated reads do not accumulate prefixes.

The owner-provided date fixes also withstand review: stale comparisons use explicit saved dates; the host novelty flag requires a current ready digest; and previous-day comparison selection excludes both cached Undo revisions and retained revisions. An Undo after midnight restores saved reading without changing which ordinary digest supplies the next day's comparison. Missing days retain an explicit prior-date comparison.

## Input acceptance

WebVTT uses the existing explicit transcript import interface. The parser removes caption structures while retaining spoken text, including numbers. BOM and CRLF input, cue identifiers/settings, comments, styling/region blocks and inline timing tags are covered. Malformed reserved WebVTT input cannot silently fall back to ordinary prose. Empty speech and the existing byte/excerpt bounds remain enforced. This is a supported subset, not a claim of full WebVTT conformance.

An independent regression changes caption timing, identifiers, formatting and comments while preserving speech. The article identity and speech hash remain stable; retrieval timestamps and the corresponding provenance correctly change. An initial reviewer assertion mistakenly required identical retrieval provenance. That test assertion was corrected; it was not a production defect or a passed run.

A second independent source regression follows explicit historical newsletter and unknown-date transcript imports with the production refresh path using a synthetic healthy feed and a retired Reddit feed. Only the healthy source reaches the injected transport, the refresh is partial, imported records remain intact, and date exclusions remain truthful. This is a synthetic failure-isolation test, not additional live-source evidence.

Reddit's administrator announcement explicitly gives November 13, 2026 as the RSS retirement date. The current guard rejects matching Reddit RSS URLs before transport and also checks redirect destinations; other hosts and local Atom parsing remain supported. No live Reddit success or approved API access is claimed. [Reddit administrator announcement](https://www.reddit.com/r/modnews/comments/1wubgvt/continuing_our_infrastructure_updates_whats/)

## Actual evidence and time boundaries

The final root-collected sample ran at **01:42:07–01:42:09 Singapore on December 9**; offline validation finished at 01:42:15. The six publisher requests succeeded. All six raw SHA-256 hashes and byte counts independently match the collection. All six capture-journal records and all 35 network-journal events exactly match `collection.json`. Its SHA-256 is `d1cd4e0db511e136a1ca3959cd380600c78d3ad64efb6fa153c69499deae5e8f`, which is also the validation report's collection binding.

| Capture | Bytes | SHA-256 |
| --- | ---: | --- |
| EFF issue | 104080 | `18dd3a21d011d7e10362cddf10d195f9df20e730e4627893d86f72b21f9ef247` |
| EFF copyright page | 34538 | `35f085d9f0e11a4d7e4a76fa7fd7fd5a8eead021cce40ab42df461c72e07e0ea` |
| MIT lecture page | 80732 | `80367c375d46eea2be6f776776a845db4da2e8a8d490e8fe23c267e12c809ecf` |
| MIT English VTT | 61681 | `7a632edda7e55190738414605cec04f6d274e0356df016983e7aa1add7939cb8` |
| BBC feed | 15597 | `bb85eb2f54ab61a122c7f0bd376642c4de01dd72e2046c7f25335ac36b6f3482` |
| Guardian feed | 110152 | `11371275e7ccbcc1688359d59f555ae6e6826626be24e51836de370b8eed1382` |

The [EFF archive](https://www.eff.org/effector/38/20) supplies the exact metadata `article:published_time = 2026-11-11T10:23:22-08:00`. The normalized imported time is the same instant, `2026-11-11T18:23:22+00:00`. The helper extracts only the issue-body container, normalizes whitespace and imports that text twice through the production CLI. The extracted-body hash independently matches `447d25343a173d180366036a23ca00e2805005a4cbb8d62994eaf34d0e8e5428`. This proves handling of a real public newsletter archive, not receipt of email or an actual EML attachment.

The [MIT lecture page](https://ocw.mit.edu/courses/6-034-artificial-intelligence-fall-2010/resources/lecture-1-introduction-and-scope/) explicitly associates the supplied English VTT with YouTube video `TjZBTDzGeGg`. The raw VTT is passed unmodified to the production CLI twice. The course year does not establish an exact video publication timestamp; the imported timestamp remains `None`. The captured publisher/license pages record the respective attribution/license notices. Raw publisher material remains in ignored local data.

The final actual-input validation passed **21/21 checks**. Production CLI RSS imports and subsequent `refresh_sources` calls use captured real BBC/Guardian payloads with their original retrieval times. This refresh phase makes **zero new network requests**. It preserves both imported records and provenance. There are 41 eligible candidates and five selected stories; 12 records are excluded as older than 14 days, including the EFF issue, and one transcript is excluded for unknown publication time.

The same actual source material is then exercised with an injected application clock across Singapore December 9 at 23:59:59, December 10 at 00:00:00, and a gap to December 12. Original source dates remain unchanged. Immutable snapshots, stale presentation, ordinary prior-day selection and restart persistence pass. These are controlled-clock replays, not an observed real wall-clock rollover. Every resulting snapshot has sticky replay lineage and is ineligible for a participant study. Human observations and paid API calls are both zero.

Earlier `input-lcfiaehq` runs are retained as preparation history. Their raw integrity passed, but collection occurred while source implementation was changing. Final acceptance binds to the frozen `input-cpeb4l6b` run instead. The helper now captures source hashes before importing production code and checks them again after collection.

## Helper containment and code binding

The reviewed helper uses fixed publisher URLs, allowlisted DNS hosts, validated public destination addresses and HTTPS port 443. Requests are restricted to GET; listeners, other networking paths and external execution are denied. Credentials are cleared. Reads are limited to the Discover source, existing runtime and isolated profile; writes and mutations stay in that profile. Capture files use exclusive content-addressed creation. Validation rejects missing/duplicate inputs, incorrect fixed URLs, paths escaping the profile, excessive sizes and mismatched hashes before imports. Four denial canaries pass.

This is a Python audit guard around reviewed code, not an operating-system sandbox or a comprehensive security certification. Hashes demonstrate local consistency, not independent authentication of publisher history or human behavior. Existing runtime/host audit limitations remain applicable.

Both final collection hashes and all five validation hashes match the reviewed files:

| File under `discover/` | SHA-256 |
| --- | --- |
| `ingestion.py` | `ed4f46fd62fd6b4839606145f68d46b1f49a998eb6ec88149f7db8f833c2abee` |
| `service.py` | `21ce506b9d367fea15196e6968fde133ef0af1017c3ad004b2d5b4f1aa91215c` |
| `__main__.py` | `b53854a3e1da652a2743affe27df82ca7631d68187ce70285f4d32f34a14930b` |
| `ui.py` | `ed1669cf7ec45dde3f528def999e475486accaccfefbfeee819bca10310d22bc` |
| `tools/source_input_check.py` | `8b4c6d0180c9cdaf6b5cb89509012666eb73ed19dbddde147ca65a7202d9a320` |

## Remaining external acceptance

Course completion still depends on the treatment of unavailable Reddit access, current permitted newsletter/transcript inputs with verified publication times if they must appear in today's recommendations, a real consenting participant and five prospective daily comparisons, plain-model baseline and important-miss evidence, and final presentation/report deliverables. Operational acceptance still requires leader integration and observation on the demonstration machine across a real date boundary. These remain explicit dependencies, not defects erased by the engineering test count.
