# Discover architecture and ownership

This describes the Discover-only integration branch. Current test outcomes, independent-review findings and merge conditions are recorded in [integration validation](integration_validation.md); earlier standalone counts do not certify this candidate.

## Data flow

```mermaid
flowchart LR
  A[Public RSS or Atom / permitted local files] --> B[Bounded parsing and URL validation]
  B --> C[Canonical deduplication and provenance]
  C --> D[Private Discover SQLite]
  D --> E[Freshness, interests and bounded feedback score]
  E --> F[Immutable daily digest revision]
  F --> G[Read-only page and evaluation export]
  G --> H[Explicit Open / Useful / Skip / Undo]
  H --> D
```

A page read does not fetch feeds, create the database, generate a digest or complete a scheduled job. A refresh is an explicit mutation. Article parsing preserves publication time separately from retrieval time. Duplicate URLs and exact matches of normalized title plus nonempty excerpt merge provenance; a matching title alone does not merge different URLs with missing excerpts. A newer version can be labeled Updated.

Selection considers the eligible pool, not an arbitrary first 100 rows. Each digest freezes its candidate pool, exclusions, user profile, algorithm version, selected items and generic newest-five baseline. Feedback changes future ranking; existing snapshot evidence stays immutable.

Change labels compare against the previous available digest. Only an immediately preceding local date supports a "since yesterday" claim. First use is labeled as such; a multi-day gap names the actual comparison date.

## Boundaries

| File | Responsibility |
| --- | --- |
| contracts.py | Shared immutable input shapes and algorithm version |
| config.py | Read-only local profile resolution and immutable process settings |
| ingestion.py | Public URL normalization, bounded transport, RSS/RDF/Atom and local imports |
| service.py | Private SQLite state, filtering, ranking, snapshots, feedback and scheduler |
| ui.py | Pure English HTML with scoped styles and native forms |
| web.py | Loopback preview, reusable Discover-only request validation and narrow CSRF-protected actions |
| evaluation.py | Frozen comparison packets, observation validation and aggregation |
| integration.py | Cached bridge and early Discover GET/POST dispatch into the existing team shell |
| __main__.py | Independent CLI |
| tools/build_integration_patch.py | Reproduction and baseline verification of the already-applied Discover-only host patch |

The user's integration authorization permits four narrow host changes: Discover imports, the existing Discover page-content branch and early Discover GET/POST dispatch in `personal_agent.py`. `render()` keeps its existing signature. Its synthetic brief carries `_discover_view` and empty legacy news; the cached Discover GET bypasses the host brief builder. Discover actions use their own three routes and never fall through to legacy `/feedback` or shared brief regeneration. `build_brief`, Overview, shared styles/scripts, other page branches, scheduler, dependencies and teammate files remain protected.

The [patch](../integration.patch) is already applied on `codex/discover-integration`. `git apply --reverse --check discover/integration.patch` checks this state without modifying it; do not apply the patch again. The retained `legacy_news()` compatibility helper is not connected to Overview or the shared morning brief in this scope. Main merge and the demonstration machine remain separate review gates.

## Configuration lifetime

Both CLI and integration use `resolve_settings` to read `<data-dir>/discover-profile.json`. The complete version-1 object contains timezone, one to twelve interests and at most twelve sources. Source IDs are unique, URLs use validated public credential-free HTTP(S), and an empty list supports import-only use. Explicit existing CLI options override a fully validated profile; an absent profile preserves bundled defaults.

The settings object and source records are immutable. Each CLI process reads once; the integrated bridge caches its first result per resolved project root. Restart the host and any Discover preview/daily process after edits. There is no hot reload, shared configuration-schema change or settings endpoint. Invalid configuration returns a Discover-only 503 page without action forms and cannot silently fetch default sources. No database or directory is created by profile loading or a page read.

Removing a configured source stops future collection but does not delete its eligible stored articles. Existing snapshot evidence and feedback remain intact. Changing settings does not rerun a completed scheduled date; an explicit Refresh is available after restart. The original host shell still reads its display-name configuration, and normal host startup still invokes its key loader. The Discover adapter adds neither a separate host-config read nor a paid request.

## Reliability and safety

Public network retrieval uses bounded input sizes, source counts, timeouts and redirects; private or mixed public/private address results are rejected. TLS certificates are verified against the requested host. HTML/XML content is treated as data and escaped in the UI. Error messages do not expose raw credentials or response bodies.

Feedback is snapshot-bound and event-idempotent. Open only redirects to the saved article URL; a form cannot choose an arbitrary redirect. The standalone server binds to 127.0.0.1. Discover-specific validation checks Host/Origin and CSRF, bounds and parses form bodies, and rejects duplicate fields without logging form contents. The integrated host dispatches Discover requests to these helpers before its original parser; unrelated routes keep their existing behavior.

The independent Discover scheduler records its own completion state; browsing cannot suppress its scheduled digest. It is not launched by or connected to the team's shared morning scheduler. Expiring leases must only be completed by their current owner. Source failure preserves prior good results and does not claim freshness. SQLite transactions protect partial writes.

No paid AI use is needed for these paths. The optional plain-model comparison is a separate human evaluation step, using the actual model and response recorded by the evaluator.
