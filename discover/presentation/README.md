# Discover presentation handoff

Prepared December 9, 2026, Asia/Singapore. Download the [final six-slide PowerPoint](pptx/Discover_Module_Presentation.pptx). It is stored separately in `pptx/`; editable English slide text, speaker notes and sources are preserved in [deck_content.json](deck_content.json). The PowerPoint file is byte-identical to the separately delivered and reviewed local copy.

## Package contents

| Location | Contents |
| --- | --- |
| `pptx/` | Final editable PowerPoint only |
| [deck_content.json](deck_content.json) | English slide content, notes and citations |
| [Native PowerPoint review](review/powerpoint_ui_review.md) | All six slides and notes inspected in the desktop application |
| [Independent file review](review/independent_file_review.md) | Package, content, notes, editability and scope checks |
| [Export receipt](review/export_receipt.json) | Export hash and explicit Windows publication fallback |
| [Publication manifest](review/publication_manifest.json) | Complete presentation publication file list and Git blob/SHA-256 hashes |

The PPTX SHA-256 is `2a230184a0e1da5b4d006be3f2fed47cdf2db038f50f7ffcaa9dbc2502bb8e44`. Raw publisher data, participant records, duplicate intermediate exports and private workstation snapshots are not part of this presentation handoff.

## Insert into the leader's deck

1. Open [Discover_Module_Presentation.pptx](pptx/Discover_Module_Presentation.pptx) on GitHub and choose **Download raw file**. Save the `.pptx` locally.
2. Open that file in PowerPoint. Copy slides **2–6** into the leader's presentation. Slide 1 is an optional Discover cover and can be omitted when the team already has a cover.
3. Keep source formatting for the reviewed appearance, or apply the destination theme if the leader requires it. The component uses a 16:9 canvas, Arial, editable text, editable shapes and two native tables.
4. Preserve the speaker notes and source links. Keep the five-controlled-date, zero-participant and proposed-integration qualifications visible on the evidence slide.
5. Inspect every inserted slide after the merge, especially the long titles and two-column tables. A different theme or slide ratio can change wrapping. All six component slides and their English notes/sources were inspected in desktop PowerPoint. Five explicit line breaks on slides 3 and 6 corrected mid-word wrapping. The leader's final merged deck has not been inspected.
6. Rehearse on the demonstration machine. The team cover still needs verified group number, member names, student IDs and repository/demo links. This component cover does not replace those requirements.

## Slide order

| Slide | Purpose | Suggested narration |
| --- | --- | --- |
| 1 | Optional component cover | Brief introduction; omit during the team merge if redundant |
| 2 | User benefit and control | Explain the five-story limit, source links and reversible feedback |
| 3 | One request through the component | Follow Refresh sources through ingestion, storage, ranking and display |
| 4 | A specific failure and correction | Explain why metadata must not erase explicitly imported evidence |
| 5 | Evidence with its limits | Separate technical checks from actual user quality measurements |
| 6 | Contribution and remaining work | Describe the isolated scope and the leader's next integration steps |

The first Notes paragraph on each body slide is the prepared narration. Subsequent Notes bullets provide qualifications, merge instructions or optional demonstration guidance; they need not all be read aloud. The five body narration paragraphs total 282 words. With the 30-word replay transition and a 45-second interaction, the estimated component slot is 2 minutes 50 seconds to 3 minutes 9 seconds at 130–150 words per minute. This excludes the optional cover, switching delays and questions and is not a measured rehearsal. The team's full allocation remains 15 minutes including Q&A and transition.

## Reviewed evidence

- Implementation: `a712489df142e59c703c9b936946cd1fcdc31e38`.
- Documentation: `00ffc6082af5711a291c10bf4b173b848677bb4b`.
- Recorded Discover tests: 177/177. Recorded replay checks: 87/87 on 54 original articles.
- The replay reuses one captured corpus over five controlled dates. Actual participant observations remain zero; no measured plain-model advantage is claimed.
- The proposed host integration retains the same three pre-existing Windows failures, with 18/21 checks passing. The integration patch remains unapplied.
- Regression evidence and source code were authenticated; this presentation task did not rerun application tests or collect new evaluation data.

See the [initial saved-deck review](../docs/reviews/presentation_review.md), [presentation script and Q&A](../docs/presentation_pack.md), [demo runbook](../docs/demo_runbook.md), and [responsibility review](../docs/pre_pr_review.md). The initial review predates the five line-break corrections. The [independent PPTX review](review/independent_file_review.md) confirms exact source text, all notes/citations, editable tables and unchanged project/evidence hashes. The [native PowerPoint review](review/powerpoint_ui_review.md) records the application inspection. Exporting the component does not complete the remaining evaluation or integration work.

The slide text, notes and source links are English. No teammate code, shared framework, `main`, or leader presentation was modified. The saved deck is a component handoff, not the team's final submission or a public demo. The team should submit the deck actually presented and record later evaluation separately as required by the course.
