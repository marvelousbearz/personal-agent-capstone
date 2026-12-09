# Five-day human evaluation checklist

Use this with the [blank daily record](five_day_evaluation_record.md) and [evaluation protocol](evaluation_protocol.md). This is a future collection checklist. No boxes below imply completed observations.

## Before the first day

- [ ] Recruit one consenting participant, assign a pseudonym and keep the same person for all five dates. Confirm consent to share the exported profile context with the chosen plain-model service.
- [ ] Agree on actual interests, permitted sources, timezone and a practical daily review time. Use Asia/Singapore consistently unless the study explicitly chooses another timezone before starting.
- [ ] Freeze a reviewed implementation and record its full 40-character Git commit. Record model/version and available settings; disclose later changes.
- [ ] Create a fresh study state under ignored `data/discover-study/live-state`. Do not reuse a replay, test, demonstration or automated-feedback database.
- [ ] Keep raw captures, snapshots, prompts, raw model replies and participant records private under ignored `data/`. Preserve originals and failed attempts.
- [ ] Plan five distinct actual local dates. Repeats on one date or different people on one date do not create five days. Leave dates blank until scheduled and observations blank until they occur.

| Planned session | Planned local date | Actual local date | Status / missing-data reason |
| --- | --- | --- | --- |
| 1 | | | |
| 2 | | | |
| 3 | | | |
| 4 | | | |
| 5 | | | |

## Repeat on each actual date

1. **Collect and freeze.** Use the current clock, without `--as-of`. Refresh the approved sources and export one ready snapshot from the study state. It must have at least five eligible candidates and exactly five Discover items. Stop that day's complete comparison if the snapshot is replayed, retained/stale or too sparse; record the limitation. Never pad a two-item demonstration into a top five.
2. **Prepare three comparison conditions from that exact snapshot:** Discover; the generic newest-five baseline, tied by ascending story ID; and plain ChatGPT or Claude. These are one system under evaluation and two baselines, all using the same frozen candidate pool and user context.
3. **Obtain the plain response.** Export `comparison-prompt` for the same snapshot ID. Send it unchanged, without browsing or tools. Save the exact prompt, actual model/version/settings, raw JSON reply and actual receipt time with timezone. Record failed/non-JSON attempts separately. Do not rewrite the reply or source facts to make validation pass.
4. **Create the unscored packet.** Use `evaluation-packet`; do not hand-build its hashes or frozen fields. The model record needs `items`, `model`, `prompt`, `raw_output`, `generated_at`. The actual response must contain five unique eligible IDs with its own English summaries and reasons. Snapshot generation, model receipt, packet creation and observation must occur in that order on the same local date.
5. **Present consistently.** Follow the packet's `presentation_order` and `blind_labels`. Show A/B/C with the same title, link, summary and reason format. Hide system names, scores and the A/B/C mapping; never show the raw packet to the participant. If blinding fails, record it.
6. **Collect the person's answers.** For each digest, ask usefulness and novelty from 1 to 5 and a written explanation. Do not let an agent supply or improve those answers. Assess important missed stories, including relevant events absent from the captured pool. Collect category usefulness when applicable, once per category/system pair.
7. **Save and validate.** Map A/B/C answers back to `discover`, `generic`, `plain_model`. Complete only observation fields. Set `human_confirmed` and `misses_reviewed` true only after the actual actions. Preserve all snapshot, output, prompt and raw-response fields unchanged. Validate and record accepted/rejected status.
8. **Keep later feedback separate.** Ratings describe the frozen outputs. Open/Useful/Skip actions after the comparison may affect the next day's profile, but must not rewrite today's evidence. Record relevant feedback and implementation changes.

## Commands and evidence locations

Use the existing reviewed Python environment; no installation is needed for these forms. Follow the detailed commands and model-JSON format in the [protocol](evaluation_protocol.md), but add `--data-dir data/discover-study/live-state` to **every** state-dependent command so technical profiles cannot leak into the study. Pass the same participant-approved `--interests` and `--timezone` on each command. Save the approved source configuration at `data/discover-study/sources.json` and pass it explicitly to `refresh`, `serve` and `daily`; omitting `--sources` uses the local profile when present, otherwise the bundled defaults. The optional [offline A/B/C form](evaluation_form.md) can collect answers after an actual model response and unscored packet exist; it does not supply either one.

The command sequence is:

```text
python -m discover --data-dir data/discover-study/live-state [same profile options] refresh --sources data/discover-study/sources.json
python -m discover --data-dir data/discover-study/live-state [same profile options] snapshot --code-commit <full-reviewed-SHA> --output <new-snapshot.json>
python -m discover --data-dir data/discover-study/live-state [same profile options] comparison-prompt --id <that-snapshot-id>
python -m discover evaluation-packet <snapshot.json> <actual-model.json> --participant <same-pseudonym> --output <new-observation.json>
python -m discover evaluate data/discover-study/observations
```

Replace bracketed placeholders before running. Snapshot and observation exports refuse overwrites; keep revisions under new filenames. An untouched packet has missing ratings and `human_confirmed: false` and must not be counted as an observation.

Keep original unscored packets in `data/discover-study/packets/` and superseded revisions in `data/discover-study/archive/`. Put only the selected completed record for each participant/date in `data/discover-study/observations/`; the evaluator reads every JSON file there and rejects duplicate participant/date records.

## Close the study honestly

- [ ] Count accepted observations by participant and distinct local date. Keep missing/rejected dates visible; never backdate or fill them with replay results.
- [ ] Report actual denominators, usefulness/novelty means, paired daily differences, applicable category counts, important misses, source failures and version changes. Missing results are unavailable, not zero performance.
- [ ] Separate automated tests/backtests from human outcomes. A current-source technical demo still does not establish participant usefulness or five days of use.
- [ ] Disclose model retries, unblinding, tuning on observed failures and unavailable sources. Improvements after reviewing study failures need new held-out evidence.
- [ ] Retain observed failure cases for the overall capstone report; do not invent ten failures to meet a target. Hashes prove internal consistency, not independent authenticity of a human or model response.

If collection starts December 9, 2026, December 13 is the earliest fifth distinct local date. The December 10 presentation-material deadline can only contain the actual interim count. Confirm the official deadline timezone rather than claiming future observations.
