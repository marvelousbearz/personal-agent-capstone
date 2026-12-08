# Requirements coverage

Source hierarchy: the course Tracks v2 and Spec v2 define grading requirements; the leader's one-page team brief defines implementation ownership. Chat screenshots explain intent but do not authorize changes to other modules. Earlier A+D+E proposals are superseded for Hoon by the assigned Discover component.

Source locations: Tracks v2 pages 1-2 cover the required core and Module B; Spec v2 pages 3-5 cover implementation, tools and evaluation, with the submission checklist on page 6. The leader brief page 1 assigns news recommendations to Hoon, forbids edits to other modules/framework code, and requires group notice before any eventual merge. The user's current request authorizes only an owned branch upload and Draft PR. See [the full pre-PR review](pre_pr_review.md) for completed work and remaining owners.

| Requirement | Discover evidence | Remaining dependency |
| --- | --- | --- |
| Track 1 B: RSS / Reddit / newsletter / YouTube transcript inputs | Actual BBC/Guardian feeds and current TLDR issue/NASA transcript verified; both selected in a focused list, mixed-feed ranks disclosed; metadata distinguished from transcripts | Reddit RSS retired November 13, 2026; no approved API access. Recurring permitted current inputs, actual user preferences and demo-machine checks remain |
| Deduplicate | Canonical URL and conservative exact matching of normalized title plus excerpt; provenance retained | Human inspection of real duplicate edge cases |
| What changed since yesterday | Frozen prior-selected-digest comparisons, stale absolute dates, cached-revision exclusion; actual inputs replayed across midnight | Actual wall-clock successive local days; replay does not satisfy this observation |
| Learn from open/skip | Snapshot-bound Open, Useful, Skip, Undo; bounded ranking influence | Real participant preference observations |
| Use official APIs/RSS | Normal refresh uses RSS/Atom; newsletter/transcript support is explicit local file import. Technical preparation helpers extracted fixed public publisher HTML text | Confirm whether permitted manual imports satisfy the course's official-API/RSS rule. Public accessibility alone is not permission or complete compliance evidence |
| Daily top five vs generic digest for at least five days | Immutable newest-five baseline, strict real-observation validator | Same actual participant on five distinct dates; no collected ratings yet |
| Important misses | Explicit reviewed-misses fields and report | Human review of relevant omitted events |
| Plain ChatGPT/Claude comparison on same prompt/context | Neutral shared candidate evidence and actual prompt/response record | Actual model run and human scores |
| Category breakdowns and evaluation transparency | Category counts; validation rejects malformed evidence; development fixtures separated | Enough real samples to support claims |
| At least ten individually analyzed failures, team-wide | Independent defect ledger and tests | Team consolidates genuine failures; no invented failures |
| Tools table and engineering evidence | Tool specification, constrained tests, review and unapplied integration patch | Leader runs integrated demo and team-level checks |
| Core morning brief/calendar/confirmation requirements | Cached Discover news adapter and independent daily process | Leader and module owners remain responsible for complete core behavior |
| Docs, slides, reflection and contributions | Component handoff and reproducible commands | Final team documents and submission |

The implementation is not evidence that every Track 1 or capstone requirement is complete. In particular, a polished page does not satisfy the five-day evaluation requirement. The original repository's evaluation CSVs were header-only at the reviewed revision; privately collected team evidence is unknown.

The working Asia/Singapore schedule is presentation materials on **December 10, 2026, 17:00**, presentation on **December 11, 18:30, LT25**, and final submission on **December 13, 23:59**. The source PDFs do not explicitly specify a timezone; confirm the applicable course announcement. Starting December 9 allows at most two actual dates by the slides deadline, three by presentation and five by final submission. Report the real interim sample size, preserve the presented slides, and put later results in the final Evaluation document.
