# Discover captured-news replay and direct-use validation

## Results on December 9, 2026

The final independent run passed **87/87 replay assertions** and **175/175 regression tests**. The orchestrator then passed **21/21 HTTP checks**, **6/6 evidence-binding checks**, and **4/4 preview containment probes**, and directly operated the Chrome UI. No production defect was found in this cycle. Two P2 gaps in the verification tools were corrected: incomplete candidate-coverage checking and insufficient binding between the browser database and its source manifest. See the [independent review](reviews/backtest_review.md) and [machine-readable evidence index](backtest_validation.json).

| Controlled Singapore date | Eligible | Excluded | Selected | Overlap with newest-five baseline |
| --- | ---: | ---: | ---: | ---: |
| December 9 | 43 | 11 | 5 | 4 |
| December 10 | 42 | 12 | 5 | 3 |
| December 11 | 42 | 12 | 5 | 2 |
| December 12 | 42 | 12 | 5 | 3 |
| December 13 | 41 | 13 | 5 | 3 |

All 54 original articles are accounted for on every date. Expected eligibility, exclusion reasons, scripted feedback, scores and both ranking orders are calculated independently from the original corpus. Later dates contain no newly collected stories. The changing overlap follows deliberate technical feedback and expiry; it is not a usefulness score.

Direct browser observations confirmed ten steps: the replay banner and five-item view; Useful selection; persistence after reload; Skip reducing the visible list to four; Refresh replacing the skipped story and restoring five; Undo restoring that story and its earlier Useful preference; expansion of the eleven age exclusions; Open navigation to the matching Guardian article; return navigation with working controls; and Undo clearing Useful. The original article's visible heading and publication date matched the captured evidence. The browser's public article request was outside the offline Python guard; no login, account action or paid call was involved.

The browser used a disposable copy of `data/discover-backtests/replay-bf8n47b6/preview`. Its HTTP evidence is `data/discover-checks/replay-preview-k1km3is5/replay_http_smoke.json`; its separate browser record is `browser_validation.json` in that directory. The source database, captured batch, source manifest and executed code remained unchanged after browser use. The preview server and temporary browser tab were stopped after verification.

## Scope

The user requested direct assistant operation and backtesting of Discover. This cycle uses the real public-source capture from December 9, 2026 in Singapore, then advances a controlled clock through five local dates. It does not claim five observed historical news archives, five days of deployed operation, or human usefulness ratings.

The corpus contains BBC and Guardian feed evidence, the December 8 TLDR AI issue, and the NASA December skywatching transcript tied to its official YouTube publication timestamp. Source bodies remain private under ignored `data/`. Publication and retrieval timestamps are preserved. The reference interests `AI`, `technology`, and `science` are technical test settings, not a participant's confirmed interests.

Only Discover files are in scope. Existing teammate files, shared dependencies and the host integration are unchanged. There are no model calls or API charges in this cycle.

## Reproduce the technical replay

Use the existing reviewed Python environment from the repository root. The captured source profile must already exist; these commands do not collect or download sources.

```text
python -I -B discover/tools/backtest_check.py --input-profile data/discover-input-checks/input-27qyqler
python -I -B discover/tools/replay_preview.py --profile data/discover-backtests/<reported-run>/preview --http-only
python -I -B discover/tools/replay_preview.py --profile data/discover-backtests/<reported-run>/preview
```

Replace the reported run placeholder with the actual path printed by the backtest. The browser server prints its loopback URL. Each invocation copies the preview state into a new disposable profile, preserving the backtest evidence. It runs the production web actions and rendering with a fixed clock and captured-input refresh adapter. The page explicitly identifies replay and simulated source checks. Refresh does not retrieve new articles.

The replay harness denies network and subprocess calls. The preview permits only its selected loopback port. Both clear inherited credentials and limit file access. These are Python audit guards, not operating-system sandboxes; the server guard does not constrain a separately launched browser. HTTP checks inspect Open redirects without following them. Native browser navigation is recorded separately.

## What the checks mean

- The unchanged corpus across five controlled dates verifies state transitions, ranking, expiry and comparison baselines. It cannot measure future source availability or actual daily coverage.
- Real capture timestamps prevent selection before evidence was retrieved. Dates must not be rewritten to manufacture historical availability.
- Deliberate new-story/content-change perturbations belong to separately labelled simulated scenarios. They are not new publisher observations.
- Open, Useful, Skip and Undo actions are automated technical feedback. They must never enter a human study profile or be converted to satisfaction ratings.
- Ranking consistency and baseline overlap describe mechanics. They do not establish superior usefulness, novelty or a professor's grade.

## Human evaluation remains separate

The [English checklist](five_day_evaluation_checklist.md) and [blank daily record](five_day_evaluation_record.md) are prepared for genuine future observations. Their answers and checkboxes remain blank. Use the [evaluation protocol](evaluation_protocol.md) with a fresh study profile, the same consenting participant, five actual local dates, frozen Discover/generic/plain-model outputs, and the person's own ratings.

The technical replay does not satisfy that human-evaluation requirement. Leader integration, the actual demonstration-machine run, recurring source availability and approved Reddit access or course clarification also remain separate tasks.
