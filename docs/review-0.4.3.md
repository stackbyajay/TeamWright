# Manager advice and corrective delegation · Review of 0.4.3

27 December 2026 · Ajay Kumar Nandam (@stackbyajay), assisted by OpenAI.

**Decision — suitable for local, supervised evaluation.** The workflow can carry a manager’s advice through a real queue, preserve a rejected assignment and require a new approval. Live autonomous engineering remains unqualified. A model can suggest the wrong work even if its response has the correct structure.

[Interactive walkthrough](TeamWright-Coaching-0.4.3.html) · [Operator guide](coaching.md) · [Architecture and legends](../ARCHITECTURE.md) · [Recorded checks and source hashes](qualification/0.4.3/checks.json)

## What was verified

| Check | Observation |
|---|---|
| Clean portable source | 431 tests passed in 307.881 seconds on Linux with Python 3.12.16. This includes 35 new cases covering provider behaviour, previews, queue handoffs and corrective delegation. |
| Six-module PCM workflow | Reviewed, fixed worker adapters and a scripted manager. Three domain leads, two slots, seven cross-team handoffs and a separate verifier. One question held C while B stayed available. The assigned engineer’s reply and steps reached the worker. |
| Failed assignment | A deliberately flawed B accepted a Boolean input. Public tests passed. Independent checks rejected B. A, C and D verified. The queue withheld E and F and refused export. |
| Corrective assignment | A separate simulated approval started a new mission. The old run stayed blocked. Only B received the correction. All six assignments verified, integration passed once and 22 test methods passed on replay. The resulting state was `READY_FOR_REVIEW`. |
| Concurrency and recovery | Parallel proposals overlapped. Cancellation rejected late results. Restart after killing the coordinator recovered both outstanding proposals without repeating the calls. |
| Upgrade | A 0.4.2 build-summary run resumed under 0.4.3 with the same mission, plan and ticket. The manager advised one engineer and all three assignments passed. Eight methods replayed. |
| Offline installation | Both wheels installed in separate environments with spaces in the paths. The demo and trusted audit passed. The public wheel completed the manager and parallel exercises without a source copy of the runtime. |
| Existing work | The delegation exercise and audited examples, capture, lab and native checks passed. Hosted configuration was checked offline only. |

The two source packages share tests. Their counts must not be added together. The teaching fixture includes its independent grading sources. They are excluded from manager requests and are visible to a person reading the repository. Simulated approval cannot authorise a real provider call.

## Real local model observations

Four planning-only requests ran on a local Ollama server with Qwen2.5-Coder 7B. Each requested at most 512 output tokens with a 180-second local deadline. They used public module contracts. No task was dispatched and no generated code was executed. The second prompt requested shorter replies and included the expected outcome. These observations do not support a model ranking or a throughput estimate.

| Request | Result | Assessment |
|---|---|---|
| Limits, first prompt | Two steps in 120.185 seconds | Covered non-negative limits and boundaries. Missed explicit rejection behaviour and Python’s Boolean edge case. |
| Sequence gaps, first prompt | Timeout | No evidence about wraparound or duplicate handling. |
| Sequence gaps, revised prompt | Timeout | Still unmeasured. |
| Limits, revised prompt | Six steps in 160.428 seconds | The model suggested counting, grading and reporting instead of validating two limits. The original parser accepted this reply. The final validator rejects the saved reply because a single check permits exactly two steps. |

The last change was tested by replaying both actual replies. There was no further live call after the change. An independent reviewer reduced the off-topic plan to two steps and reproduced acceptance. Structure alone cannot ensure relevance. Review the proposed steps against the module before acting on them. The earlier coding and self-repair limitations remain open.

## Adversarial reviews and closure

Two independent reviewers worked separately from the implementers. A separate verifier exercised the CLI using the fixed fixture.

| Reproduction and impact | Correction and recheck |
|---|---|
| Change the goal, units, consumer check or effective outcome after a failure. Stale advice could reach a fresh ticket. | Bind the design, effective outcome, decision answers, target and interfaces. Preserve the original outcome in the presentation, requirements and rebuilt packets. A free-text revision is a visible note. Changed structured decisions invalidate advice. The reviewer repeated each case. |
| Delete an answer or assessment from exported evidence. A prior audit could still pass. | Reconcile a per-assignment digest with the recorded decisions, pickup and submission. Removing the entire history, altering an assessment or changing a guided request receipt now fails verification. |
| Publish a proposal while the manager recommends waiting for a worker. | Bind the observable proposal stage to the request. A changed handoff retires the stale result as `NOT_APPLIED`. The reviewer deferred publication and released it during inference to reproduce the race. |
| Pick up immediately after an answer or skip manual pickup. Guidance could be missed. | Deliver the clarification with or without follow-up. Require pickup before guided submission. Rechecked failed follow-up, worker delivery, wrong engineer, expired answers, duplicate requests and cancellation. |

## Reproduction and limits

Run the following commands in a trusted source tree. The command-line exercises use simulated confirmation in fresh temporary folders.

```sh
python3 -B -m unittest discover -v
python3 -I -B tools/check_coaching.py
python3 -I -B tools/check_delegation42.py
python3 -I -B tools/check_parallel.py
make audit capture lab native
```

The walkthrough was checked against the observed results, including its three panels and navigation markup. Graphical rendering was not verified. There was no hosted model run, real model-to-model conversation, live code repair, deployment, GitHub write or remote-worker test in this phase. The host is trusted and local. Role labels cannot authenticate independent people.

**Next experiment.** Before adding more management layers, compare the same engineering model with and without manager advice on a fresh, owner-approved assignment. Hold the total inference budget constant across both arms, including management calls. Freeze acceptance tests first. Compare independently verified completion, missed constraints, elapsed time, calls, and false or stale recommendations. Keep manager advice optional unless it proves useful.
