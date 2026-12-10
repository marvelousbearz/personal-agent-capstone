# Leader handoff

Hoon owns Discover, the Track 1 Module B news and social digest. Start with the [latest follow-up validation](remaining_work_validation.md), [integration validation](integration_validation.md), [component README](../README.md), and [English engineering materials](submission_materials.md). The [pre-PR responsibility audit](pre_pr_review.md) preserves the earlier standalone release and must not be read as the current integration result. Full course completion and actual human evaluation remain unestablished.

Hoon's personal PowerPoint, slide copy, speaker notes and presentation-only reviews remain in a separate local handoff. The authorized shared HTML/ZIP contribution updates only Discover slides 10 and 11; the other 13 slides and common styles/scripts are preserved. Separate local review PDFs remain outside Git. This follow-up changes no presentation file.

## Authorized scope and current behavior

The user authorized a separate `codex/discover-integration` branch after the leader permitted connecting the owned module while protecting other members' functions and the framework. The original host source baseline is `4ba4af338f0fbfec2bf5f794a2cdb7435d38bb8b`; subsequent upstream presentation additions do not change that host source.

Host changes are limited to four areas: Discover imports, the existing Discover page-content branch, early Discover GET dispatch and early Discover POST dispatch. The shared renderer signature, Overview, brief builder, scheduler, dependency files and other owners' handlers are preserved. The working tree's [integration.patch](../integration.patch) reproduces the already-applied connection. **Do not apply it a second time.** Reverse applicability can be checked without changing files:

```text
git apply --reverse --check discover/integration.patch
```

The integrated page is `/discover` on the existing team server. Reading it uses cached Discover data. Refresh, Open, Useful, Skip and Undo stay within Discover routes and its separate SQLite state. Discover actions bypass the legacy news-feedback and shared brief-rebuild paths. The page keeps the existing team shell; it does not replace Overview's old news source or connect Discover to the shared morning scheduler.

Normal `personal_agent.py serve` startup still calls the team's key loader, and the shared renderer still reads the display-name configuration. Those original behaviors are unchanged. Discover itself makes no paid API requests. Credential-free integration checks start the actual server handler with synthetic host paths, without invoking that normal CLI startup.

## Configure and reproduce

1. Review the actual branch diff and [validation record](integration_validation.md) against the current main revision. A conflict-free GitHub status alone does not establish working integration.
2. In the existing approved demo environment, run `uv run python personal_agent.py serve` and open `http://127.0.0.1:8765/discover`. Use `python -m discover serve` only when the independent port-8766 preview is intended.
3. Copy `discover/profile.example.json` to ignored `data/discover-profile.json`. Set version `1`, the intended timezone, one to twelve interests, and at most twelve permitted sources. An empty source list enables import-only operation. Full validation and precedence rules are in the [README](../README.md#discover-profile).
4. Restart the team app and every Discover preview/daily process after editing the profile. Settings are read once per process; no hot reload exists. Explicit existing CLI options override the profile only for that invocation. Keep host and Discover date expectations consistent.
5. If a daily digest is needed, separately keep `python -m discover daily --time 07:30` running against the same data directory. The team's scheduler does not launch it. Removing a source stops future collection but does not delete eligible stored articles. A settings change does not rerun an already completed scheduled date; manual Refresh generates with the new settings.
6. Exercise current source refresh, feedback, date labels, restart, empty/failure states and navigation on the actual demonstration machine. Preserve the known platform limits and any unverified results. Coordinate any eventual merge and required group notice separately; this handoff sends no message and does not merge main.

Malformed Discover settings fail closed: the integrated page returns 503 with a fixed configuration explanation and no action forms; actions cannot fall back to bundled fetching. Fix the profile and restart. Saved data is preserved.

## Evidence boundaries

The standalone component includes bounded RSS/RDF/Atom ingestion, explicit newsletter/transcript imports, conservative deduplication, source-grounded excerpts, explainable ranking, immutable snapshots, prior-date comparisons and reversible local feedback. Its independent daily process has leases, retries and failure retention. Actual integrated results and independent-review findings are recorded separately in [integration validation](integration_validation.md).

Historical evidence at the pre-PR release records **177/177** guarded Discover tests and **87/87** captured-corpus replay assertions. The old proposed integration ran in memory and passed **18/21**, with three pre-existing Windows failures. These numbers are not new results for the applied host integration. Current verification uses the actual on-disk host, a separately reconstructed pinned baseline and a real same-server HTTP path.

Earlier source checks verified BBC/Guardian, a dated TLDR issue and a NASA transcript. Both imports appeared in a focused two-item view; their mixed-pool ranks were 7 and 39 among 43, outside the top five. No forced placement or invented date was used. [Earlier browser evidence](backtest_validation.md) covers Useful, Skip, refresh, Undo and original-article navigation at its dated release. Actual participant observations remain zero.

## Remaining owners

| Owner | Task | Completion evidence |
| --- | --- | --- |
| Hoon + leader | Review the scoped integration and target-machine behavior; coordinate an eventual merge | Final diff, current validation, target-machine user path and required group notice |
| Hoon + leader | Resolve Reddit access and acceptance of permitted manual newsletter/transcript imports | Working permitted source or explicit course-approved scope decision |
| Hoon | Maintain recurring current inputs and reproduce the demonstration | Source/date checks, consistent profile and reproducible commands |
| Hoon + participant | At least five actual daily comparisons with generic and plain-model outputs | Frozen inputs, actual model replies, ratings, important misses and category results |
| Hoon + team | Complete contributions, tools, analyzed failures, slides and demo evidence | Final team documents and accessible repository/demo links |

Use the [English checklist](five_day_evaluation_checklist.md), [blank record](five_day_evaluation_record.md), and [evaluation protocol](evaluation_protocol.md). Start with fresh study state and separate completed observations from unscored packets. Five simulated dates do not replace five actual dates.

## Known limits

- Approved current Reddit access is not implemented or verified. Parsing a feed format does not establish access to that named source.
- TLDR/NASA technical preparation helpers extract fixed public HTML before local import. Accessibility does not prove permission or acceptance under the course's official-API/RSS wording.
- Ranking is deterministic and summaries are source excerpts. The team must demonstrate its overall agent and actual plain-model comparison separately.
- The previous Windows baseline had two macOS-only Apple Calendar failures and one POSIX-permissions assertion. Compare fresh baseline/candidate results; do not call 18/21 a fully passing suite or treat an additional failure as pre-existing.
- The host's broader request handling, startup, scheduler and other modules remain their owners' responsibility. An isolated Discover check does not verify Apple Calendar/JXA or the leader's actual Mac setup.

## Prepared coordination message - not sent

> Discover is connected to the team app on a separate integration branch. The host changes are limited to the Discover page and its request dispatch; Overview, the shared brief/scheduler and other modules are preserved. Please use the integration validation record for the actual test results and merge conditions. The profile is local and requires restarting both the app and any Discover daily process after edits. Actual five-day human comparisons, approved Reddit access, source-policy decisions and final team deliverables remain open.

Keep keys, private inputs, raw captures and participant state out of Git. Technical evidence is not a professor's grade or complete capstone acceptance.
