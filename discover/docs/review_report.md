# Discover release review

Historical initial-release review for `aac5b04`. The 132-test and internal-score figures below describe that release, not the latest code or a professor's grade. See the [current pre-PR audit](pre_pr_review.md), [later source validation](fresh_input_validation.md), and [direct-use review](reviews/backtest_review.md). Reddit feed-format parsing did not establish working Reddit access; the later verified RSS retirement remains an unmet source requirement.

**Orchestrator decision: accepted for controlled component handoff.** All identified in-scope P1/P2 findings were corrected and retested. The independent engineering assessment is **92/100**, using the explicit internal rubric in [the independent review](reviews/independent_review.md). This is not a predicted course grade or a statement that the whole capstone is complete.

## Delivered behavior

- Public RSS/RDF/Atom format ingestion and YouTube metadata; separate permitted newsletter and transcript imports. Working Reddit access was not verified in this initial release.
- Conservative deduplication, source provenance and publication-date validation.
- Explainable personalized top-five selection, accurate prior-day comparisons, feedback and Undo.
- Private SQLite storage, immutable evidence snapshots and owner-bound daily scheduler leases.
- English responsive UI and independent loopback preview.
- Prospective evaluation packets with frozen evidence, neutral model inputs, strict denominator checks and explicit real-user requirements.
- An unapplied leader integration patch and scoped handoff instructions.

## Verification evidence

| Check | Observed result |
| --- | --- |
| Final Discover suite | **132/132 passed**, no failures, errors or skips; Python 3.12.16 |
| Independent reviewer run | **131/131 passed**, including 23 independent adversarial tests; before the final response-header regression was added |
| Unchanged team suite | 18/21 passed on Windows; two macOS-only Calendar errors and one POSIX permissions assertion failure |
| Proposed integration in memory | Same 18/21 result and exact same three failing test names; no additional regression |
| Original files | All 12 audited files remain byte-identical; original tracked diff empty |
| Leader patch | `git apply --check discover/integration.patch` passed; patch remains unapplied |
| Actual populated HTTP smoke | 14 checks passed, including GET purity, Host/Origin/CSRF handling, Useful, Skip, Undo and saved-URL redirect |
| Empty, sparse, source-error and stale HTTP states | 8 checks passed for each state |
| Chrome native form behavior | Skip reduced five stories to four; Undo restored the story and five-item count |
| Visual/keyboard check | Desktop and 390 x 844 mobile inspected; no observed horizontal overflow; labelled keyboard focus |
| Paid models and private integrations | No calls; no real mailbox/calendar/key access; no real study ratings generated |

Raw local test reports are under ignored `data/discover-checks/`. A portable summary is saved in [verification.json](verification.json). Synthetic fixture reports are development evidence only. Visual checks covered the populated page; the other states were checked with real loopback HTTP and renderer tests, not claimed as separate human visual inspections.

## Defects found and corrected

The independent report records 12 individually reproduced findings: altered evaluation source identity/baseline order; expired scheduler ownership; erased replay lineage; treatment leakage into plain-model prompts; shared mutable packet data; inconsistent timestamp/version boundaries; invalid category types; unhandled CLI setup errors; malformed CSRF tokens; omitted default future-time checks; duplicate category denominators; and native-browser form rejection.

The final browser defect was particularly material: `Referrer-Policy: no-referrer` caused valid native POST requests to be rejected. Changing it to `same-origin` preserved the local form origin while retaining cross-site referrer privacy. This was verified in Chrome after the correction and covered by a response-header regression test. Host-context hidden fields were also restored without modifying the team's original tests.

One synthetic source-error smoke run encountered Windows WinError 10053 while the client sent a body to an intentionally rejected Origin request. The smoke request now uses an empty body for that rejection check; the source-error state subsequently passed all eight checks. This does not change production origin acceptance.

The 12 engineering findings are actual development failures with reproduction evidence. They are not twelve real-user study failures. The final team evaluation should distinguish these categories and consolidate failures honestly.

## Security and execution scope

The source checkout was pinned and reviewed before execution. No new dependency or external software was installed. The existing bundled Python ran the tests with cleared credentials, disposable files and Python audit guards. Ordinary test networking was denied. The separate synthetic preview allowed only its single loopback port and verified denial canaries. The initial managed sandbox blocked loopback; the same guarded command then ran with narrowly approved escalation. No firewall or protection setting was changed.

These are Python-level controls, not an operating-system sandbox or host-wide packet capture. Defender/firewall/update visibility and vulnerability-source coverage were incomplete in the earlier audit; the bundled OpenSSL has later fixes. This review does not clear the original application for real credentials or certify the host fully patched. Browser traffic is outside the Python guard; no external story link was followed during verification.

## External completion gates

1. Leader reviews/applies the patch and validates the complete app on the demonstration machine.
2. Hoon checks configured live source availability under the approved runtime/network conditions, supplies permitted real inputs, and records actual source failures.
3. One consenting participant completes genuine daily comparisons on at least five distinct local dates, including important misses and the actual plain-model output.
4. Team prepares the complete submission, presented slides, reflection and contributions.

If real daily collection begins December 9, five dates are possible only December 9–13. Slides due December 10 and the December 11 presentation must report interim counts. No grade or completed-course claim follows from the engineering score.

No push, merge, external message or submission is part of this local release.
