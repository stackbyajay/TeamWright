# TeamWright | Research and engineering observations

**Digest #001** · 25–31 December 2026 · Reviewed 2027-01-01 IST

Baseline v0.8.12 · Development v0.8.13 · Engineering register

**Decision.** Measure repeatable engineering quality before expanding delegation. Use separate checks for correct behavior and completion of every required review. Keep owner approval separate from verification.

The paper dates below are arXiv submission dates. Research figures are author-reported. TeamWright observations come from local tests and simulated requests. No separate AURA release was evaluated.

| ID | Area | Priority | Status | Responsible role | Checkpoints |
| --- | --- | --- | --- | --- | --- |
| D001-01 | Independent verification | P0 | Partial | Verifier | E2, E8 |
| D001-02 | Complete all required roles | P0 | Partial | Orchestrator | O4, O10, T1 |
| D001-03 | Recovery after a changed checkout | P1 | Open | Runtime maintainer | O5, O6 |
| D001-04 | Delegation and routing | P1 | Deferred | Engineering lead | E10, T6, T10 |
| D001-05 | Handoff time and billing | P1 | Open | Runtime maintainer | O7, O9 |
| D001-06 | Output reuse and incorrect reference predictions | P0 | Closed | Verifier | E2, E8 |

## D001-01 · Independent verification

Observed 2027-01-01 · Source dated 2026-12-28 · [What Agent Benchmark Scores Miss When Tools Are Repaired](https://arxiv.org/abs/2612.44186v1) · §§4.1–4.2, Table 2

Of 40 corrected bookings, 38 kept the same score. Only 180 of 312 traces qualified for this analysis. The definition of a correct booking mattered.

**Strength** — Each assignment has hand-calculated controls. The evaluator checks these examples against the reference as well as the submitted function.

**Weakness** — Two calculations that use the same reference can agree on an incorrect answer. The controls cover selected inputs only.

**Open work** — Add an independently derived control whenever review exposes a missed edge case. Check whether the control rejects a faulty reference and a faulty submission.

**Project evidence** — [`tools/digest813_checks.py`](../tools/digest813_checks.py) · [`tests/test_lease_check813.py`](../tests/test_lease_check813.py)

## D001-02 · Complete all required roles

Observed 2027-01-01 · Source dated 2026-12-30 · [ProtoGuard](https://arxiv.org/abs/2612.48936v1) · Appendices I–J, Tables 17–19

In the React experiment all 30 local-contract trials passed task checks, but 16 stopped early. Both enforced variants finished all 30 protocols. The extra completion effect of scheduling was statistically uncertain.

**Strength** — The replay gate requires independent readings of the diagnosis, a measured repair and a lead acknowledgment before owner review.

**Weakness** — The caller supplies the reader identities. A matching digest alone cannot authenticate a reviewer.

**Open work** — Block self-review, duplicates, obsolete evidence and early completion. Require a distinct verifier, reconciled counts and final lead acknowledgement before owner review. Test these rules again on a live workflow.

**Project evidence** — [`aura/protocol813.py`](../aura/protocol813.py) · [`tests/test_signoff813.py`](../tests/test_signoff813.py)

## D001-03 · Recovery after a changed checkout

Observed 2027-01-01 · Source dated 2026-12-28 · [HandoffHarness](https://arxiv.org/abs/2612.44234v1) · Tables 2 and 11

Recovery increased from 57.48% to 68.15% in 1,397 matched, assessable mobile agent–task pairs out of 2,600 possible. The study did not test engineering worker crashes.

**Strength** — The local runtime records reservations and blocks duplicate issues after an ambiguous outcome. Existing recovery tests distinguish an unused slot from an uncertain request.

**Weakness** — A restarted process can still hold evidence for an older checkout. Local interruption tests cannot establish recovery after a host rollback.

**Open work** — Interrupt work, edit source, verifier or configuration, then reopen from disk. Invalidate affected approvals, preserve the edit and spent slots, and show zero repeated requests. Report unresolved cases separately.

**Project evidence** — [`tools/recovery813.py`](../tools/recovery813.py) · [`tests/test_interrupt813.py`](../tests/test_interrupt813.py)

## D001-04 · Delegation and routing

Observed 2027-01-01 · Source dated 2026-12-30 · [Beyond Model Selection, CATOM](https://arxiv.org/abs/2612.47866v1) · Tables 2–3 and evaluation runs

Against the stronger model alone, four configurations across two benchmarks cost less in every setting, while four settings lost accuracy. The evidence-only handoff comparison used one model pairing.

**Strength** — The role-specific packets keep diagnosis and repair separate. The developer gets the original task and public example without reviewer suggestions.

**Weakness** — A successful repair alone cannot establish a team advantage. A matched solo comparison is still needed.

**Open work** — Qualify 20 fresh assignments first. Then compare solo and team runs on the same unseen tasks with equal limits, blinded grading and failed calls included in cost per verified repair.

**Project evidence** — [`tools/qualify813.py`](../tools/qualify813.py) · [`docs/engineering-qualification.md`](../docs/engineering-qualification.md)

## D001-05 · Handoff time and billing

Observed 2027-01-01 · Source dated 2027-01-01 · [TeamWright request accounting tests](../tests/test_journal813.py) · Nonfinal usage and missing state

An interim token count can arrive before a request finishes. Treating it as the final charge can release more work while the true cost remains unknown.

**Strength** — The offline dispatcher keeps provisional token counts separate from the confirmed subtotal and holds unresolved requests.

**Weakness** — A gap between request timestamps can include queuing, communication, review and preflight. The elapsed time alone cannot distinguish them.

**Open work** — Record delivery, acknowledgment, review, preflight and dispatch times separately. Include thinking tokens and input overhead. Reconcile final charges before allowing more work.

**Project evidence** — [`tools/dispatch813.py`](../tools/dispatch813.py) · [`tests/test_journal813.py`](../tests/test_journal813.py) · [`tests/test_signoff813.py`](../tests/test_signoff813.py)

## D001-06 · Output reuse and incorrect reference predictions

Observed 2027-01-01 · Source dated 2027-01-01 · [TeamWright verifier regression checks](../tools/mutation813.py) · Reusable outputs and a boundary case

A function can return the expected values while reusing one mutable list. A competing explanation can also have an incorrect prediction.

**Strength** — The tests retain returned lists and check a competing prediction with a separate calculation.

**Weakness** — Value checks alone miss an alias that lets a later call change an earlier result. A reference prediction can also be incorrect even if it selects the same probe.

**Closure** — Closed for the examples tested. Repeat both checks after changing the comparator or fixtures.

**Project evidence** — [`tools/mutation813.py`](../tools/mutation813.py) · [`tests/test_digest813.py`](../tests/test_digest813.py)

## Execution log

| Date | Finding | Evidence | Result |
| --- | --- | --- | --- |
| 2027-01-01 | D001-01 | [`tools/digest813_checks.py`](../tools/digest813_checks.py) | The independent controls rejected 20 deliberately incorrect reference calculations and 20 defective starters. Each injected error targeted one separate hand-calculated example. Untested errors can still escape. |
| 2027-01-01 | D001-02 | [`tools/digest813_checks.py`](../tools/digest813_checks.py) | The replay gate rejected 35 invalid histories and withheld completion at 10 incomplete stages. One complete fixture reached owner review. Reviewer authentication remains a separate requirement. |
| 2027-01-01 | D001-03 | [`tools/recovery813.py`](../tools/recovery813.py) | Twelve local child processes were interrupted. Eight modified fixtures required replanning, two uncertain attempts stayed spent and two intact checkpoints resumed. No simulated request was repeated. A live service restart remains untested. |
| 2027-01-01 | D001-04 | [`tools/qualify813.py`](../tools/qualify813.py) | The public practice set groups 20 examples in two balanced panels. The original programs in this teaching set failed 7,031 of 10,343 checks. These are offline baselines. |
| 2027-01-01 | D001-05 | [`tests/test_journal813.py`](../tests/test_journal813.py) | In simulated requests, a provisional response blocked further dispatch. A missing journal produced an unknown status instead of a zero charge. |
| 2027-01-01 | D001-06 | [`tools/mutation813.py`](../tools/mutation813.py) | The checker rejects reuse of a returned list. A capped offset prediction agrees with a separate calculation. |

## How to update this record

Record a dated follow-up against the same ID. Cite the new evidence, keep the previous result, and distinguish a local control from a live trial. Close an item only when its stated test has passed. A paper alone changes no architecture score.

The proposed 20-task assessment counts all assignments, including failed or incomplete ones. Targets are 17 correct diagnoses, 16 independently verified repairs and zero accepted regressions, false approvals, duplicate attempts or premature completions. This record authorizes no spending.
