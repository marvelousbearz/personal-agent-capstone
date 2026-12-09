# Actual input and date-boundary validation

Date: December 9, 2026, Asia/Singapore. Baseline release: `88ba57bc00de5cd02d18ac2da107161fe5953d9a`.

> **Current collection hold:** This is a historical validation record. Following the [source-access decision](source_access_decision.md), both historical collectors reject `collect` before profile creation or network access. Do not run the collection command below to fetch new inputs. `validate` remains available for existing captured profiles. For current permitted feed checks, use `python -I -B discover/tools/live_check.py --sources discover/sources.example.json` with the [current source list](../sources.example.json). The recorded results and captures below are preserved unchanged.

## Result and evidence boundary

The follow-up verifies actual public newsletter and YouTube-associated transcript input through the production CLI, alongside real RSS evidence. It also corrects two prior-day comparison defects and validates local-date boundaries with an injected application clock. It does not claim an observed wall-clock rollover, a working Reddit connection, or participant evaluation.

The restricted production HTTPS transport retrieved all six fixed public resources successfully: the EFF issue and license, the MIT lecture page and its English VTT, BBC Technology RSS and Guardian Technology RSS. Raw publisher files stay in ignored local data and are excluded from releases. Each raw capture has a retrieval time, byte count and SHA-256. Validation makes no network requests, uses a fresh technical database, and permanently marks its lineage as replay.

Final validation passed **21/21 actual-input and controlled-clock checks**. The independent Discover regression passed **162/162**, with no failures, errors or skips. The in-memory host integration still has exactly the three known Windows platform failures (18/21 pass); no new host failure was introduced. All 12 original team files retain their original checkout hashes. See the [portable evidence summary](input_date_validation.json) and [independent review](reviews/input_date_review.md).

## Real source coverage

| Input | Actual evidence | Import result and current eligibility |
| --- | --- | --- |
| Newsletter | [EFFector Volume 38, Issue 20](https://www.eff.org/effector/38/20), 104,080-byte official archive | Official issue body extracted as UTF-8 text, then imported twice through the CLI without duplicate stories. Publisher metadata gives `2026-11-11T10:23:22-08:00`; the historical issue is correctly excluded as older than 14 days. This is a real public newsletter archive, not a received email or EML test. |
| YouTube transcript | [MIT OCW Lecture 1](https://ocw.mit.edu/courses/6-034-artificial-intelligence-fall-2010/resources/lecture-1-introduction-and-scope/) explicitly links video `TjZBTDzGeGg` and its English VTT; 61,681-byte original VTT | Unmodified VTT supplied directly to the production CLI twice. Transcript speech is retained without cue timestamps or header text. No authoritative full video publication timestamp was verified; it remains unknown and is correctly excluded from current recommendations. |
| RSS | Actual BBC and Guardian captures | Parsed through the feed import CLI; still supplies five eligible recommendations while keeping the two imported records and their provenance. |
| Reddit | [Administrator RSS retirement announcement](https://www.reddit.com/r/modnews/comments/1xuj8jp/mod_monthly_your_november_2026_newsletter_is_here/) | RSS support ended November 13, 2026. No approved API access is available or confirmed. This requirement remains unmet; no working source is claimed. |

EFF original material is covered by its [CC BY policy](https://www.eff.org/copyright), subject to stated exceptions. The MIT lecture page declares [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/); attribution: Patrick H. Winston, MIT OpenCourseWare, 6.034 Artificial Intelligence, Fall 2010, Lecture 1. The private validation record identifies raw files and transformations. It does not invent email headers, a publication time for the video, or newly published content.

Reddit's [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy) requires explicit API approval. No unofficial proxy, undocumented endpoint, account rotation or moderation-only workaround is used. Public Reddit RSS URLs now return a fixed retirement diagnostic before networking, including when encountered in redirects. Local Reddit-shaped Atom parsing remains supported for tests and permitted supplied data. The retired source is removed from working example lists and retained only in `sources.retired.json` for negative diagnostics.

## Corrections and compatibility

- `import_transcript` keeps its existing interface and accepts plain text or recognized WebVTT. It strips structural headers, cue identifiers/times/settings, NOTE/STYLE/REGION blocks and inline timing tags while preserving spoken numbers and speech. Malformed or speech-empty VTT is rejected, and the existing size/excerpt limits remain.
- Stale service views name the saved digest date and actual comparison date. The host adapter's `new_since_yesterday` requires a current, ready view.
- Independent review also found that frozen reasons such as "Published 0.0 hours ago" became misleading on later same-day or stale reads. Displayed reasons now explicitly name their original timezone-aware generation timestamp. Stored reasons, scores and evidence remain unchanged.
- Previous-day selection excludes cached Undo and retained revisions. An Undo after midnight can restore saved reading without becoming yesterday's ordinary digest. Existing stored snapshots remain immutable; there is no schema migration.
- "New to this digest" retains the previous selected-top-five comparison semantics. It is not a claim that an article is newly published or absent from yesterday's entire candidate pool.

## Controlled-clock verification

The actual-input run checks raw-capture integrity, publisher/video association, licenses, VTT speech, CLI imports, duplicate identity, source provenance, truthful exclusions, five RSS recommendations, read-only midnight behavior, next-day comparison, missing-day labels, snapshot immutability, restart persistence and replay separation.

The application clock crosses Singapore `23:59:59 -> 00:00:00` using already collected real source material. Original publication and retrieval timestamps stay unchanged. A later two-day gap must say "previous available" rather than "yesterday." No operating-system clock is changed.

Independent synthetic regression scenarios additionally exercise `Skip -> regenerate -> midnight -> Undo -> next digest`, ordinary versus cached/retained baseline selection, actual content-hash changes in explicitly fabricated fixtures, and `07:29 -> 07:30`, repeated invocation, restart, next-day scheduling and failed-run retry. These fixtures are not claims that a publisher actually changed an article or that the machine ran across real dates.

Final actual evidence is under `data/discover-input-checks/input-cpeb4l6b/`: immutable `collection.json`, raw captures and `captures.jsonl`, plus `validation-o7zd1lzu/validation.json`. Collection checks that its code hashes are unchanged from start to finish. All final collection/validation module and helper hashes match the released implementation. The earlier `input-lcfiaehq` development capture is preserved as history; its initial helper stopped when it discovered authoritative newsletter publication metadata. That metadata was verified and used, rather than ignored or invented. Earlier attempts are not counted as final passes.

Reproduction with the existing reviewed Python runtime:

```text
python -I -B discover/tools/source_input_check.py collect
python -I -B discover/tools/source_input_check.py validate --profile data/discover-input-checks/<printed-profile>
python -I -B discover/tools/run_checks.py --suite discover --report data/discover-checks/input-date-regression.json
```

The first command performs explicitly selected public GET requests; the second uses only verified captured files and creates another disposable database. Four denial canaries check the Python guard, which is not an OS sandbox. Credentials are cleared, hosts and validated public addresses are restricted, no listener or subprocess is allowed, and writes stay in the selected profile. No new package or paid API is needed. Existing runtime and host security-audit limitations still apply.

## Remaining dependencies

1. Reddit access approval or an instructor-approved handling of the retired requirement. A working generic RSS source is not evidence of Reddit support.
2. Actual next-local-date observation, daily operation on the demonstration machine, and leader integration of the still-unapplied patch.
3. A consenting participant, actual chosen interests and sources, at least five real daily comparisons, plain-model baseline and important-misses assessment.
4. Current permitted newsletter/transcript material with verified publication times if these input types must appear in today's top five. This run validates historical real input and truthful exclusion, not freshness for every input type.
5. Presentation, failure analysis and contribution evidence using actual measured counts.

Prepared coordination note, not sent: "Reddit retired RSS on November 13, 2026, and our team has no confirmed approved API access. Discover now documents this external gap and preserves working BBC/Guardian RSS, real newsletter input, and licensed YouTube-associated transcript input. Please confirm the appropriate course treatment of the retired Reddit requirement. No claim of live Reddit support is made."
