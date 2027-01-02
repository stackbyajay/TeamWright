# TeamWright | Research and engineering observations

**Digest #002** · 13–29 December 2026 and local replay · Reviewed 2027-01-02 IST

Baseline v0.8.13 · Development v0.8.14-dev · Engineering register

**Decision.** Measure repeatable engineering quality before expanding delegation. Use separate checks for correct behavior and completion of every required review. Keep owner approval separate from verification.

The paper dates below are arXiv submission dates. Research figures are author-reported. TeamWright observations come from local tests and simulated requests. No separate AURA release was evaluated.

| ID | Area | Priority | Status | Responsible role | Checkpoints |
| --- | --- | --- | --- | --- | --- |
| D002-01 | Verifier accuracy | P0 | Partial | Verifier | E2, E8 |
| D002-02 | Independent tests | P0 | Partial | Quality lead | E5, E8, E9 |
| D002-03 | Shared findings | P1 | Partial | Engineering lead | T3, T10 |
| D002-04 | Recovery and rollback | P1 | Partial | Coordinator | O5, O6, E10 |
| D002-05 | Durable execution | P1 | Partial | Operator | O3, O6, O10 |

## D002-01 · Verifier accuracy

Observed 2027-01-02 · Source dated 2026-12-29 · [AgenticOps](https://arxiv.org/abs/2612.45715) · Self-tests and peer judgments, p. 11

Only one of 14 implementations that passed self-tests also passed every hidden test. The study covered seven projects.

**Strength** — The isolated practice evaluator checks the inspected source. It now rejects clipping, counter wrap and imprecise ticks. Whole ticks use integer arithmetic even beyond the platform length limit.

**Weakness** — The previous practice suite missed 15 of 20 chosen faults. Small magnitudes and short streams concealed arbitrary limits. A selected challenge set cannot estimate field reliability.

**Open work** — Challenge future verifiers with independently withheld faults before making them decisive. Keep the public practice updates separate from frozen runs.

**Project evidence** — [`tests/test_practice_verification.py`](../tests/test_practice_verification.py) · [`tests/practice_controls.py`](../tests/practice_controls.py) · [`aura/oracles813.py`](../aura/oracles813.py)

## D002-02 · Independent tests

Observed 2027-01-02 · Source dated 2026-12-13 · [Structured Comp-UT](https://arxiv.org/abs/2612.20535) · Abstract, K=8 screening

The authors report 5.2% versus 9.8% false rejection in one matched comparison after separating test roles. Generated checks can still be wrong.

**Strength** — Practice tests check input domains, independent literals, regressions and the path from verification to signoff. A separate lease check vetoes an injected false pass.

**Weakness** — Most practice tasks are single functions. Only one has the additional lease check. A single evaluator can still share a faulty assumption across stages.

**Open work** — Before a new generated test can block work, show that it preserves good implementations, distinguishes a plausible defect and exercises the intended interface.

**Project evidence** — [`tests/test_practice_verification.py`](../tests/test_practice_verification.py) · [`tests/test_signoff813.py`](../tests/test_signoff813.py) · [`tools/lease_check813.py`](../tools/lease_check813.py)

## D002-03 · Shared findings

Observed 2027-01-02 · Source dated 2026-12-28 · [SWE-Xplorer](https://arxiv.org/abs/2612.44936) · Cross-path reconciliation ablation

Combining discoveries at identical code states contributed to one search experiment. Its effect on this project requires a matched trial.

**Strength** — One trusted process reuses a matching observation once. Fresh integration and audit still run. A changed requirement, module, test, role or runtime setting invalidates reuse.

**Weakness** — The prototype shares measured failures only. It has no durable store for validated root causes. Its fixed candidates and synthetic tasks cannot show better model repairs.

**Open work** — Use unseen multi-file work under matched budgets. Measure verified deliveries and regressions first, then tokens, launches and elapsed time. Keep final review independent.

**Project evidence** — [`aura/verified_findings.py`](../aura/verified_findings.py) · [`tests/test_verified_findings.py`](../tests/test_verified_findings.py)

## D002-04 · Recovery and rollback

Observed 2027-01-02 · Source dated 2026-12-27 · [Same Agent, Same Task, Different Outcome](https://arxiv.org/abs/2612.47484) · Run variance and restart replay

The authors found mixed success over repeated runs for 28.4% to 35.6% of task and agent pairs. Replayed restart policies cannot establish a benefit for this campaign.

**Strength** — Review history retains the prior measured failure when a changed candidate introduces a regression. Each attempted test consumes budget.

**Weakness** — There is no demonstrated durable rollback to the last verified candidate after integration or host loss.

**Open work** — Interrupt after patch application and during integration on a disposable host. Verify the last good source, preserve human edits and invalidate stale evidence. Measure repeatability separately.

**Project evidence** — [`tests/test_verified_findings.py`](../tests/test_verified_findings.py) · [`tools/recovery813.py`](../tools/recovery813.py)

## D002-05 · Durable execution

Observed 2027-01-02 · Source dated 2026-12-16 · [Vercel HarnessAgent v2](https://vercel.com/changelog/harnessagent-v2-durable-execution) · Durable execution announcement

Vercel describes crash recovery with a durable backend. The announcement provides no comparative project success rate.

**Strength** — The offline dispatcher records intent separately from receipts. Killing the child after a metered response and before receipt creation leaves the request on hold.

**Weakness** — The transport is simulated. Process death cannot prove remote settlement or recovery across a host reboot.

**Open work** — Reboot a disposable host with an incomplete journal. Require reconciliation without reissuing a request and verify context before resuming.

**Project evidence** — [`tests/test_interrupt813.py`](../tests/test_interrupt813.py) · [`tools/dispatch813.py`](../tools/dispatch813.py)

## Execution log

| Date | Finding | Evidence | Result |
| --- | --- | --- | --- |
| 2027-01-02 | D002-01 | [`tests/test_practice_verification.py`](../tests/test_practice_verification.py) | Public practice at 88acd4d versus the local candidate. False passes fell from 15/20 to 0/20. Both accepted 40/40 valid controls. |
| 2027-01-02 | D002-02 | [`tests/test_signoff813.py`](../tests/test_signoff813.py) | A simulated primary false pass was vetoed by the independent lease cases. |
| 2027-01-02 | D002-03 | [`tests/test_verified_findings.py`](../tests/test_verified_findings.py) | Three fixed two-module jobs used 12 versus 9 test launches at four allowed per job. Both arms retained the same outcomes. |
| 2027-01-02 | D002-04 | [`tests/test_verified_findings.py`](../tests/test_verified_findings.py) | Both arms recorded the same seeded regression. Automatic rollback remains open. |
| 2027-01-02 | D002-05 | [`tests/test_interrupt813.py`](../tests/test_interrupt813.py) | A child process died before persisting the second receipt. Replay held one unresolved request. The count remained two sends. |
| 2027-01-02 | D002-04 | [`tools/repair_demo.py`](../tools/repair_demo.py) | The pinned printer still combines rows. The practice session refused identical and cosmetic repeats and retained both helpers. A synthetic control reached independent review. Model repair remains open. |
| 2027-01-02 | D002-05 | [`tests/test_repair_session.py`](../tests/test_repair_session.py) | Four local process kills preserved the last committed snapshot and spent slot. Host reboot, storage loss and provider settlement remain open. |
| 2027-01-02 | D002-04 | [`tests/test_stage_repair.py`](../tests/test_stage_repair.py) | A deterministic three-stage repair checks predicted intermediate values and confines one edit to the faulty stage. Ambiguity stops submission. Restart preserves the charged attempt. Live model correction remains open. |
| 2027-01-02 | D002-01 | [`aura/stage_review.py`](../aura/stage_review.py) | A separate review can veto a public pass and retain the original source. The supplied independent suite must expose the starting fault. A passing candidate still requires human review. |
| 2027-01-02 | D002-01 | [`tests/test_stream_repair.py`](../tests/test_stream_repair.py) | The stream verifier rejects a copied public suite, holds a veto across restarts and refuses a changed review plan. Inferred intermediate values still need independent verification. |
| 2027-01-02 | D002-04 | [`aura/stream_repair.py`](../aura/stream_repair.py) | The offline stream exercise searches across all three stages using final outputs only. Ties preserve the original. Interrupted submissions and review checks retain their reservations. General model repair and host restart remain untested. |
| 2027-01-02 | D002-04 | [`tests/test_requirement_repair.py`](../tests/test_requirement_repair.py) | An interrupted candidate keeps its single attempt. Reopening preserves the original files on failure. These checks cover a local session only. |
| 2027-01-02 | D002-01 | [`aura/requirement_repair.py`](../aura/requirement_repair.py) | Boundary checks can expose a lost total even when the examples pass. A separate suite must still fail on the original and pass twice on the proposed files. The reader handles a limited set of English counter descriptions. |
| 2027-01-02 | D002-04 | [`tests/test_conversation.py`](../tests/test_conversation.py) | The offline lead reserves a confirmed turn before releasing work. An interrupted release or a repeated confirmation cannot issue another attempt. Inspection is still needed after an interruption. |
| 2027-01-02 | D002-01 | [`aura/conversation.py`](../aura/conversation.py) | The lead compares supported counter descriptions with the supplied examples before attempting a repair. A matching display cannot prove which count must be retained. The lead asks when that information is missing. |
| 2027-01-02 | D002-01 | [`tests/test_local_intake.py`](../tests/test_local_intake.py) | A model can quote a request as its own example and overlook two incompatible instructions. The lead checks source clauses and asks about competing times and retention rules. These checks cover a limited set of English expressions. |
| 2027-01-02 | D002-04 | [`aura/local_intake.py`](../aura/local_intake.py) | Local intake records a request before sending it. After an interruption following a saved response, the loopback test recovered the reading with one POST. A separate customer confirmation is still required. Whole-host recovery remains untested. |
| 2027-01-02 | D002-01 | [`tests/test_engineering_trial.py`](../tests/test_engineering_trial.py) | In the five-goal Qwen2.5 3B pilot, four implementation fields contained file names and one contained prose before code. JSON alone could not tell whether the result ran. The new check rejects all five before a normal handoff. Executable submissions still require independent tests. |
| 2027-01-02 | D002-04 | [`aura/engineering_trial.py`](../aura/engineering_trial.py) | The first two-stage trial stopped when a second result tried to overwrite the plan receipt. Separate stage receipts allowed recovery from the completed journal without a second generation. Loss of the entire host and its journal is out of scope. |

## How to update this record

Record a dated follow-up against the same ID. Cite the new evidence, keep the previous result, and distinguish a local control from a live trial. Close an item only when its stated test has passed. A paper alone changes no architecture score.

The proposed 20-task assessment counts all assignments, including failed or incomplete ones. Targets are 17 correct diagnoses, 16 independently verified repairs and zero accepted regressions, false approvals, duplicate attempts or premature completions. This record authorizes no spending.
