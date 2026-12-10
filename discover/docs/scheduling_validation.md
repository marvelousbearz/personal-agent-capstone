# Real-clock scheduling validation

Observed on December 9, 2026, Asia/Singapore. The bounded check exercised the production `discover.__main__.main` entry point with `daily --time 21:01 --once`, using the actual computer clock. It did not pass `--as-of`, change the system clock or host timezone, start the shared host, install an OS schedule, or leave a background process running.

The real minute boundary and restart checks passed. **The input was synthetic technical replay, not current publisher news or a participant study.** New BBC/Guardian collection was paused for source-policy review before this check; this task made no public-feed request.

## Observed sequence

All times below are December 9 in Singapore (UTC+08:00). The raw reports store timezone-aware UTC timestamps.

| Observation | Actual time | Result |
| --- | --- | --- |
| Initial production CLI call | 21:00:34.875 | `not_due`; no Discover database or fetch |
| Scheduled minute | 21:01:00.000 | The configured due boundary |
| Due production CLI call | 21:01:00.000–21:01:00.119 | `generated`; one completed scheduled row and one snapshot |
| Stored generation timestamp | 21:01:00.007 | `trigger=scheduled`, date `2026-12-09`, `replay=true` |
| Two subsequent CLI calls | 21:01:00.131 and 21:01:00.143 | Both `already_completed`; no further fixture fetch or snapshot |
| CLI in a new Python process | 21:01:13.934 | `already_completed`; same snapshot and exact database bytes |

The initial process, PID `24232`, passed **11/11 checks** in **25.281 seconds**. The separate restart process, PID `32676`, passed **7/7 checks**. Both commands exited with code 0; a subsequent process lookup found neither PID running. Three new harness regression tests passed: next-minute calculation, refusal to imply a midnight rollover, and rejection of every network destination.

The single fixture refresh parsed six artificial articles and selected five. The source status was `ok`, meaning the synthetic RSS parsed successfully. It does not report publisher availability. Repeated and restarted calls retained exactly one snapshot and one `complete` row in `scheduled_runs` for the observed date.

## Isolation and evidence

The helper created a new ignored profile. Production CLI settings, parsing, lease acquisition, digest generation and persisted completion handling ran normally. The harness supplied only a synthetic fetcher and `replay=True` through the existing `refresh_sources` inputs; it passed the actual CLI timestamp and schedule lease unchanged to the original method. This preserves the technical-replay label without supplying a fictitious time. Host configuration, user credentials and existing participant state were not read.

All DNS, outbound connections, listeners, subprocesses and writes outside the isolated profile were denied. Each process passed seven denial probes. Six reviewed-source bytecode-cache read attempts per process were explicitly blocked and fell back to source. No unexpected denied operation occurred. These Python audit hooks are not an operating-system sandbox.

Raw local reports are excluded from Git:

- `data/discover-wall-clock-checks/wall-clock-oabjnd3_/first_report.json` — SHA-256 `cd6caca457e97cde1b7c3673b627ef26d98ef289b1fc5d81712ff66bd7ed23d0`.
- `data/discover-wall-clock-checks/wall-clock-oabjnd3_/restart_report.json` — SHA-256 `d6d1b8fc991ba983953425a63c59f7fe1b8a9c7be63a828ec8dae44a58b349e9`.

The reports bind the production CLI, configuration, contracts, ingestion, service, source example, guard and validation-helper hashes. Those files matched before and after each observed phase and in the final read-back. The restart report additionally binds the first report's hash. The database remained byte-identical through the repeated calls and new-process check. An earlier successful 20:56 observation is retained separately; this final rerun binds the subsequent reviewed ingestion and source-example changes.

## Reproduction

Use an existing reviewed Python environment from the repository root:

```text
python -I -B discover/tools/wall_clock_check.py
```

It prints the new profile and target minute, waits for the actual boundary, then exits automatically. The first phase has a 120-second bound; the normal synthetic path needs at most the next minute plus processing. Launching in the final two seconds of a minute produces an explicit retry instruction. A target that would cross midnight is rejected instead of being reported as observed rollover.

After the first process exits successfully, start a new process with its exact printed profile:

```text
python -I -B discover/tools/wall_clock_check.py --resume data/discover-wall-clock-checks/wall-clock-PRINTED_SUFFIX
```

Resume on the same local date. Reports are created without overwriting existing evidence. No API key, live-source permission or installation is needed for this synthetic check.

## What remains unverified

- **Actual Singapore calendar-date rollover remains open.** This check crossed a minute boundary within December 9; it did not wait through midnight or observe a second real date.
- It invoked production `daily --once` repeatedly. It did not run the persistent CLI's 30-second loop, test unattended login startup, sleep/wake recovery, multi-day uptime or the leader's actual demonstration machine.
- Exactly-once evidence is limited to the observed completed date, repeated calls and process restart. It is not a claim about every crash, concurrency or failure scenario; existing controlled tests cover additional lease and retry cases separately.
- Real source access, source-policy decisions and continuous fresh-input availability are separate gates. This check performs zero network requests and cannot establish them.
- No human preference observations, plain-model comparison, five-day study, shared morning-brief integration, final submission or main merge is established.
