# Independent review of current newsletter and transcript recommendations

Reviewed December 9, 2026, Asia/Singapore. Previous review reports remain historical records. This review concerns current public-source imports, their actual recommendation placement, and preservation of explicit text during a metadata refresh.

## Bounded acceptance

Accepted at the final hashes below. No unresolved P0, P1 or P2 finding was identified within the reviewed follow-up after corrections. The independent guarded Discover run passed **175/175 tests**, with no skips, errors or failures. Nine new independent tests in `tests/test_fresh_input_check.py` cover extraction boundaries, publication evidence, source identity and transcript preservation.

The in-memory integration run passed 18 of 21 original tests. Its two macOS Calendar errors and one Windows POSIX permission-mode failure have exactly the same test identities as the original recorded baseline. This is not an all-green integration claim. All 12 original team-file SHA-256 values still match the audited manifest.

The new review and test file are the reviewer's only edits in this follow-up. Production code and harness corrections were made by their assigned owners. No dependency installation, paid API use, actual credential access, teammate-code edit or commit was performed by the reviewer.

## Actual recommendation result

Both profiles use the predeclared interests `AI`, `technology`, `science`, empty feedback and zero source/topic affinity. No ranking formula, quota, publication age or score was altered to promote the inputs.

| Input | Verified publication time | Focused profile | Mixed BBC/Guardian profile |
| --- | --- | --- | --- |
| [TLDR AI issue dated December 8](https://ai.tldr.tech/p/2026-12-08-tldr-ai) | December 8, 2026, 14:00 UTC | Rank 1 of 2; selected | Rank 7 of 43; not selected |
| [NASA December skywatching video](https://www.youtube.com/watch?v=PEar9X3NBNM), with spoken transcript from [NASA Science](https://science.nasa.gov/solar-system/skywatching/skywatching-tips/whats-up-december-2026-skywatching-tips-from-nasa/) | December 1, 2026, 16:52:01 UTC | Rank 2 of 2; selected | Rank 39 of 43; not selected |

The focused production view truthfully displays **2 of 5 stories** and includes both real items. It establishes eligibility and actual recommendations in a two-input source configuration. It does not establish a complete five-item daily digest. The mixed view selects the ordinary top five; neither imported item is among them. Both remain eligible candidates with no date exclusion.

The reviewer independently recalculated the age/topic score for every recorded candidate in both profiles and reproduced all 45 scores within the recorded six-decimal precision. Sorting by score, publication time and stable ID reproduced the stored order and selected items. The respective input scores are 32.660390 and 18.899302 at the final reference time. The same scores appear in both profiles.

The helper calls the production CLI twice per explicit input, then uses production `generate_digest`, `get_discover_view` and `standalone_document`. It checks the actual source IDs, titles and item count in the rendered HTML. Programmatic Open actions return the original newsletter/video permalinks. This phase verifies generated production HTML and action routing; it does not claim a new human browser usability study or a completed external video playback.

## Findings and corrections

**P1, closed: feed refresh could erase explicitly imported source text.** Article IDs derive from canonical URLs, so the YouTube metadata and its transcript share an ID. Unconditional replacement in `service.ingest` could replace speech with a video description and change its source, kind, hash and retrieval timestamp. The correction retains an existing explicit transcript or newsletter wholesale when same-URL feed/video metadata arrives. Feed health still updates. Metadata-first imports can be upgraded, explicit re-imports still update text, and normal feed updates remain possible.

An independent synthetic regression verifies the collision with actual parser output, successful refresh health, unchanged stored Article and frozen snapshot, and retained transcript text in a newly generated digest. In the final real-source check, refreshing the 15-entry official YouTube feed in a separate preservation database also leaves the stored transcript exactly equal before and after. Extra channel entries are confined to that third database, not inserted into the focused or mixed ranking demonstrations.

**P2, closed: incomplete identity/publication checks in the preparation helper.** The initial extractor checked the root channel and target video ID but could accept conflicting entry identity or multiple publication elements. The final helper requires unique nonempty root and target fields, the expected Atom video ID, video/channel identity, author URI, one original publication time and the exact alternate permalink. It reads `published`, not `updated`. A conflicting Atom ID was the one remaining failure in the first 175-test run; the correction makes the final run pass.

**P2, closed: extraction boundary and XML-declaration gaps.** The newsletter selector now requires the documented `div#content-blocks` rather than any tag with that ID. The feed preparation path accepts UTF-8 input and rejects document-type declarations at the parser level, closing the byte-scan encoding gap. Independent tests cover wrong/missing/duplicate body boundaries, script/style/template exclusion, equivalent aware dates, conflicting/naive/modified-only dates, missing or ambiguous transcript boundaries, unrelated video association, entry/channel/permalink conflicts, duplicate publication/target entries and UTF-16 declaration rejection.

These helper checks are deliberately tied to the selected publisher layouts. They are not a general newsletter scraper or a general YouTube transcript downloader. A future layout change must fail closed and be reviewed.

## Final frozen evidence

Accepted local records:

- `data/discover-input-checks/input-27qyqler/collection.json`
- `data/discover-input-checks/input-27qyqler/fresh-validation-cdfb6457/validation.json`
- `data/discover-checks/fresh_independent_final.json`
- `data/discover-checks/fresh_integrated_final.json`

Collection ran at **02:04:22–02:04:25 Singapore on December 9**; validation used the actual wall-clock reference `2026-12-08T18:04:31.149489+00:00` and finished at 02:04:31 Singapore. This is current-source validation at a real reference time, not an observed midnight rollover.

All six final captures succeeded. Their byte counts and SHA-256 values match independently. All six capture-journal records and all 35 network-journal events exactly match the collection report. The collection SHA-256 is `a95f1e9857a83228bddef3d0c3a8efe181777689c1bab7da09300d813f3e9eaf`; the validation record binds to the same hash. The final actual-input run passed **24/24 checks** and made zero external requests during offline validation.

| Capture | Bytes | SHA-256 |
| --- | ---: | --- |
| TLDR newsletter page | 739379 | `99f45530d386d84af78d732fe90803b15b2705061d99cc67128db63181a63d08` |
| NASA Science transcript page | 309410 | `1a5dcd0a488c445d2b0d55afb0b1943a406c07746b6b132f435bd4ec1bcd6191` |
| Official YouTube feed | 30853 | `44bdbde97c25e2a664d5cc1b06d96027b0ae1f2975f9b896b065880ab3a1c63d` |
| NASA media policy | 319591 | `3c371482ff1f1077669f5cb3de85c2e364ac72956eee6aa966de224d6018dce3` |
| BBC feed | 15597 | `c8f0d9e69c20512d68735d56e2846ed985a74dc7d502df42c7e6cbaa1b832794` |
| Guardian feed | 110795 | `4bb7818d3003a85dc543125a83316b3c17d11aa01dc6b1a6bcfc6066a481e408` |

Newsletter publication is corroborated by `article:published_time` and JSON-LD `datePublished`, both representing December 8 at 14:00 UTC. The selected body is whitespace-normalized publisher text; the original newsletter's header/sponsor content is not presented as newly authored editorial analysis. Its 7,268-byte extracted file matches SHA-256 `8f04165e71feb22941df8b979a1f04351c3a7e5563a06af4d4f3adfc7e464376`.

The NASA page identifies the exact embedded video. Extraction takes its 12 spoken paragraphs between the Transcript and subsequent section headings, excluding figure captions and surrounding page material. The video's exact original publication instant comes from its matching entry in the official channel feed. The 2,331-byte extracted transcript matches SHA-256 `3017b4938589f4e1bf21c234c7fcb466463c55f9d3019c338326c6fe28a3fc93`. Dates are never inferred from retrieval time, a course year, a page URL or the feed's update timestamp.

The earlier attempted JPL endpoint returned HTTP 403 in `input-hzhdnnu2`; it is not counted as a successful source. The final source is the official NASA Science page. Earlier successful preparation runs also remain separate; this acceptance binds only to the final frozen run above.

## Containment and code identity

The wrapper reuses the reviewed fixed-host collection guard. Its only changes to that configuration are the declared publisher resource map, the validation function and the additional wrapper hash. Collection uses reviewed production HTTPS transport; validation reuses captured bytes. Host/address/port restrictions, credential clearing, isolated file bounds, exclusive capture creation and four denial canaries remain in place. No untrusted page script is executed. The guard is Python-level containment around reviewed code, not an OS sandbox; earlier runtime and host-audit limitations remain.

All three collection-code hashes and all eight validation-code hashes match the final files:

| File under `discover/` | SHA-256 |
| --- | --- |
| `contracts.py` | `416b5ec18d99c8dd5c59de087d136e60ec59a15f46e24a8fb8664ecd887d2be5` |
| `ingestion.py` | `ed4f46fd62fd6b4839606145f68d46b1f49a998eb6ec88149f7db8f833c2abee` |
| `service.py` | `12c0d61c79f2768aa1c2794b447835b373ec1ef477461bb636019410e02cc14a` |
| `__main__.py` | `b53854a3e1da652a2743affe27df82ca7631d68187ce70285f4d32f34a14930b` |
| `ui.py` | `ed1669cf7ec45dde3f528def999e475486accaccfefbfeee819bca10310d22bc` |
| `web.py` | `4c29a655f87bbab80dbdb4e6639670fad777fc6e9f2024e0b61290fa2f287dcb` |
| `tools/source_input_check.py` | `6f8160a69513796788628bdeb65dd0ad5c789e556c0fba8f8ab2b288e7e51d08` |
| `tools/fresh_input_check.py` | `25f02a97627fb0c54885889cdb606f89db4ed1051b03d0cfa55ef1c2019e1077` |

Raw publisher material, extracted bodies and databases remain ignored local technical evidence. Hashes establish local consistency, not independent authentication of a participant study. No publisher-wide license claim is inferred from the ability to access a page.

## Remaining boundaries

Both recommendation profiles and the preservation profile remain replay-marked, automated technical data. Human observations and paid API calls are zero. These results establish current input eligibility and honest recommendation behavior in the declared profiles; they do not complete five prospective daily human comparisons, improve the measured usefulness score, establish Reddit access, prove a real day-boundary operation, or apply the leader's integration patch. Those requirements remain separate from this engineering acceptance.
