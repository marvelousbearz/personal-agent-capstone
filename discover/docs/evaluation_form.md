# Private offline A/B/C evaluation worksheet

This optional tool turns a pristine, unscored schema-v2 evaluation packet into a single English HTML form. It does not collect news, call a model, supply ratings, or complete the five-day study. Follow the [evaluation protocol](evaluation_protocol.md) and keep the [blank daily record](five_day_evaluation_record.md) for facilitator evidence that the form does not collect, such as consent references and actual model settings.

## Create and open a form

First complete the protocol's actual same-day snapshot, exact comparison prompt, real plain-model response, and `evaluation-packet` steps. Keep the original unscored packet. From the repository root, using the existing reviewed environment:

```powershell
uv run python -I -B discover/tools/render_evaluation_form.py "data/discover-study/packets/<actual-date>.json" --output "data/discover-study/packets/<actual-date>-form.html"
```

Replace `<actual-date>` with the actual packet date. The destination directory must exist; the tool refuses to overwrite a file. Inputs are limited to 8 MiB. It rejects altered hashes or frozen evidence, changed A/B/C mapping, previous ratings, replay/stale snapshots, edited packet notes, and unknown top-level fields. It reconstructs the expected unscored packet through the existing packet builder; it does not invent ratings to pass the observation validator.

Open the local HTML in a current browser with JavaScript enabled. There is no server, package installation, API key, account access, or external script. The form itself makes no network requests. Opening a source link deliberately visits that source in a new tab without a referrer. The page contains the full private packet, including profile and raw model response: keep it in ignored private storage and never upload it to the public repository.

## Participant session

1. Agree on useful English category names before scoring. Use the same consenting participant pseudonym consistently across actual dates.
2. Read Digest A, B, and C in that order. Each has the same layout with five original source links, source names, publication times, summaries, and selection reasons. Supplied bylines and known EFF/NASA attribution and usage guidance appear consistently across all three conditions. Scores and system names are not shown. The packet's fixed A/B/C mapping is used when exporting answers.
3. Choose usefulness and novelty from 1 to 5 and explain both ratings for each digest. All answers begin blank; no scale value is selected for you. The novelty labels are study operational anchors, not an additional professor-issued rubric.
4. Actively review important missing stories, including events known outside the pool. Add each miss's original URL, affected A/B/C labels, reason, and ingestion/selection classification. A facilitator can check the frozen pool to classify it. Explain the review even when no misses were found, then explicitly check the review confirmation.
5. Add each applicable category/digest usefulness rating once. Remove unused rows. Leave inapplicable categories unrated and explain missing coverage. The final report still requires category results with actual denominators; a note does not satisfy missing category evidence.
6. Retype the packet's pseudonym. Enter the actual completion timestamp with a timezone offset, or press **Use current time (UTC)** after finishing the answers. UTC is converted to the packet timezone for the date check. Normal mode requires today's local packet date and rejects a future timestamp or completion before packet creation. Do not backdate.
7. Record interruptions, unblinding, source failures, and other limitations. Explicitly confirm that the named participant supplied the answers during the actual session, then download the JSON.

There is no automatic saving or browser storage. Closing or refreshing the page loses unsaved answers. A download request does not prove the browser saved the file; check the actual download. The default filename is `observation-<date>.json`; rename it locally to distinguish participants or revisions. Keep exactly one selected completed record per participant/date in `observations/`, original packets in `packets/`, and superseded records in `archive/`.

## Validate the actual record

Move the selected genuine record to `data/discover-study/observations/` and run the existing command with the protocol's approved study arguments:

```powershell
uv run python -m discover @studyArgs evaluate data/discover-study/observations
```

Read rejected records as well as the accepted count. The HTML performs practical input checks; Python remains the final structural validator, including stricter URL rules and Unicode category-duplicate checks. A successful download alone is not an accepted observation. A validator acceptance checks internal consistency and self-attestation; it cannot authenticate a participant, prove a model call occurred, or make fewer than five actual dates satisfy five days.

The exporter changes only observation fields: completion time, explicit confirmation, ratings/reasons, missed-story assessment, categories, and notes. It preserves every frozen field and model response. Frozen JSON is emitted without a JavaScript numeric round-trip, preserving Python hash-sensitive representations such as `1.0` versus `1`.

## Technical demonstration, separate from the study

For an explicitly synthetic, structurally valid unscored fixture, add `--demo`:

```powershell
uv run python -I -B discover/tools/render_evaluation_form.py "data/discover-checks/synthetic-packet.json" --output "data/discover-checks/synthetic-form.html" --demo
```

Demo pages display **SYNTHETIC PRACTICE ONLY**. Demo downloads use a `DEMO-` prefix and force `synthetic: true` and `human_confirmed: false`, regardless of a practice confirmation. They intentionally fail prospective-study validation. Demo mode allows historical fixture dates for UI checks, while still rejecting impossible/future timestamps and completion before creation. It does not make a replayed snapshot acceptable. Never copy a demonstration export into the study observations directory or report its answers as participant ratings.

## Blinding and privacy limits

The visible page hides the system labels, but its source contains the original packet and mapping. This is presentation blinding, not encrypted concealment. A participant who inspects source/developer tools, previously saw the raw packet, or recognizes revealing content may become unblinded; record that limitation. Facilitation and genuine participation remain necessary. External-source text or model wording may itself reveal a treatment; the renderer preserves it instead of rewriting study evidence.

The tool escapes all displayed source/model text and uses a restrictive content-security policy with a hash-authorized local script. Source links use `noopener`, `noreferrer`, and a no-referrer policy. No cookies, browser storage, telemetry, fetch calls, or uploads are used. Downloads are the only persistence action in the form. Treat the downloaded JSON and HTML as private study material, and preserve the original evidence separately.
