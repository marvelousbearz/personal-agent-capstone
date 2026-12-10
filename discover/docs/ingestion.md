# Discover ingestion

The ingestion component reads RSS 2, RSS/RDF and namespaced Atom, including Reddit-shaped and YouTube-shaped Atom. It returns normalized articles and per-source status without accessing the team's shared database, calendar, mailboxes or API key.

## Interfaces

- `canonical_url(url)` accepts public HTTP(S) URLs on ordinary ports, normalizes host and query order, and removes fragments and known tracking parameters. On `bbc.com`, `bbc.co.uk` and their subdomains, it also removes the observed RSS tags `at_campaign=rss` and `at_medium=RSS` (case-insensitive). Other values and other hosts retain those fields. Credentials, secret-like query fields, private IP literals, local hostnames and unsupported schemes are rejected. DNS checks occur only when fetching.
- `parse_feed(payload, source, as_of)` returns articles; malformed individual entries do not discard healthy entries. Unsupported XML and entity declarations are errors. YouTube metadata is labelled `video_metadata`, never a transcript.
- `fetch_sources(sources, as_of, fetcher=None)` returns `RefreshBatch`. Status is `ok`, `empty` or `error`. Production HTTP failures include the numeric status and a fixed English action: for example, 404 means check the publisher's current feed URL, 403 means access was denied, and 429 means wait before refreshing. Server reason phrases, headers and error bodies are never copied into the message. An injected fetcher accepts `Source` and returns bytes; its arbitrary exception details remain hidden.
- `import_newsletter(payload, source, as_of, published_at=None)` imports user-supplied UTF-8 text or EML. A valid message Date takes precedence over the explicit publication timestamp. Attachments are ignored.
- `import_transcript(text, source, as_of, title, published_at=None)` imports user-supplied plain transcript text or English WebVTT through the same interface. It does not download captions or scrape video pages.
- `deduplicate(articles)` merges canonical-URL versions and exact title/excerpt copies while retaining provenance. The newest fetched version at a URL keeps the stable URL-derived identity and a changed content hash.

All reference times must be timezone-aware. Explicit publication times must be ISO datetimes with a timezone, for example `2026-12-09T08:00:00+08:00`. Unknown publication times remain unknown; future times remain future. The service decides eligibility rather than ingestion inventing a date.

## Retired Reddit RSS

Reddit [announced that public RSS support ended on November 13, 2026](https://www.reddit.com/r/modnews/comments/1wubgvt/continuing_our_infrastructure_updates_whats/). Its [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy) requires approved API access. The fetch path now rejects `.rss` endpoints on `reddit.com` and its subdomains before DNS or HTTP, including redirect destinations, with a fixed English retirement/access message. Query strings and percent-encoded path characters do not hide the retired suffix. Lookalike domains and non-RSS paths do not inherit this diagnostic.

The parser still accepts explicitly supplied Reddit-shaped Atom for permitted imports and technical tests. That compatibility is not evidence of a working current Reddit feed or permission to collect Reddit data. Discover does not provide an unofficial proxy, access-limit bypass, API authentication or Devvit integration. Healthy non-Reddit feeds continue independently when a retired source is selected.

## WebVTT speech extraction

The transcript importer recognizes the `WEBVTT` header with an optional UTF-8 BOM and accepts LF, CRLF or CR line endings. Header metadata, cue identifiers, timing lines and settings, inline timestamps, and `NOTE`, `STYLE` and `REGION` blocks are excluded from the article. Actual cue speech, including numerical-only spoken lines and words such as NOTE inside a cue, remains. Existing HTML/control-character sanitation and the 2,400-character excerpt limit apply afterward; the entire supplied input still has a 200,000-byte limit.

The reserved WEBVTT prefix is not a fallback to plain text when malformed. Invalid headers, missing separators, invalid or reversed/equal cue times, decreasing cue start times, stray blocks and misplaced style/region blocks are rejected with fixed diagnostics. Overlapping cues with nondecreasing starts are supported. A metadata-only or speechless file is rejected. Plain text without that prefix retains its previous behavior; SRT and other caption formats are not claimed as structured imports.

An imported historical caption file keeps its original date or an unknown date. Import time is never substituted for publication time to make it eligible for today's recommendations. A real transcript import and a successful current-news recommendation are separate validation outcomes.

## Import provenance and language

The state layer preserves an existing explicit newsletter/transcript Article wholesale when a feed excerpt or video metadata record later arrives with the same ID and canonical URL. Feed health updates independently. Explicit reimports can replace the imported text; ordinary feed records still update normally. This prevents a scheduled metadata refresh from silently discarding full-source evidence or renewing its original dates. It is a persistence rule, separate from the standalone homogeneous-batch deduplication routine above.

The importer must provide the original issue/video permalink and confirm permission to use the supplied text. Provenance records the source, article URL, evidence type and retrieval time. A generic homepage is not an adequate replacement for an issue permalink because stable article identity is derived from that URL.

HTML scripts, styles, hidden templates and control characters are removed. Titles are limited to 300 characters and excerpts to 2,400 characters. Summaries therefore use a bounded excerpt, not the complete newsletter or transcript.

The language check rejects non-Latin-script material. It is a conservative script screen, not a statistical English-language detector: other Latin-script languages can pass, and English text containing non-Latin names can be excluded. Use English sources and English user-provided imports; no translation claim is made.

## Network boundary

Production transport validates all resolved addresses, connects directly to a checked numerical address and uses TLS with the original hostname and a default validating SSL context. It does not use proxy environment settings, forward cookies or authorization headers, or read credential files. Every redirect is revalidated; HTTPS-to-HTTP redirects are rejected.

Limits are 12 sources per batch, 200 entries per feed, 2,000,000 bytes per feed, 200,000 bytes per import, four followed redirects and a 12-second request budget per source. DNS waiting, connection, TLS, headers and body reads are bounded by that budget. A timed-out daemon DNS lookup may finish later but cannot initiate a connection. Sources run sequentially; a batch can take longer than one source timeout. Compressed responses are deliberately unsupported and reported as failures.

Only the first resolved public address is attempted. An unreachable IPv6 or IPv4 address can fail even when another address would work. The isolated suite does not establish live availability, rate limits or current permissions. Actual BBC/Guardian observations are separately recorded in [live validation](live_validation.md).

## Test evidence

The unittest suite uses fixed clocks, fabricated feed fixtures, fake HTTP responses and denied real DNS/socket calls. It covers RSS/Atom normalization, provenance, safe imports, dates, conservative deduplication, malformed/oversized XML, UTF-16 entity declarations, private destinations and redirects, TLS hostname preservation, response deadlines, HTTP status diagnostics without raw server content, error redaction and partial-source failures. BBC tracking regressions verify that tracked and untracked versions share an identity while preserving updated content and source provenance, and that unrelated hosts retain identically named fields. It does not establish real-world recommendation quality or five days of user evaluation.

Additional regressions verify pre-network Reddit retirement diagnostics without disabling local Atom parsing, redirect handling, domain boundaries, WebVTT metadata removal, numerical speech preservation, malformed/empty caption rejection, size limits, and plain-text compatibility.
