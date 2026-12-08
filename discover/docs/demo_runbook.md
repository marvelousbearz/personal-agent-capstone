# Discover demonstration runbook

This is a prepared English rehearsal procedure, not a record of a completed rehearsal. It covers Hoon's component only. The shared integration patch is unapplied.

## Choose and disclose the mode

| Mode | What it demonstrates | Requirement |
| --- | --- | --- |
| Captured real-news replay | Real source evidence, fixed-clock ranking and reversible feedback | The preserved private capture or its backtest preview must exist locally |
| Offline synthetic preview | UI controls, sparse/failure states and interaction mechanics | Only the committed Discover files and an existing reviewed Python runtime |
| Live standalone session | Current public feeds and today's feedback | Working approved feed access on the demonstration machine |

Use an existing reviewed Python 3.12 environment. Do not install dependencies, change OS security settings, apply the shared patch or create an API key for this rehearsal. The shared application's uv/clean-checkout demonstration remains a team task.

## A. Captured real-news replay

Run from the repository root. The following private profile exists in the development evidence and is excluded from Git:

```text
python -I -B discover/tools/replay_preview.py --profile data/discover-backtests/replay-ypn_o2c7/preview
```

Use the loopback URL printed by the process. Each invocation creates a disposable copy. The original capture stays unchanged. Refresh uses the captured Article batch, and the clock stays fixed. It does not collect today's news.

A fresh checkout does not include this private profile. If it is absent, use mode B or arrange permitted local source preparation. Do not publish raw newsletter/transcript bodies or relabel synthetic content as real. Do not overwrite the capture to reset a demo.

## B. Offline synthetic preview

```text
python -I -B discover/tools/preview_fixture.py --state populated
```

The page marks its data as replay/synthetic. Do not open placeholder external story URLs. To inspect another state after stopping the first process:

```text
python -I -B discover/tools/preview_fixture.py --state sparse
python -I -B discover/tools/preview_fixture.py --state errors
```

Run one server at a time. The preview's Python guard permits its loopback traffic. It does not control networking by the browser itself. Stop with Ctrl+C. A port or OS networking error is a failed rehearsal condition, not permission to change the firewall.

## C. Live standalone session

Choose a new, unused demo directory. The example below is reserved for rehearsal and must not contain participant study data. If it already exists, choose a different name instead of deleting it.

```text
python -m discover --data-dir data/discover-demo/rehearsal-01 --timezone Asia/Singapore --interests "AI,technology,science" serve --sources discover/sources.example.json --port 8766
```

Open http://127.0.0.1:8766/discover, then select Refresh sources explicitly. The configured interests here are demonstration settings, not a confirmed participant profile. Actual feed availability and story count may differ from the December 9 capture. Fewer than five eligible articles must remain visible as a sparse result. Missing or stale evidence is not repaired by changing publication times.

Open an original only when its public URL and current source are appropriate for the demonstration. This creates a browser request outside the app's guarded test process. Do not sign in or use private account material.

## 45-second component interaction

This is a target allocation for team planning. It has not been timed by a human presenter.

| Target time | Action | Explain or verify |
| --- | --- | --- |
| 0-8 seconds | Show the mode banner, date, source and selection reason | Say whether this is live, captured replay or synthetic |
| 8-18 seconds | Mark one story Useful, reload | Its preference survives the page reload |
| 18-28 seconds | Skip that story | It disappears and Undo becomes available |
| 28-38 seconds | In captured replay, Refresh, then Undo | Refresh can refill the list from eligible unskipped candidates. Undo restores the original story and prior Useful preference |
| 38-45 seconds | Show the source/exclusion details | Explain the date filter or a source problem without claiming human usefulness |

For live sources, collection can exceed this allocation. Preload the slow source refresh before the slot and perform the fast feedback actions live. If no replacement candidate exists, the list stays smaller. Never promise a replacement for every corpus.

Use [the actual December 9 browser record](backtest_validation.md) as historical evidence of this path, not as proof that the current demonstration machine has passed.

## One hard case to explain

Use the [imported-transcript failure](fresh_input_validation.md#corrected-defect) on slide 3. Explain how the same URL can arrive as full supplied text and later as metadata, why replacement lost evidence, and how explicit reimport differs from feed refresh. Do not deliberately reinstall a faulty old version during the presentation.

The [extreme timestamp regression](../tests/test_ingestion.py) is a second code-level example. Unknown dates stay ineligible while healthy siblings survive. These are reproduced engineering defects with test inputs, not reported harm to a real participant.

## Rehearsal record

Leave the fields below unfilled until an actual run.

- Presenter and observer:
- Actual local date/time and timezone:
- Full code commit:
- Machine and existing Python version:
- Selected mode and source/profile:
- Startup result:
- Feedback and Undo result:
- Actual elapsed time:
- Problems and corrective action:
- Original links checked:
- Stop time:

No recorded video is included. The team's presentation backup video must be at most four minutes and used if the live demo stalls for about 60 seconds. Final Video.mp4 is a separate pure system-use demo of at most five minutes. These are whole-team limits (Spec v2 pp. 2-4), not separate limits for each member. Keep the app available for instructor-chosen requests in Q&A.
