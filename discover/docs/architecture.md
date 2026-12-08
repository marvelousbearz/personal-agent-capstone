# Discover architecture and ownership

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
| ingestion.py | Public URL normalization, bounded transport, RSS/RDF/Atom and local imports |
| service.py | Private SQLite state, filtering, ranking, snapshots, feedback and scheduler |
| ui.py | Pure English HTML with scoped styles and native forms |
| web.py | Loopback preview and narrow CSRF-protected action adapter |
| evaluation.py | Frozen comparison packets, observation validation and aggregation |
| integration.py | Cached bridge into the leader's application |
| __main__.py | Independent CLI |
| tools/build_integration_patch.py | Unapplied patch generation from the reviewed baseline |

Only new files under `discover/` are delivered. The patch proposes changes to `personal_agent.py` imports and the functions `build_brief`, `render`, and `serve`. No shared file has been modified. The shared calendar, inbox, learning, life-admin, configuration, database schema and scheduler remain owned by their existing maintainers.

## Reliability and safety

Public network retrieval uses bounded input sizes, source counts, timeouts and redirects; private or mixed public/private address results are rejected. TLS certificates are verified against the requested host. HTML/XML content is treated as data and escaped in the UI. Error messages do not expose raw credentials or response bodies.

Feedback is snapshot-bound and event-idempotent. Open only redirects to the saved article URL; a form cannot choose an arbitrary redirect. The standalone server binds to 127.0.0.1, validates Host/Origin and CSRF, limits form sizes and does not log form contents.

The independent scheduler records its own completion state; browsing cannot suppress the morning digest. Expiring leases must only be completed by their current owner. Source failure preserves prior good results and does not claim freshness. SQLite transactions protect partial writes.

No paid AI use is needed for these paths. The optional plain-model comparison is a separate human evaluation step, using the actual model and response recorded by the evaluator.
