# Discover explanation and presentation materials

Prepared December 9, 2026, Asia/Singapore, for Hoon and the team leader. All authored materials are English. This folder supplies Discover content for the team deliverables. The [final editable six-slide PowerPoint](../presentation/pptx/Discover_Module_Presentation.pptx) and its review records are included separately under `discover/presentation/`; see the merge guide below. Final team PDFs, the merged team PowerPoint, a recorded video and human evaluation remain incomplete.

## Read and reuse

| Material | Use |
| --- | --- |
| [Code walkthrough](code_walkthrough.md) | Understand the implementation, exact ranking rules, state and boundaries |
| [Failure analysis](failure_analysis.md) | Trace observed/reproduced defects to root causes, fixes and regression evidence |
| [Contribution statement](contribution_statement.md) | Prepare Teams.pdf with honest Codex attribution and unfilled team percentages |
| [Presentation content](presentation_pack.md) | Copy five component slides, speaker notes, source notes and Q&A into the leader's deck |
| [Final PPTX and merge guide](../presentation/README.md) | Download the reviewed PowerPoint and insert body slides 2–6 into the leader's presentation |
| [Initial independent deck review](reviews/presentation_review.md) | Check the original saved slides and the evidence behind the figures |
| [Native PowerPoint review](../presentation/review/powerpoint_ui_review.md) | Confirm final slide appearance, notes and corrected wrapping |
| [Independent PPTX file review](../presentation/review/independent_file_review.md) | Confirm editable content, exact notes/citations and package integrity |
| [Publication manifest](../presentation/review/publication_manifest.json) | Check the uploaded presentation files and hashes |
| [Demo runbook](demo_runbook.md) | Rehearse the labelled replay/live path with an unused demo profile |
| [Independent materials review](reviews/materials_review.md) | Check the independent disposition and any remaining document limitations |
| [Latest responsibility review](pre_pr_review.md) | Keep incomplete course requirements visible |

## Evidence that may be quoted

Implementation reference: `a712489df142e59c703c9b936946cd1fcdc31e38`.

- Latest stored regression: 177/177 Discover tests, no skips.
- Latest stored technical replay: 87/87 checks on 54 original articles.
- Original and proposed host integration: the same three Windows failures, 18/21 passing.
- Historical direct-use run at f53f52d: 21 HTTP checks, 6 evidence checks, 4 containment probes and 10 assistant-observed browser steps.
- Actual participant observations in the reviewed evidence: zero.

See [verification hashes](pre_pr_verification.json). The documentation cycle checks these records and code, without presenting old runs as newly executed tests. The captured inputs informed development, so replay results cannot be called held-out quality measurements. No comparative recommendation-quality result or professor's grade is available.

## Team handoff

Use the code explanation in Documentation.pdf, with the existing [six-column tool table](tool_spec.md). Use individually supported cases from the failure analysis in Evaluation.pdf, retaining the distinction between reproduced engineering defects and actual usage failures. The team must also report real module evaluation, same-prompt model comparison, category results and remaining limitations.

The contribution statement covers Hoon's assignment and disclosed automated work. Contribution percentages require team agreement and must total 100% across the team. No unaided human implementation or personal testing is inferred from the Git author.

The presentation pack omits unconfirmed group numbers, student IDs and public demo URLs. Add verified team details and incorporate the component into the leader's complete request walkthrough. Use the same presented deck in the final submission. Prepare the separately required videos and final six named artifacts at team level.

## Next actions

1. Hoon reads the code guide and rehearses the explanation with the actual demonstration machine.
2. The leader reviews [Draft PR #1](https://github.com/marvelousbearz/personal-agent-capstone/pull/1), coordinates integration and checks the complete team's user journey.
3. Hoon and a consenting participant collect genuine distinct-date observations with actual plain-model outputs, misses and categories. Use the existing [evaluation protocol](evaluation_protocol.md).
4. Resolve approved Reddit access and the course/permission treatment of manually prepared newsletter/transcript inputs.
5. The team fills verified IDs and contribution percentages, assembles and checks the final files, and verifies public repository/demo links.

No merge, automatic merge, group message or edit to another module follows from these materials.
