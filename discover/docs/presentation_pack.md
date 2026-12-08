# Discover presentation content and speaker notes

Prepared December 9, 2026, Asia/Singapore. This is an English insertion script for the leader's deck, with slide copy and speaker notes. Download the [final six-slide PPTX](../presentation/pptx/Discover_Module_Presentation.pptx) and follow the [merge guide](../presentation/README.md). The component file and its notes were checked in desktop PowerPoint. The script itself is not a recorded demo or the team's final submission. Apply the leader's template during the merge and inspect the resulting slides.

Implementation reference: `a712489df142e59c703c9b936946cd1fcdc31e38`. Evidence reflects the recorded runs, not a new performance measurement during document preparation.

## Placement and timing

Use five short Discover slides across the team's objective, demo and results sections. Proposed allocation: about two minutes of narration plus a 45-second Discover interaction, subject to the leader's agenda and an actual timed rehearsal. The course allocates 15 minutes to the entire team, including Q&A and transition. This component allocation is a proposal, not an instructor rule.

The five speaker-note paragraphs contain 282 words. Including the 30-word captured-demo transition, reading at 130-150 words per minute and allowing 45 seconds for interaction gives approximately 2 minutes 50 seconds to 3 minutes 9 seconds. This is a calculated planning estimate, not a measured rehearsal. Questions and switching delays require additional time.

A standalone cover, if needed for rehearsal, can read: **Discover: a daily reading list with source evidence** / **Hoon, Track 1 Module B** / *December 9, 2026*. In the actual team deck, the leader must supply the group number, all members and student IDs, public repository and working demo links on the first slide. Do not invent missing details.

## Slide 1: A daily reading list the user can control

### On-slide copy

- Up to five recent stories, with original links and selection reasons
- Public feeds and explicitly supplied newsletter or transcript text
- Useful, Skip and Undo change the user's reading preferences
- Deterministic ranking with source excerpts

### Speaker notes

Discover helps a user choose what to read from several sources. It keeps up to five recent stories, shows why each was selected and links to the original. The user can mark a story useful, skip it or undo a decision. The current ranking uses explicit rules and saved feedback.

### Sources and visual

Use a simple reading-card sketch labelled "Illustration", or a verified screenshot from the current demonstration. Do not show invented recommendation scores. Sources: [component guide](../README.md), [service](../service.py), [UI](../ui.py).

## Slide 2: Follow one Refresh sources request

### On-slide copy

1. Read configured public feeds
2. Validate dates, links and source text
3. Store articles and provenance
4. Rank eligible stories using interests and feedback
5. Save the digest, then display source evidence

### Speaker notes

When the user selects Refresh sources, Discover reads the configured feeds and normalizes their records. It keeps publication time separate from retrieval time. Unknown, future or old dates cannot enter the current digest. The service then ranks eligible stories and saves the candidate evidence with the selected list. Opening the page alone displays cached data and makes no feed request.

### Sources and visual

Use five job-labelled boxes. Draw one feedback connection from the displayed list to the stored preferences. Put file names in notes, not inside every box. This provides the Discover portion of the required "follow one request" slide. The leader must show the complete integrated request separately.

Sources: [ingestion](../ingestion.py), [service](../service.py), [web actions](../web.py), [code walkthrough](code_walkthrough.md).

## Slide 3: Refresh once erased an imported transcript

### On-slide copy

| Trigger | Previous failure | Correction |
| --- | --- | --- |
| Feed metadata arrives for an imported video URL | The short preview replaces the supplied speech | Preserve the explicit transcript |
| User explicitly reimports updated text | A new complete source is available | Allow the deliberate update |

Regression coverage checks both import orders and later refreshes.

### Speaker notes

A reproduced failure involved two records for the same video URL. An imported transcript contained the speech, but a later feed refresh replaced it with a short metadata preview. The correction gives explicit newsletter and transcript evidence priority over feed previews. A deliberate reimport can still update the text. This taught us to distinguish identity from evidence quality.

### Sources and visual

Show the before-and-after table, without copying publisher speech onto the slide. Sources: [current-input defect report](fresh_input_validation.md#corrected-defect), [failure analysis](failure_analysis.md), [ingest implementation](../service.py).

## Slide 4: Technical checks pass, user quality is unmeasured

### On-slide copy

| Evidence | Recorded result |
| --- | ---: |
| Discover regression tests | 177 / 177 |
| Captured-corpus replay checks | 87 / 87 |
| Original articles in replay | 54 |
| Genuine participant observations | 0 |

Five controlled dates reuse one capture. Integration testing retains three pre-existing Windows failures.

### Speaker notes

The latest component suite passed 177 tests. A separate replay passed 87 checks using 54 original articles across five controlled dates. These checks cover mechanics such as expiry, feedback and stored evidence. They do not measure usefulness. The current records contain zero participant observations, and the proposed host integration retains the original three Windows failures.

### Sources and visual

Use the table with its units. Do not turn a test pass rate into recommendation accuracy or a professor's grade. The earlier browser evidence belongs to release f53f52d. The later production correction handles extreme publication dates.

Sources: [latest verification](pre_pr_verification.json), [replay evidence](backtest_validation.json), [review and limits](pre_pr_review.md).

## Slide 5: Discover is ready for team review

### On-slide copy

- Isolated Discover implementation and an unapplied integration proposal
- AI-assisted development with separate review and corrections
- Next: target-machine integration and actual daily comparisons
- Pending: approved Reddit access and input-policy confirmation

### Speaker notes

My assigned module is Discover. I used Codex agents for implementation and independent review, with separate file ownership. The changes preserve the team's existing files, and the shared integration patch remains unapplied. The next evidence must come from real use, a fair plain-model comparison and testing on the demonstration machine. Approved Reddit access and source-policy treatment also remain open.

### Sources and visual

Use a compact two-column layout: "Delivered" and "Pending". Link [Draft PR #1](https://github.com/marvelousbearz/personal-agent-capstone/pull/1). Sources: [contribution statement](contribution_statement.md), [handoff](handoff.md), [requirements review](pre_pr_review.md).

## Demo transition

> I will now show the reading and feedback path. This demonstration uses a captured corpus with a fixed clock, which the page labels as replay. Refresh reuses those captured inputs.

Use that introduction only for the captured replay. For a genuinely live source session, say instead: "This session reads the configured public feeds when I select Refresh sources." Keep the actual mode visible. Follow the [demo runbook](demo_runbook.md), including the alternative synthetic preview and stop conditions.

## Questions to rehearse

| Question | Evidence-based answer |
| --- | --- |
| Where is the LLM? | Discover currently uses deterministic rules and excerpt summaries. The plain-model baseline is a separate evaluation step. The team must explain its complete agent architecture |
| What does personalization learn? | Explicit feedback changes bounded source/topic preferences used by later ranking. It does not train a semantic model |
| Why is a transcript outside the top five? | Eligibility and ranking differ. In the recorded mixed run, TLDR ranked 7 and the NASA transcript ranked 39 out of 43 eligible candidates. Both appeared in the separate two-item acceptance view |
| Does "new" mean the publisher just released it? | It means new relative to the previous selected digest. Date labels state the comparison boundary |
| Have you shown better recommendations than ChatGPT? | No actual plain-model quality comparison is recorded yet. The neutral prompt and evaluation tools are ready |
| Does the replay satisfy five days? | It demonstrates controlled date behavior. The course evaluation still needs actual observations on distinct dates |
| Can I use Reddit today? | Working approved access is not established. The retired feed example reports its limitation |
| Why use AI to build this? | Codex produced implementation and verification under scoped ownership. Hoon must be able to explain the code, reproduce it and disclose that assistance |

## Before the leader exports the deck

Keep the visible zero-observation and replay disclosures unless genuine new evidence changes them. Insert only the leader-confirmed group/member/ID details and tested public links. Hoon should rehearse the explanation and request a shorter allocation if necessary. Every team member must speak during presentation or Q&A.

Course basis: Spec v2 pp. 2-3 for presentation format, required request slide and live-demo rules, pp. 4-5 for evidence and contribution reporting, and p. 6 for the submission checklist. The final Slide.pdf or Slide.pptx must be the deck actually presented on December 11. Put later results in Evaluation.pdf rather than silently changing that deck.
