# Leader handoff

Hoon's [English engineering and contribution materials](submission_materials.md) supply code explanations, evidence-backed development failures, an honest contribution statement and a demo runbook. The PowerPoint, slide copy, speaker notes and presentation-only reviews are preserved in a separate local handoff for delivery to the leader. Use the engineering materials to assemble the team documents while retaining the disclosed evaluation and integration gaps.

Hoon owns Discover, the Track 1 Module B news and social digest. Start with the [pre-PR responsibility audit](pre_pr_review.md), [requirements coverage](requirements.md), and [component README](../README.md). The component is ready for Draft PR review; the complete capstone and human evaluation are not finished.

## Scope and integration boundary

The reviewed base is `4ba4af338f0fbfec2bf5f794a2cdb7435d38bb8b`. Proposed files are confined to `discover/`; original framework, teammate code, dependencies and evaluation CSVs remain unchanged. The owned branch is `codex/discover`.

Run independently with `python -m discover serve`. Merging this directory alone does not connect the existing team UI. [integration.patch](../integration.patch) contains proposed shared changes and remains unapplied. The leader owns its review and application. The leader brief requires group notice before any eventual merge; a draft is not a merge, and no group message is sent automatically.

## Implemented and verified

- RSS/RDF/Atom ingestion, explicit newsletter/transcript imports, conservative deduplication and source provenance.
- Explainable top-five ranking, immutable daily snapshots, prior-day comparisons, Open/Useful/Skip/Undo, and isolated SQLite state.
- Independent daily process with leases, retry, failure retention and honest empty/stale/sparse states.
- English UI and generic/plain-model evaluation tooling that separates technical replay from human observations.

The current guarded Discover suite passes **177/177** after fixing an extreme publication timestamp that could discard a healthy feed. The preserved captured corpus passes **87/87** replay assertions. Proposed integration in memory remains **18/21**, with the same three original Windows failures below. Exact version boundaries and evidence are in the [pre-PR audit](pre_pr_review.md).

Earlier source checks verified BBC/Guardian, a dated TLDR issue and a NASA transcript. Both imports appear in a focused two-item view; mixed-pool ranks are 7 and 39 among 43, outside the top five. No forced placement or invented timestamp was used. [Browser evidence](backtest_validation.md) records Useful, Skip, refresh, Undo and original-article navigation. These are technical observations, not participant ratings.

## Review and integrate on a branch

1. Recheck the current team revision before applying the pinned patch; do not force it onto changed framework code.
2. Review the proposed import, cached news adapter and Discover-only GET/POST routes. Learning collection and the shared briefs database are outside this component's ownership.
3. Run `git apply --check discover/integration.patch`. Apply only as a separate leader-owned integration change.
4. Run Discover checks and an integrated smoke test on the demonstration machine. Verify Overview reads cached news and other modules still work.
5. Configure actual interests and permitted sources consistently. Run `python -m discover daily --time 07:30` with the same data directory as the UI and keep it running. It installs no OS scheduler.
6. Verify actual successive-date operation, source failures and restart. Coordinate refresh before the shared morning brief, and announce any eventual merge in the group.

## Remaining owners

| Owner | Task | Completion evidence |
| --- | --- | --- |
| Hoon + leader | Resolve Reddit access and course acceptance of permitted manual newsletter/transcript imports | Working permitted source or explicit course-approved scope decision |
| Hoon | Maintain recurring current inputs; reproduce the target-machine demo | Source/date checks, configured interests and reproducible commands |
| Hoon + participant | At least five actual daily comparisons with generic and plain-model outputs | Frozen inputs, actual model replies, ratings, important misses and category results |
| Leader | Apply/test shared integration and coordinate merge | Scoped integration diff, group notice, successful target-machine user path |
| Hoon + team | Contributions, tools, analyzed failures, slides and demo evidence | Complete team documents and accessible repository/demo links |

Use the [English checklist](five_day_evaluation_checklist.md), [blank record](five_day_evaluation_record.md), and [evaluation protocol](evaluation_protocol.md). Start with fresh study state and keep completed observations separate from unscored packets. Five simulated dates do not replace five actual dates.

## Known limits

- Approved current Reddit access is not implemented or verified. Parsing its feed format alone does not satisfy that named input.
- TLDR/NASA technical preparation helpers extract fixed public HTML before local import. Permission and acceptance under the course's official-API/RSS wording are not inferred from accessibility.
- Ranking is deterministic and summaries are source excerpts. Discover makes no paid model calls. The team must demonstrate its overall agent and actual plain-model comparison separately.
- Two original Apple Calendar tests fail on Windows and one original test assumes POSIX permissions. These predate Discover; verify the Mac path without modifying another owner's files here.
- The host's broader request handling, shared scheduler and non-English teammate content remain with the corresponding owners.

## Prepared coordination message - not sent

> Discover is ready for Draft PR review on codex/discover. The new discover/ component preserves all original team files and includes ingestion, reading lists, feedback, daily snapshots, a standalone UI and evaluation tools. The latest suite passes 177 tests and captured-news replay passes 87 assertions. Shared integration is proposed only and needs your review on the demonstration machine. Actual five-day human comparisons, approved Reddit access, source-policy decisions and final team deliverables remain open. No API key, raw publisher body, database or participant record is included.

No key is needed for Discover. Keep private inputs and state out of Git. The evidence establishes component behavior within its tested scope; it is not a professor's grade or complete capstone acceptance.
