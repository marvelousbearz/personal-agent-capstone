# Discover ingestion

The ingestion component reads RSS 2, RSS/RDF and namespaced Atom, including Reddit-shaped and YouTube-shaped Atom. It returns normalized articles and per-source status without accessing the team's shared database, calendar, mailboxes or API key.

## Interfaces

- `canonical_url(url)` accepts public HTTP(S) URLs on ordinary ports, normalizes host and query order, and removes fragments and known tracking parameters. On `bbc.com`, `bbc.co.uk` and their subdomains, it also removes the observed RSS tags `at_campaign=rss` and `at_medium=RSS` (case-insensitive). Other values and other hosts retain those fields. Credentials, secret-like query fields, private IP literals, local hostnames and unsupported schemes are rejected. DNS checks occur only when fetching.
- `parse_feed(payload, source, as_of)` returns articles; malformed individual entries do not discard healthy entries. Unsupported XML and entity declarations are errors. YouTube metadata is labelled `video_metadata`, never a transcript.
- `fetch_sources(sources, as_of, fetcher=None)` returns `RefreshBatch`. Status is `ok`, `empty` or `error`. Production HTTP failures include the numeric status and a fixed English action: for example, 404 means check the publisher's current feed URL, 403 means access was denied, and 429 means wait before refreshing. Server reason phrases, headers and error bodies are never copied into the message. An injected fetcher accepts `Source` and returns bytes; its arbitrary exception details remain hidden.
- `import_newsletter(payload, source, as_of, published_at=None)` imports user-supplied UTF-8 text or EML. A valid message Date takes precedence over the explicit publication timestamp. Attachments are ignored.
- `import_transcript(text, source, as_of, title, published_at=None)` imports user-supplied transcript text. It does not download captions or scrape video pages.
- `deduplicate(articles)` merges canonical-URL versions and exact title/excerpt copies while retaining provenance. The newest fetched version at a URL keeps the stable URL-derived identity and a changed content hash.

All reference times must be timezone-aware. Explicit publication times must be ISO datetimes with a timezone, for example `2026-12-09T08:00:00+08:00`. Unknown publication times remain unknown; future times remain future. The service decides eligibility rather than ingestion inventing a date.

## Import provenance and language

The importer must provide the original issue/video permalink and confirm permission to use the supplied text. Provenance records the source, article URL, evidence type and retrieval time. A generic homepage is not an adequate replacement for an issue permalink because stable article identity is derived from that URL.

HTML scripts, styles, hidden templates and control characters are removed. Titles are limited to 300 characters and excerpts to 2,400 characters. Summaries therefore use a bounded excerpt, not the complete newsletter or transcript.

The language check rejects non-Latin-script material. It is a conservative script screen, not a statistical English-language detector: other Latin-script languages can pass, and English text containing non-Latin names can be excluded. Use English sources and English user-provided imports; no translation claim is made.

## Network boundary

Production transport validates all resolved addresses, connects directly to a checked numerical address and uses TLS with the original hostname and a default validating SSL context. It does not use proxy environment settings, forward cookies or authorization headers, or read credential files. Every redirect is revalidated; HTTPS-to-HTTP redirects are rejected.

Limits are 12 sources per batch, 200 entries per feed, 2,000,000 bytes per feed, 200,000 bytes per import, four followed redirects and a 12-second request budget per source. DNS waiting, connection, TLS, headers and body reads are bounded by that budget. A timed-out daemon DNS lookup may finish later but cannot initiate a connection. Sources run sequentially; a batch can take longer than one source timeout. Compressed responses are deliberately unsupported and reported as failures.

Only the first resolved public address is attempted. An unreachable IPv6 or IPv4 address can fail even when another address would work. Live feed availability, rate limits and current permissions have not been tested by the isolated test suite.

## Test evidence

The unittest suite uses fixed clocks, fabricated feed fixtures, fake HTTP responses and denied real DNS/socket calls. It covers RSS/Atom normalization, provenance, safe imports, dates, conservative deduplication, malformed/oversized XML, UTF-16 entity declarations, private destinations and redirects, TLS hostname preservation, response deadlines, HTTP status diagnostics without raw server content, error redaction and partial-source failures. BBC tracking regressions verify that tracked and untracked versions share an identity while preserving updated content and source provenance, and that unrelated hosts retain identically named fields. It does not establish real-world recommendation quality or five days of user evaluation.
