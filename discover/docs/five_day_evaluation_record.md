# Blank daily human evaluation record

Copy this template once per actual date into private ignored study storage. Leave every answer blank until a real participant supplies it. This Markdown worksheet supports the generated version-2 JSON packet; it is not a replacement packet and is not itself accepted by the evaluator. Use the [checklist](five_day_evaluation_checklist.md) and [protocol](evaluation_protocol.md).

## Facilitator cover sheet - keep separate from the participant sheet

| Field | Actual value |
| --- | --- |
| Participant pseudonym; same person across dates | |
| Consent record reference / date | |
| Actual local observation date and timezone | |
| Reviewed full 40-character code commit | |
| Algorithm version / profile version | |
| Snapshot ID and generated-at timestamp with offset | |
| Frozen snapshot file / frozen_snapshot_hash | |
| Candidate-evidence hash / eligible candidate count | |
| Actual interests and approved source configuration | |
| Source failures, exclusions or fewer-than-five limitation | |
| Exported exact prompt file | |
| Model name/version, settings and tool/browsing status | |
| Original raw response file / model-JSON file | |
| Actual model receipt timestamp with offset | |
| Failed model attempts and their preserved evidence | |
| Packet file / created-at timestamp with offset | |
| Presentation order copied from packet | |
| Private A/B/C mapping copied from packet | |
| Actual observation completion timestamp with offset | |
| Blinding, interruptions, changes or other limitations | |

Do not reuse technical replay snapshots. All three conditions must have exactly five unique eligible items from the same frozen pool. Use the same actual local date for snapshot, response, packet and observation. Record missing data instead of changing dates or outputs.

## Participant sheet - show A/B/C only

Participant pseudonym: __________  Actual local date/timezone: __________

Read each five-story digest in the presented order. Rate its usefulness for your actual interests and how much information was new to you. Explain both ratings in your own words, including relevant story titles or links where useful.

Usefulness anchors from the packet: **1 irrelevant; 2 slightly useful; 3 useful; 4 very useful; 5 highly useful.**

Novelty anchors for this study: **1 none was new; 2 little was new; 3 some was new; 4 most was new; 5 almost all was new.** Freeze these operational anchors before collection; they are not a separate professor-issued scoring rubric.

| Digest label | Usefulness 1-5 | Novelty 1-5 | Your explanation of both ratings |
| --- | --- | --- | --- |
| A | | | |
| B | | | |
| C | | | |

### Important missed stories

Actively consider relevant stories the digests missed, including events you know from outside the displayed pool. The facilitator will distinguish a missing input (`ingestion`) from an eligible candidate omitted by a digest (`selection`). Do not add newly found stories to the already frozen outputs.

Misses assessment completed: __________

If none were identified after review, write that explicitly and explain what you checked: __________

| Original story URL | Missing from label(s) | Why it mattered | Facilitator: ingestion or selection | Evidence / review notes |
| --- | --- | --- | --- | --- |
| | | | | |
| | | | | |

### Category usefulness, when applicable

Use consistent English category names, agreed before scoring where possible. Rate each category once per digest label. Leave an inapplicable category unrated; do not enter zero. Explain the coverage limitation in notes.

| English category | Digest label | Usefulness 1-5 | Optional explanation |
| --- | --- | --- | --- |
| | | | |
| | | | |
| | | | |

Participant's additional comments: __________

## Facilitator completion - after the actual participant session

- [ ] Map the three answers to `ratings.discover`, `ratings.generic`, `ratings.plain_model`; copy usefulness, novelty and reason faithfully.
- [ ] Record the actual `observed_at`. Confirm `human_confirmed: true` only for the person who participated.
- [ ] Set `misses_reviewed: true` only after the missed-story assessment. Copy each identified URL, `stage` and specific reason into `important_misses`; use `[]` only after a completed assessment found none. Keep affected digest labels in the worksheet/notes because the current miss schema has no system field.
- [ ] Map optional categories to `{system, category, usefulness}` using known system keys. Avoid repeated category/system pairs, including case/whitespace variants. Keep explanatory text in notes.
- [ ] Preserve `synthetic: false` and `retrospective: false` only for a genuine prospective record. Never turn replay evidence into a human record by changing flags.
- [ ] Keep frozen snapshot, hashes, profile, candidate evidence, system outputs and model metadata untouched. Preserve the original in `packets/` and superseded revisions in `archive/`; keep only the selected completed record for this participant/date in `observations/`.
- [ ] Run the evaluator with the current clock; record its result below. Validation is a consistency check, not proof that a human participated.

| Final field | Actual value |
| --- | --- |
| Completed observation filename / revision | |
| Validation command and actual run time | |
| Accepted or rejected; exact rejection reason if any | |
| Same participant's accepted distinct-date count | |
| Missing information or follow-up needed | |
| Feedback applied after this comparison | |
| Facilitator identity / confirmation reference | |

Do not copy assistant backtest actions, simulated ratings or example dates into this form. An unfinished day remains unfinished; report the actual count.
