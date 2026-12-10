# Discover publisher and mobile validation

The starting release is `d4119b37d6b7c0a41e8a81406ebd95fe60b038a0`. New digests identify their candidate and excerpt rules as `discover-2`. Use **Refresh sources** after updating the app to ingest the new evidence. Previously saved snapshots retain their original contents and version.

## Publisher evidence

An EFF press release and its original research article appeared together in the previous five recommendations. Discover now retains the report when the release directly identifies it as a report in its feed markup, both are eligible EFF feed articles, and their publication times are within two days. The excluded release stays in the evidence with its original URL, byline and report link. All three evaluation conditions use the same filtered candidate pool. Similar headlines, generic links and unavailable or ambiguous targets leave the release eligible. Coverage is limited to the supported publisher links.

The NASA APOD RSS description began with navigation and introductory boilerplate. For APOD entries in the official NASA News Release feed, Discover reads the single complete, marked Explanation paragraph from the RSS content. Missing or ambiguous markup leaves the excerpt empty. The existing view still links to the article. This is a text-only change and preserves the article ID, source and publication time.

An offline replay of the two previously captured feeds used the original bytes and retrieval time. All 60 items parsed. The candidate pool went from 26 to 25, with the EFF report present and the release recorded as a duplicate. Five stories remained in the digest. The APOD story appeared with its explanation, the same ID and publication time, and an updated content hash. This development replay uses the data on which the team diagnosed the defects. It measures these two fixes and leaves recommendation quality on unseen items open.

## Chrome at phone widths

The generated practice form was run in measured child viewports in desktop Chrome. At 390 and 320 CSS pixels, the narrow layout used one column. The available content widths were 375 and 305 pixels after the scrollbar, and document scroll widths matched them. A 200-character pseudonym and both dynamic input groups fit with no control overflow. At 320 pixels the browser focused the first unanswered rating on blank submission. Completed practice ratings, a missed story, a category and the current timestamp exported successfully.

Read-back of the actual JSON verified its frozen fields, two evidence hashes, A/B/C answer mapping, missed-story entry and category mapping. The flags remained synthetic and unconfirmed, and the study validator rejected the practice export as expected. The test covers Chrome rendering at phone widths. Physical phone, mobile browser keyboard and real participant sessions remain outside these results.

## Regression checks

- 227 Discover tests passed with zero skips.
- 108 actual team-server HTTP checks passed. An initial Windows loopback abort did not recur on retry or in the final run.
- The publisher tests exercise malformed and nested markup, standalone releases, ambiguous links, publication windows, Skip, Undo and historical snapshot preservation.

The [source access record](source_access_decision.md) still applies. APOD item rights, Reddit and import acceptance, actual 5-day evaluation, midnight rollover and leader-machine validation remain separate open items. The technical replay and form demo supply zero human observations.
