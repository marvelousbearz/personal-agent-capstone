# Current-source recommendation validation

Date: December 9, 2026, Asia/Singapore. Baseline release: `77805dc8369889857273cf1f75422d2751461101`.

> **Current collection hold:** This is a historical validation record. Following the [source-access decision](source_access_decision.md), both historical collectors reject `collect` before profile creation or network access. Do not run the collection command below to fetch new inputs. `validate` remains available for existing captured profiles. For current permitted feed checks, use `python -I -B discover/tools/live_check.py --sources discover/sources.example.json` with the [current source list](../sources.example.json). The recorded results and captures below are preserved unchanged.

## What this follow-up establishes

The previous real-input check used an old newsletter and a transcript without a verified publication timestamp. This follow-up obtains two currently eligible English inputs and runs them through the actual CLI, database, ranking, saved view and HTML renderer. It distinguishes being eligible, appearing in a focused recommendation list, and being selected among competing RSS stories. None of these technical checks is a user rating or proof of recommendation quality.

Final current-input validation passed **24/24 checks**; the independent regression passed **175/175**, with no failures, errors or skips. The original team integration remains 18/21, with exactly the three pre-existing Windows platform failures. All 12 original team files retain their audited hashes. See [portable content-free evidence](fresh_input_validation.json) and [independent review](reviews/fresh_input_review.md).

| Input | Original source and verified publication evidence | Preparation |
| --- | --- | --- |
| Newsletter | [TLDR AI, December 8, 2026](https://ai.tldr.tech/p/2026-12-08-tldr-ai). The publisher's `article:published_time` and Article JSON-LD `datePublished` agree: `2026-12-08T14:00:00.000Z`. | Extract only `div#content-blocks`, excluding scripts/styles/templates/navigation. Pass actual UTF-8 issue text and the original timestamp to `import-newsletter`. |
| Public YouTube transcript | [NASA's December skywatching transcript](https://science.nasa.gov/solar-system/skywatching/skywatching-tips/whats-up-december-2026-skywatching-tips-from-nasa/) explicitly embeds [video PEar9X3NBNM](https://www.youtube.com/watch?v=PEar9X3NBNM). The [official JPL channel feed](https://www.youtube.com/feeds/videos.xml?channel_id=UCryGec9PdUCLjpJW2mgCuLw) supplies original `published=2026-12-01T16:52:01+00:00`. | Select only the 12 spoken paragraphs between the Transcript and Learn More headings. Exclude interleaved photographs, captions and credit blocks. Pass the original speech and upload timestamp to `import-transcript`. |

The video feed also has a later `updated` time. It is not used to make the video look newer. The publisher page's own publication time is separate from the video upload; the exact official feed entry provides the latter. No date-only value is turned into invented midnight. No publication or retrieval time is rewritten to gain eligibility.

TLDR's complete application HTML is larger than the explicit importer limit; the bounded issue body is 7,268 UTF-8 bytes. The actual NASA transcript is 2,331 bytes. No body is fabricated or summarized by an external model before import. The saved Discover excerpt remains bounded by the existing 2,400-character limit.

The original JPL-hosted transcript endpoint returned HTTP 403 with the production reader. That refusal is retained in the initial diagnostic record. No header spoofing, proxy or access-control bypass was attempted. NASA separately publishes the same associated transcript on its accessible Science site, which is the source used here.

## Recommendation interpretation

Both profiles use the same interests declared before ranking: **AI, technology, science**. Each starts with zero feedback, source affinity and topic affinity. The ranking formula, 14-day cutoff and five-item cap are unchanged.

- **Focused profile:** contains exactly the verified newsletter and transcript. Both naturally appear in the production recommendation view, which honestly says two of five stories. No padding is added. Actual Open actions point to the original issue and YouTube video.
- **Mixed profile:** combines the two actual imports with the captured BBC/Guardian feeds. Each input's exact rank, score, selected flag and any exclusion reasons are recorded in the portable evidence. The selected list must equal the unchanged production-ranked first five. No requirement forces a particular source or format into that list.

The focused profile proves real end-to-end recommendation behavior for these input types. It is a sparse technical acceptance check, not a complete five-item evaluation packet. Mixed results may exclude a valid older transcript from the top five because newer news ranks higher. Reporting that result is preferable to modifying weights or timestamps solely to demonstrate selection.

In the final mixed run, **43 candidates** were eligible. TLDR was **rank 7** (score 32.660390) and the NASA transcript was **rank 39** (score 18.899302); neither was selected in the mixed top five. Both had no exclusion reason. The focused run had exactly two eligible and selected items. This is the actual outcome, not a guarantee that importing any current document places it above other stories.

## Corrected defect

Independent review identified a P1 data-loss path: explicit transcript input and later YouTube feed metadata share the same URL-derived story ID. The old ingest replacement would discard the actual speech, type and provenance when the feed refreshed. Newsletters could suffer the equivalent collision with a feed excerpt.

For the same ID and canonical URL, existing explicit transcript/newsletter evidence now survives incoming `video_metadata` or `feed_excerpt` records. The stored article is retained wholesale; the feed's health and successful refresh time still update. A new explicit import can update the text, and importing full text after metadata upgrades it. Tests cover both orders, repeated refreshes, mixed batches, explicit updates and ordinary feed updates. The real NASA video feed is also replayed through the production refresh path to verify that its metadata cannot overwrite the imported speech.

This policy does not auto-refresh transcript text. An updated permitted transcript must be explicitly reimported. Stored snapshots and earlier ratings remain immutable. No teammate file, shared configuration, ranking rule, database schema or paid API integration changes.

## Reproduce and inspect

Use the existing reviewed Python environment from the repository root:

```text
python -I -B discover/tools/fresh_input_check.py collect
python -I -B discover/tools/fresh_input_check.py validate --profile data/discover-input-checks/<printed-profile>
```

Collection performs only the six fixed public HTTPS text/feed requests, records content-addressed raw files and continuous metadata journals, and checks code stability. Validation verifies source identities and hashes, then uses captured real inputs without new network requests. It creates separate focused, mixed and preservation test databases under the selected disposable profile. Both recommendations are produced with the current real reference time; automated technical lineage is deliberately marked replay and cannot enter participant evaluation.

Each successful validation directory contains the exact prepared input text, `focused-view.html`, `mixed-view.html`, and `validation.json`. The local raw inputs, excerpts and databases are excluded from public releases. TLDR has no verified open redistribution license; retain it as private local evidence. NASA material is attributed to NASA/JPL-Caltech and used for informational testing under [NASA's media guidance](https://www.nasa.gov/nasa-brand-center/images-and-media/), without third-party photos, logos or implied endorsement.

The shared collection guard remains credential-free with fixed hosts, validated public addresses, verified TLS and profile-only writes. It denies listeners and subprocesses. It is a Python guard, not an OS sandbox. No additional packages are installed. Prior runtime/host security limitations remain applicable.

## Remaining work

- Actual chosen participant interests and recurring permitted input collection. These fixed issue/video examples expire under the normal 14-day rule and must not be redated.
- Real five-day comparisons, plain-model baseline and important misses. Two focused recommendations are not a complete five-item daily study packet.
- Real wall-clock date transition and the leader's demonstration-machine integration.
- Reddit approved access or instructor-confirmed treatment of the retired RSS requirement.
- Final presentation, failure-analysis and individual contribution evidence.

The technical inputs now cover currently eligible newsletter and transcript handling. The mixed-feed result still determines whether either appears in the ordinary top five; no full-module or course-completion claim follows from this validation.

Final local evidence: `data/discover-input-checks/input-27qyqler/collection.json` and `fresh-validation-cdfb6457/validation.json`. Earlier `input-hzhdnnu2` records the JPL 403, and `input-_4p6yq7m` contains preparation runs. Final acceptance binds only to the frozen final run and matching production/helper code hashes. No raw publisher content or test database is included in the release.
