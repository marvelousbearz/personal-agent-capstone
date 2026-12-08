# Discover prospective evaluation protocol

This protocol collects real daily evidence for one participant. Unit-test fixtures and replayed content are development evidence only. They must never be copied into a human-study record or reported as measured user satisfaction.

## Required comparison and timing

On each actual local date, the same participant reviews three five-item digests from the same frozen eligible candidate pool and user context:

1. Discover's stored personalized result.
2. The generic baseline: newest publication time first, with ascending story ID as the explicit tie-breaker.
3. A plain ChatGPT or Claude response to the exact exported comparison prompt, without browsing or tools.

Record usefulness and novelty from 1 to 5, a written explanation for each digest, important missed stories, and category-level usefulness where applicable. Five repeated records on one date do not count as five days. Five people on one date also do not satisfy five days for one user. Fewer than five eligible items cannot form a complete daily comparison packet; record the shortage as a limitation rather than fabricating extra items.

The working schedule uses Asia/Singapore. Presentation materials are due December 10, 2026 at 17:00, the presentation is December 11 at 18:30, and final submission is December 13 at 23:59. These are the course schedule used by this project; confirm the official announcement's applicable timezone because the original PDF does not explicitly state one.

If real collection starts on December 9, the earliest five local observation dates are December 9 through December 13 inclusive. Five days cannot be completed for the December 10 material deadline. Present the actual partial count and planned remaining observations. If a day is missed, report the shortfall. Do not backdate records, rate historical archives as if used on those days, or claim future observations.

## Freeze the implementation and evidence

Use a reviewed release commit that actually contains the Discover implementation. Record the full 40-character Git SHA. A baseline commit that does not contain the tested code is insufficient. If development changes continue, create a new reviewed version and disclose the change; do not mix versions without showing them in results.

Keep development inputs, synthetic fixtures and prospective study data separate. Do not tune on the scored study set and then present the same observations as untouched validation. If feedback-driven personalization changes the user profile, its version and full context are captured in each snapshot. If the implementation is changed after inspecting failures, disclose that use and collect new held-out evidence.

Snapshots are append-only. A new refresh or feedback event must not overwrite the snapshot already selected for a comparison. Preserve the input snapshot export, the prompt, the actual raw model response and the completed observation together. Store private study material under ignored `data/`, not in the public repository.

## Daily commands

Run these commands from the repository root using the existing reviewed Python environment. The examples below use PowerShell. The default data directory stores only the isolated `discover.sqlite3` database for this component; it does not read the team's API key, mailbox or calendar.

Refresh explicitly from the configured public feeds, then freeze the latest snapshot. Run this on the actual observation date, without `--as-of`:

```powershell
$studyDate = (Get-Date).ToUniversalTime().AddHours(8).ToString('yyyy-MM-dd')
$releaseCommit = (git rev-parse HEAD).Trim()
uv run python -m discover refresh
uv run python -m discover snapshot --code-commit $releaseCommit --output "data/discover-study/snapshots/$studyDate.json"
$snapshot = Get-Content -LiteralPath "data/discover-study/snapshots/$studyDate.json" -Raw | ConvertFrom-Json
$prompt = (uv run python -m discover comparison-prompt --id $snapshot.snapshot_id) -join "`n"
[IO.File]::WriteAllText((Join-Path (Get-Location) "data/discover-study/snapshots/$studyDate-prompt.txt"), $prompt, [Text.UTF8Encoding]::new($false))
```

The snapshot command refuses to overwrite an existing output file. If an export must be repeated, use a new revision filename and retain the old evidence. Reuse the same snapshot ID for the prompt and packet; do not generate a newer digest between them and accidentally select that instead.

Send the exported prompt unchanged to the chosen plain model. Use the same model/configuration each day where possible and record changes. Do not send private account credentials. The comparison prompt contains supplied public-source evidence and the participant's profile; obtain consent for that profile context before pasting it into an external service.

The model must return a JSON object with exactly five items. Each item needs its exact source `id`, its own English `summary`, and its own `reason`. Additional source fields are permitted only when they exactly match the frozen evidence. Unknown IDs or changed titles, URLs or excerpts are rejected.

Create `data/discover-study/snapshots/<actual-date>-model.json` from the actual response, with these fields:

| Field | Required value |
| --- | --- |
| `items` | The actual response's five-item array |
| `model` | Actual model name/version or the model label available in the comparison interface |
| `prompt` | Exact exported prompt string, with its internal newline preserved |
| `raw_output` | Exact successful JSON response as a string |
| `generated_at` | The actual response-completion/receipt time as an ISO datetime with timezone |

The raw response must be a JSON object containing `items`. A different prompt, edited source facts or an array that disagrees with the raw response will fail validation. Record failed or non-JSON attempts in the failure log rather than silently presenting a rewritten answer as the raw model output. Packet creation itself makes no model call.

Create the unscored packet after the actual model response:

```powershell
uv run python -m discover evaluation-packet "data/discover-study/snapshots/$studyDate.json" "data/discover-study/snapshots/$studyDate-model.json" --participant participant-01 --output "data/discover-study/observations/$studyDate.json"
```

`participant-01` must consistently refer to the same consenting person. Use another pseudonym for a different person. The packet begins with missing ratings and `human_confirmed: false`; it is not a completed observation.

Have a facilitator present the three digests in the packet's `presentation_order`, labelled A/B/C using `blind_labels`. Show each item's source title/link, summary and reason with consistent formatting. Hide system names, scores, treatment metadata and the label mapping while the participant rates them. The packet's raw JSON contains the mapping, so directly showing that JSON to the participant is not a blind comparison. Record any unblinded presentation as a study limitation.

Only the actual participant supplies the ratings and explanations. The facilitator maps those answers back to the correct system keys and records:

- `observed_at`: actual completion time on the same Singapore local date as the packet.
- `human_confirmed: true`: only after that person actually participated.
- `ratings`: usefulness, novelty and the participant's written reason for each of `discover`, `generic`, `plain_model`.
- `misses_reviewed: true`: only after actively assessing important omitted stories.
- `important_misses`: each omitted story's original URL, `stage` (`ingestion` or `selection`) and a specific reason; an empty list is valid only after that assessment.
- `category_ratings`: optional objects with a known `system`, an English category string and numeric `usefulness` from 1 to 5. Rate each category/system pair only once per observation; duplicate pairs are rejected so they cannot inflate denominators.
- `notes`: context, disruptions, source failures and any limitations observed that day.

Keep `synthetic` and `retrospective` false only for genuine prospective observations. Do not alter frozen snapshots, candidate evidence, system outputs or model metadata to make a record pass.

Validate and summarize the completed observation directory:

```powershell
uv run python -m discover evaluate data/discover-study/observations
```

This reports rejected records, valid counts per participant, means and paired daily differences. An empty valid set reports unavailable results, not zero performance. Future observations are rejected against the actual current time by default. Tests may supply a fixed cutoff explicitly, but that does not authorize future or backdated human-study evidence.

## Version 2 packet integrity

The packet preserves these groups:

| Group | Fields and checks |
| --- | --- |
| Identity and versions | `schema_version: 2`, participant, date, timezone, snapshot ID, algorithm version, profile version, full code commit and snapshot generation time |
| Frozen evidence | Complete `frozen_snapshot`, its SHA-256 `frozen_snapshot_hash`, and `candidate_evidence_hash` over canonical evidence indexed by story ID |
| Consistent mirrors | Packet profile, candidates, source status, dates and versions must agree with the frozen snapshot |
| Paired outputs | Five unique eligible IDs per system; title, URL, source, publication/fetch times, excerpt, hash, kind and provenance remain bound to candidate evidence |
| Baselines | Generic selection/order equals publication time descending then story ID ascending; plain-model prompt and raw JSON agree with the displayed output |
| Observation | Actual same-day creation/observation, ratings, written reasons, missed-story assessment and explicit human confirmation |

Hashes use canonical finite JSON, sorted object keys and compact separators. A changed internal field is rejected unless all related evidence is changed consistently. **A hash is not a signature or independent proof of authenticity.** Someone able to fabricate an entire packet and recompute hashes can fabricate a structurally consistent record. Preserve the original exports, version history, source captures and actual participant evidence for review. The validator checks consistency and self-attestation; it cannot authenticate a human or prove a model service produced the claimed response.

## Fair prompt and reporting

Candidate and prior-digest entries are placed in neutral ascending story-ID order. The prompt includes source evidence and the same user profile, reference time and available prior-digest context. It omits per-item Discover score, recommendation reason, change label, feedback label, topic labels and generated summary. The model must make its own selection and explanation from that evidence.

Report the actual number of observations, per-system and per-category denominators, daily paired differences, source coverage, missed stories and versions. Retain at least ten individually analysed actual failure cases for the overall project evaluation; Discover contributes observed ingestion, ranking, deduplication, state and presentation failures. Test scenarios alone are not actual user-study failures. Do not manufacture favorable ratings, observations, failures, time savings or grade predictions.
