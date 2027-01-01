# Hierarchical delegation review · 0.4.2

27 December 2026 · Ajay Kumar Nandam (@stackbyajay), assisted by OpenAI.

**Decision.** Ready for local evaluation using reviewed offline exercises. Release authority stays with the owner. This result does not qualify live engineering models or remote workers.

## What passed

| Check | Observed result |
|---|---|
| Clean public TeamWright sources | 396 tests passed in 119.656 seconds. Includes 36 new regressions covering manager boundaries, programme reports, approval and recovery. |
| Stereo PCM success | Six assignments under three domain leads, seven cross-team handoffs, one independent reviewer and one integration. All 22 methods passed on replay. |
| Scope enforcement | A lead picked up C with a trusted offline adapter while B belonged to another lead. B remained unclaimed by that worker. Quality could not dispatch and an engineering lead could not approve integration. |
| Faulty input limits | The Boolean-accepting implementation passed public examples, then failed independent checks. A, C and D still verified. Neither E nor F started. Integration and export were refused. |
| Revised plan | A premature replan failed. A closed mission yielded a new one-slot proposal with four earlier attempts recorded. It issued no work before simulated owner consent. The first new ticket was A. The old snapshot was unchanged. |
| Early version compatibility | An independent reviewer started a v0.4.1 summary mission and completed its verification, integration, export and audit with v0.4.2. |
| Earlier parallel proof | Overlap, forced coordinator loss with surviving workers, zero repeated requests on restart, cancellation and rejection of a stale submission passed. |
| Existing exercises | Fresh PCM demo and 17-check replay passed. The five saved Python exercises, heat-flow check and native PCM qualification all passed. |
| Distribution | Both offline wheels installed in fresh environments. The public wheel reproduced the delegation and restart exercises outside the source tree. |

[Recorded results and source hashes](qualification/0.4.2/checks.json) · [Interactive example](TeamWright-Delegation-0.4.2.html) · [Operator guide](delegation.md)

## Findings closed after review

Two reviewers examined the same change independently. The first focused on dispatch, time risk and manager boundaries. The second focused on consent, replanning and upgrade behaviour. The table groups overlapping findings. The implementer reproduced the failures before correction. Both reviewers rechecked the fixes.

| Reproduction | Impact | Correction and regression |
|---|---|---|
| Edit a brief after acceptance and invoke scoped dispatch or a single proposal. | A worker could spend its only attempt on obsolete scope. | Share the history and project check before issuing or consuming work. Test for zero new calls, tickets or receipts. |
| Edit a brief after the final submission. | Quality, integration and export could succeed against an old contract and fail subsequent audit. | Reconcile inputs at each gate. Reject the action without consuming its event. Restore the approved source and repeat successfully. |
| Supply an invalid cap and retry with a corrected value. | A leftover lock occupied the requested destination. | Validate before creating a new folder. Verify the corrected request works at the same path. |
| Drop a revision link from the recorded options. | Refresh could lose the parent mission. | Compare the recorded origin, every offer and its options before responding and locking. Block inconsistent history. |
| Shorten a deadline after a serial plan. | The old selected cap excluded a previously permitted second slot. | Retain the permitted worker ceiling and compare options again. A 60-minute summary budget selects two slots. |
| Use simulated consent with the single-provider CLI. | A mocked transport could start despite the offline limit. | Enforce the same consent rule as parallel execution. The three provider routes reject simulated consent before real transport. |
| Change a planned staffing peak or remove the independent quality gate. | A standalone hierarchy could describe an inconsistent plan. | Compare the forecast peak and exact mandatory criterion. Test both changes. |
| Start integration after its allowed milestone. | A timing warning could disappear while integration was active. | Use the durable integration-start event. Test risk and closed-clock behaviour. |

## Reproduce

Run these commands from the trusted source root. Python 3.11+ on POSIX supports the local CLI. Make and GCC with sanitizers are needed for the native exercises.

```sh
python3 -B -m unittest discover -v
python3 -I -B tools/check_delegation42.py
python3 -I -B tools/check_parallel.py
make audit capture lab native
```

The code and acceptance tests for the PCM exercise are published teaching fixtures. The negative control is a deliberate type-checking mistake. The verifier checked fixed proposals against inspected source before execution. This exercise measures scheduling and independent acceptance. It does not establish that an unseen engineering problem can be solved autonomously. Staffing and timing use explicit estimates, and the bounded grouping rule does not optimise the number of managers. A new plan starts a new budget. No paid call, deployment, remote service, distributed identity or hardware qualification was included.
