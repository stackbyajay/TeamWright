# TeamWright adoption checklist

**v0.8.43 · Revision 1 · 2 January 2027**
Owner approval remains separate from technical review. This checklist tracks the behavior we want from each reference. It does not award points for installing software or adding tests.

## Progress

A checked item has met its stated scope. An unchecked item names the remaining test or decision. The version is the target iteration. Evidence always describes TeamWright unless labelled upstream.

| ID | Target | Decision and acceptance test | Evidence or remaining work |
|---|---|---|---|
| PS1 | 0.8.37 | [x] Interrogate and TDD. Record an executable prediction before the edit and independently reproduce it on the draft, known fix and revision. | [Probe tests](../tests/test_review_probe.py) cover a repair, an unchanged control, a missed defect and a bad assertion. |
| PS2 | 0.8.37 | [x] Attack the premise. Test an assumption with an independent calculation after repeated misses. | [Review guidance](../skills/engineering/probe-review.md) exposed a previously missed rounding error on a replay. TW1 demonstrated bounded repair with public counterexamples. Broader lesson transfer remains open under R45. |
| PS3 | 0.8.38 | [ ] Swarm. Compare agent and human task splits under identical total limits. | The [pilot](arena.md) compared a planner with a fixed split. One of two planner teams delivered. A malformed function blocked the other. A later human split delivered two of two on the same tasks. A prospective blind comparison is still open. |
| PS4 | 0.8.38 | [x] Arena. Compare multiple proposed solutions, then verify the combined change. | [A controlled test](../tests/test_arena.py) combines two failing proposals into a passing result. The pilot retained both proposals and charged reviewers. Two results matched a single proposal and tied solo. No ranked win. |
| PS5 | 0.8.40 | [x] Correct. Guard against partial or invalid passing test inventories at adoption qualification. | [Retained inventory](retained-inventory-840.md) reconstructs two documented verification fault classes and rejects a new same-count substitution. Valid unchanged and additive inventories pass. The full pinned release gate must pass before advancement. |
| PS6 | 0.8.42 | [x] Create verification skill. Validate the delivered application through the recipient's actual workflow. | [Independent installed verifier](recipient-verification-842.md): two new packages passed; a third producer-passing broken package was held. Six focused tests passed. |
| N1 | 0.8.37 | [x] Noodle scheduling scenarios. Preserve review ownership, reject duplicate submission and integrate once after reopen. | [Three Python tests](../tests/test_noodle_contracts.py) exercise the existing queue. |
| N2 | 0.8.41 | [x] Compare Noodle scheduling and isolated worktrees with the local queue. | [Matched comparison](noodle-comparison-841.md): five probes per arm using real scheduler/queue and scripted worker transport. Upstream loop passed; one upstream worktree default-branch discovery failure retained. Different cancellation, dependency and merge boundaries; no speed or superiority claim. |
| PC1 | 0.8.39 | [x] Paperclip per-task model and effort. Bound escalation to one approved job. | [Task tests](../tests/test_task_adoption839.py) check one explicit local override, zero hosted budget, denied routes, backoff, receipt replay and return to defaults. No automatic paid fallback or live hosted work. |
| PC2 | 0.8.39 | [x] Scoped delegation. Restrict teammate visibility and authority in the trusted operator-mediated local workflow. | [Scoped trials](../tests/test_task_adoption839.py) validate separate sandbox clients, wrong-task and wrong-action denials, revocation across processes, private tokens and dependency gates. Distinct host accounts and a managed-service broker remain unqualified. |
| PC3 | 0.8.37 | [x] Expired ownership. A replacement review or integration supersedes a stale result. | [LeaseRecovery](../tests/test_paperclip_contracts.py) checks both late success and late failure. |
| PC4 | 0.8.37 | [x] Ambiguous timeouts. Resume proven unstarted work and hold uncertain reservations. | [DispatchBoundary](../tests/test_paperclip_contracts.py) uses a simulated transport. |
| TW1 | 0.8.43 | [x] Demonstrate repeatable engineering value on fresh tasks. | [Two fresh studies](fresh-comparison-842.md) under the same local model and limits did not improve both cohorts. First lost a correct control; second tied both. Retain both holds. The [guided repair trial](guided-repair-843.md) improved from 2/6 to 4/6 in each fresh group under matched limits. Four verified operator repairs and four correct controls preserved. Four other defects held. No team or general model claim. |

## Roadmap

These five milestones have their own completion count. Keep the original 13 adoption items above as a separate measure. Check a milestone only after its acceptance tests and the release checks below pass. Add links to the results as they become available. Document blocked portions and retain failures.

| ID | Target | Work | Acceptance test |
|---|---|---|---|
| R44 | 0.8.44 | [ ] Form teams from demonstrated skills and availability. Map dependencies and parallel work. | Complete PS3. Record an independent human split before the planner makes its choices. Compare both on fresh projects with equal total limits including planning. Check prerequisite order, parallel execution, handoffs and final integrated results. |
| R45 | 0.8.45 | [ ] Retain verified solutions and failure patterns. Transfer a lesson to a different engineer. | Compare assisted and unassisted work on unseen assignments. Record fixes, missed defects and regressions. Reject incorrect and obsolete lessons and verify correct controls remain intact. |
| R46 | 0.8.46 | [ ] Compare specialist and generalist assignments with local Qwen 3B and 7B. Assess Gemini and Kimi separately if authorised. | Measure correctness, elapsed time, tokens and cost per model and role. Report unavailable or unapproved routes separately. No automatic paid fallback. |
| R47 | 0.8.47 | [ ] Run real engineering assignments, including multi-file Python and C, PCM and DMA ring buffers, Linux audio debugging and independent adversarial review. | Run the 30-assignment benchmark below with all three approaches. Retain first attempts, independently verify results and publish the comparison against the registered criteria. |
| R48 | 0.8.48 | [ ] Qualify long-running autonomous and concurrent workloads. Rehearse interruption and recovery. | Check for lost, duplicated and stale work. Assess native Mac and Linux compatibility separately and state actual coverage and gaps. Consolidate release evidence and reassess all 30 architecture checkpoints. Merge and deployment remain separate decisions. |

Before any paid API call, tell Ajay the proposed provider, model, quota, estimated cost and spending limit and obtain approval. A roadmap entry grants no paid access.

### R47 benchmark design

Register five fresh assignments in each of six domains before dispatch. Use Python problem-solving, C and memory management, audio and PCM processing, multi-file development, debugging and root-cause analysis, and code review and defect detection. Give each assignment to a solo engineer, a fixed team and a dynamically assembled TeamWright team. This gives 30 assignments and 90 results. Use identical task inputs, available models and total time, token and spend limits across approaches. Include planner, reviewer, retry and rejected work in the accounting. Keep reference answers and hidden checks private.

The proposed target for the dynamic team is at least 80% fully verified success (24 of 30) and a gain of at least 15 percentage points over solo (at least five additional solves out of 30). Require zero fabricated passes, zero regressions on correct controls and complete elapsed-time, token and cost records. Register the criteria before testing. Report every outcome, including holds and timeouts, without reducing the denominator. TW1 alone cannot establish this broader result.

## Upstream register

The links pin the versions inspected. Keep the imported revision separate from the last observed default branch. The earlier adaptations did not execute upstream tests; v0.8.41 runs the pinned Noodle tests in a separate offline disposable environment.

| Project | Evidence checked on 2 January 2027 | Local scope |
|---|---|---|
| [pstack](https://github.com/cursor/plugins/tree/3f7f415a493a0d5d42c8a178469f0146e8e7f6a1/pstack) | Same subtree at [a5edb84](https://github.com/cursor/plugins/tree/a5edb84a705ff364f9892d4489bde657e4a99cfe/pstack). The TwoPhase and TwoPhaseFixed reports record an inconsistent outcome and a corrected control. | [Two consistency tests](../tests/test_pstack_contracts.py) exercise both review orders and a clean join. Swarm and Arena informed the [local comparison](arena.md). |
| [Noodle](https://github.com/poteto/noodle/tree/82d2921c52370f23f29086de81ccfb600939c037) | Pinned tree independently matched. Real Go 1.25.11 offline replay: 297 loop passing events, 112 worktree passing events and one failing worktree test. | N1 adapts the scenarios to SQLite; N2 runs five matched local and five Go probes. See [comparison](noodle-comparison-841.md) for failure and scope. |
| [Paperclip](https://github.com/paperclipai/paperclip/tree/bc1c45f85e38d2458fe77c01d87f59968886265c) | The [timeout change](https://github.com/paperclipai/paperclip/pull/28657) reports 233 TypeScript test passes. This is upstream evidence only. | Five tests cover PC3, PC4 and parts of PC1 and PC2. A [later hiring test](https://github.com/paperclipai/paperclip/blob/a0f09c67ff90cca140901c0ca62f617cb6d30f21/tests/runner-e2e/product-journeys/hire-delegate-flow.test.ts#L278-L296) inspired an exact campaign identity check. The [runner progress and tool access changes](https://github.com/paperclipai/paperclip/compare/a0f09c67ff90cca140901c0ca62f617cb6d30f21...e8e5ed5e7ea23013707c7142d3b0a74002de6127) informed PC1 and the local PC2 candidate. Earlier [master 07be3d6](https://github.com/paperclipai/paperclip/commit/07be3d6d78069443ed619ac39aa45d0b5575e6a8) was a separate setup change. Observed [master 1909602](https://github.com/paperclipai/paperclip/commit/19096024bbd3d56ec0dc58579754c77a8f179c0b) after 26b6027. Defer the Dot pickup and approval changes outside the local repair trial. Retain inspected pins. |

## Scoring

Keep the [30 checkpoints](architecture-map.json) at four points each. Engineering, orchestration and teamwork retain 40 points each. Add separate observations for registered failures, confirmed findings, repairs, misses, incorrect alarms, reference conflicts, regressions, costs and over-budget submissions. A hold remains visible. A check that disagrees with the reference needs investigation even if the draft is correct. Never replace the first result with a follow-up.

T6 needs a blind task split comparison. T9 needs a matched, verified coaching gain. T10 needs a repeatable advantage over solo work. Replay, test count and feature presence earn no automatic credit.

## Every iteration and revision

1. Start with the last entry. Review relevant upstream changes against the pins. Record unchanged, updated, deferred or unavailable, with reasons.
2. Update the affected rows and state what still needs evidence. Append a revision below, including same-version fixes. Preserve prior entries and report any adverse results.
3. Run the focus tests, full regression suite and [architecture review](architecture-review.md). Compare the previous Git commit with the working copy using the command below. A successful check validates record keeping. The reviewer remains responsible for the evidence.

   ```sh
   python3 -BS -m tools.adoption --base HEAD
   ```

4. Before advancing, qualify the exact frozen commit and tree using the [first-parent inventory gate](retained-inventory-840.md). Require the full Linux run, retention of every previously passing method, delivery replay and architecture review. Keep unresolved comparison outcomes visible even when the release checks pass.

Use the parent commit as the base when checking after commit. Each revision records a version, sequential revision number, scope and upstream decision, evidence and gaps, then the scoring decision.

## Revision log

| Version | Revision | Scope and upstream decision | Evidence and gaps | Score decision |
|---|---|---|---|---|
| 0.8.37 | 1 | PS1, PS2, N1, PC3 and PC4. Reviewed all three upstream pins and retained the existing dependencies. | Ten adapted tests passed. Four initial reviews repaired one seeded defect. Three follow-ups repaired the historical rounding error and caught one incorrect reviewer assumption. No fresh solo comparison. | 97/120 unchanged. E37 O37 T23. |
| 0.8.38 | 1 | PS3 partial, PS4 local behavior tested. pstack and Noodle unchanged at the observed revisions. Adapted the Paperclip identity check without adding dependencies. | Seven of eight deliveries passed. One rejected response was reconstructed after an edit. The comparison stays on hold. No human split, verified token parity or gain over solo. | 97/120 unchanged. E37 O37 T23. |
| 0.8.38 | 2 | PS3 follow-up. Rechecked all three upstream heads, unchanged since revision 1. | Four fresh workers delivered two passing assemblies for the human-selected split. Selection followed a preliminary result. Preserve the original hold. No causal advantage established. | 97/120 unchanged. E37 O37 T23. |
| 0.8.39 | 1 | PC1 and PC2 candidate. pstack and Noodle heads unchanged; Paperclip master observed at 07be3d6. Retain all earlier pins. | 15 focused offline tests passed, including real queue replay with mocked local transport. Full regression of this frozen tree remains the release gate. No live provider dispatch or cross-user host isolation claimed. | 97/120 unchanged. E37 O37 T23. |
| 0.8.39 | 2 | PC2 local qualification: retain revision 1 and add isolated client and CLI lifecycle controls. Upstream pins unchanged at the previous observation. | Revision 1 passed all 2,748 isolated Linux methods, including 2,733 baseline methods. Revision 2 focused tests passed 17/17. Local capabilities remain operator-mediated; real host-user or service isolation is NOT TESTED. Full regression of this revision is required before the next version. | 97/120 unchanged. E37 O37 T23. |
| 0.8.40 | 1 | PS5. Adopt the pstack Correct rule pattern at the release gate. Earlier upstream pins retained. | Revision 2 of 0.8.39 passed all 2,750 methods, retaining every 0.8.38 and 0.8.39 rev1 method. Six new regression controls and all seven previous host-validator controls passed. Historical fault classes reconstructed; original raw incident bytes unavailable. Full pinned first-parent retention and qualification required. | 97/120 unchanged. E37 O37 T23. |
| 0.8.41 | 1 | N2 matched scheduler and worktree comparison. Noodle main unchanged at 82d2921; Go 1.25.11 and module checksums verified in separate disposable environment. Other pins retained. | Previous 2,756 methods passed. Actual Noodle baseline 297 loop passes, 112 worktree passes, one worktree failure. Five matched probes per arm passed after retaining initial fixture failures. Different task/mission cancellation and overlap timing. Full TeamWright retention and qualification required. | 97/120 unchanged. E37 O37 T23. |
| 0.8.42 | 1 | PS6 clean-install recipient verification and TW1 fresh trials. Adopt the verification pattern from the retained pstack pin; other upstream pins retained (no additional upstream replay). | Previous 2,761 methods passed. Six recipient controls passed; two clean-installed deliveries passed and one producer-passing broken delivery held. TW1 first trial tied/lost; corrected fresh trial tied both. PS3 still lacks prospective human split. Full retained regression required. | 97/120 unchanged. E37 O37 T23. |
| 0.8.43 | 1 | TW1 guided repair and R44–R48 roadmap. pstack a5edb84 and Noodle 82d2921 unchanged. Defer Paperclip 1909602 Dot pickup and approval changes since 26b6027. Retain inspected pins. | Previous 2,767 methods passed. TW1 met on bounded integer repairs. Both groups improved from 2/6 to 4/6. Raw model responses tied, four defects held and 27 focused tests passed. Retain both 0.8.42 holds. PS3 needs a prospective blind human split. Full retained qualification required. | 97/120 unchanged. E37 O37 T23. |
