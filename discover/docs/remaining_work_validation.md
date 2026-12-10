# Discover follow-up validation and remaining ownership

This report preserves the original follow-up results. The later [publisher and mobile validation](publisher_quality_validation.md) records the repairs to the EFF and NASA cases below and closes the Chrome mobile-width check.

Reviewed December 9, 2026, Asia/Singapore. This follow-up starts from integrated release `e4f5bb23267f76411c1d9413199c477393becdc1`. All new changes are inside `discover/`; shared host code, teammate functions, dependency files and the team presentation are unchanged in this follow-up. The original [integration record](integration_validation.md) and [hash manifest](integration_verification.json) remain historical evidence for their original release. Use [this follow-up manifest](remaining_work_verification.json) for the newer code and reports.

## Delivered

- Official EFF Updates and NASA feeds replace the example/default/live-check source list. The selected example interests are practical AI/digital tools, science/space, and privacy/security (`AI, science, space, privacy, security`). The user delegated topic selection; this choice is not a measured preference or participant rating. Copy the example profile to use these interests: no-profile fallback interests remain unchanged. Existing private profiles and explicit source arguments override examples and are not migrated automatically.
- RSS/Atom bylines survive in frozen provenance. Reading views and all three evaluation conditions show escaped bylines and applicable publisher/license guidance. No images are collected or rendered by this change. Source availability, content reuse and course acceptance remain separate decisions; see [source access](source_access_decision.md).
- Historical fixed-source collection commands now fail before filesystem/network setup. Their offline `validate` mode and historical captures remain available. This prevents accidental new BBC/Guardian/TLDR collection while their use is on hold; it is not a network-wide filter for arbitrary user profiles.
- A [private offline evaluation form](evaluation_form.md) presents the existing frozen A/B/C comparison and exports observation JSON. Ratings start blank. Synthetic practice downloads force `synthetic=true` and `human_confirmed=false`. It neither calls a model nor supplies human answers.
- A bounded [real-clock scheduling check](scheduling_validation.md) verifies actual due-minute execution and persistence across repeated calls and a separate Python process.

## Current evidence

| Check | Observed result | Limit |
| --- | --- | --- |
| Guarded Discover regression | **224/224 passed**, zero skips | Network denied; technical fixtures are not participants |
| Original host and actual integrated host | **18/21 each**, exactly the same three Windows failures | Two Apple Calendar cases and one POSIX-permission assertion; full host suite is not green |
| Actual team-server HTTP | **108/108 passed**, all four listeners closed | Synthetic isolated data; normal key-loading CLI and the leader's Mac remain unchecked |
| EFF/NASA production collection | **13/13 checks**, 60 received, 26 eligible, five selected, two healthy sources | Actual source timestamps; automated replay/feedback; no recommendation-quality score |
| Actual 21:01 scheduling boundary | **11/11**, followed by **7/7** separate-process restart checks | Artificial input, one real local date, `daily --once`; no midnight, persistent loop or OS startup test |
| Offline form in Chrome | Blank answers and hour 24 rejected; actual JSON downloaded and read back; **9/9 integrity checks** | Synthetic practice only; requested narrow viewport did not take effect, so mobile verification is not claimed |
| Real participant observations | **0** | No five-date comparison, actual plain-model response or measured satisfaction is reported |

The public-feed run occurred at **21:06:40–21:06:42 Singapore**. It verified production parsing/ranking plus reversible feedback and immutable evidence. It fetched only the two selected public feeds, with no credentials or paid API calls. The raw source bodies, databases and synthetic browser export remain local and excluded from Git. Public verification includes hashes and metadata, not full publisher content.

The first combined suite found one obsolete test expecting the example profile to equal the no-profile fallback. The example now deliberately uses the user-delegated interests. The corrected regression verifies those explicit interests, the unchanged fallback interests, and matching sources/timezone; the full 224-test rerun passed. Independent review also closed invalid-hour handling, missing uniform form attribution and historical-collector consistency findings.

## Actual quality failures and rights checks

Passing functional checks does not establish that all five recommendations are independently useful or correctly summarized.

| Observed case | Cause and evidence | Disposition |
| --- | --- | --- |
| Two EFF items cover the same hidden-camera-app study: a blog analysis and a press release | Different URLs, titles and wording survive conservative lexical deduplication. Both appear in the initial live top five. | Unresolved event-level duplicate. Keep the original evidence; do not count this as five distinct news events or tune and rescore the same set as held-out validation. |
| NASA APOD item begins with menus and a generic introduction | The publisher's 356-character RSS description is already flattened boilerplate. The longer encoded feed content has navigation blocks and a separate explanation paragraph. Generic HTML tag removal cannot repair the selected description. | Unresolved excerpt-quality failure. A separate publisher-specific extractor needs its own evaluation; no arbitrary removal, date change or replacement was made to improve this result. |
| APOD-specific third-party rights remain unclear | The NASA feed is broader than news releases; the selected APOD page could not be retrieved by the research tool. No linked image or external media was downloaded. | Do not treat all NASA feed material as public domain. Check this item before using a shared participant/model packet; the feed policy is not blanket item-level approval. |

The two EFF pages expose the expected publisher/bylines and EFF copyright link. The two NASA news releases expose their publisher and article context. These checks support attributed text-only use under the applicable policies, with exceptions retained; they are not a legal or instructor approval. The current technical capture is not a ready-to-share prospective-study packet.

## Reproduce and prepare actual evaluation

Use the existing reviewed environment; no installation is needed for the standard-library Discover component:

```text
python -I -B discover/tools/run_checks.py --suite discover --report data/discover-checks/review-discover.json
python -I -B discover/tools/integration_http_check.py --report data/discover-checks/review-http.json
python -I -B discover/tools/live_check.py --sources discover/sources.example.json --interests AI science space privacy security
python -I -B discover/tools/wall_clock_check.py
```

Each live or scheduling check creates isolated technical state. Never copy that state into the human study. Follow the [prospective protocol](evaluation_protocol.md) to create fresh study state, freeze actual-day inputs, obtain the unchanged-prompt plain-model response and build an unscored packet. Then use the [offline form](evaluation_form.md). Use the three themes above as category names consistently, but rate only categories actually present and report missing coverage.

To review the team app, run `uv run python personal_agent.py serve` in the leader's existing approved environment and open `http://127.0.0.1:8765/discover`. Review the local profile before Refresh and restart both the host and any separate Discover daily process after changes. Discover does not launch the shared morning scheduler or replace Overview's original news source.

## Remaining owners and completion evidence

| Owner | Still needed | Evidence required |
| --- | --- | --- |
| Hoon and leader | Normal startup, permissions and full team flow on the actual demonstration machine; eventual coordinated merge | Actual machine observation and explicit merge record; this branch is not main |
| Hoon, leader and instructor | Approved Reddit access or explicit scope decision; recognition of manual newsletter/transcript inputs | Permitted access or recorded instructor answer; [three concise draft questions](source_access_decision.md#questions-for-the-leaderinstructor-draft-not-sent) are prepared but unsent |
| Hoon and actual participant | Same-context plain-model comparison, ratings, misses and category results across at least five real dates | Original inputs, actual model replies and genuine dated observations; agents cannot substitute for the participant |
| Hoon | Actual date rollover and sustained unattended daily operation | Real before/after-date snapshots and logs; minute-boundary/restart evidence does not close this item |
| Hoon | Decide and validate improvements to semantic duplicate handling and publisher boilerplate | Separate development/evaluation evidence; the two current quality failures remain disclosed |
| Leader and team | Group number, matriculation details, links, complete deck, at-most-four-minute backup video and final assembly | Verified team identity and actual submitted deliverables |

If the first genuine observation occurs on December 9, five dates can run through December 13. Starting on December 10 cannot yield five dates by December 13; report the shortfall rather than backdating. Presentation materials are due **December 10 at 17:00** and final project files **December 13 at 23:59**, using the project's Singapore schedule. The existing team HTML/ZIP and separate local PDFs still describe their pinned earlier integration evidence and need final team assembly. No new PPT, local notes, raw inputs or participant records are added to this PR.

Technical changes are ready for leader review subject to the checks above. Functional readiness, course compliance, main merge and actual submission are separate statuses. No main merge, team message, official submission, paid call or human-study completion is performed by this follow-up.
