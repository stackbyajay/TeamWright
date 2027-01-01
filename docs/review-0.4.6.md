# TeamWright 0.4.6 · Pulse decoder repair

27 December 2026 · Ajay Kumar Nandam (@stackbyajay), assisted by OpenAI

**Acceptance failed. The repair trial is inconclusive.** The response arrived on time, but all eight proposed edits repeated existing lines. One targeted a nonexistent line. The controller rejected the entire batch before execution. The verifier graded only the original draft. Its score remains **7 of 24**.

## What the owner authorised

This was one separately approved repair of the preserved 0.4.5 draft. It reused the original public contract, all 24 test methods and 98 subtests. The exercise reconstructs high intervals from an ordered four-channel trace on a wrapping 8-bit clock. Each channel has independent state. The implementation must preserve capture order, advance the clock through wraparound, reject ambiguous gaps and invalid samples, and return sorted, positive-duration windows.

The owner confirmed the same model and ceilings. The lead reserved a single local call. One engineer had to explain the public failures and return exact line edits. A separate verifier inspected the draft, reproduced its score and checked the frozen control inventory. Two independent reviewers challenged the implementation and the completed trial. No live specialist, manual intervention in the submission, hidden hints, paid calls, deployment or publication occurred.

## What changed from 0.4.5

| Question | Earlier run | Separate targeted run |
| --- | --- | --- |
| Which source was used? | Original model draft | Same draft and metered cost |
| What did the engineer see? | Three public observations | Four observations, including wraparound |
| What could it return? | Replacement module and explanation | One batch of original-line edits and an explanation |
| How long was available? | 320 seconds | 411 whole remaining seconds |
| What happened? | Timeout with no complete response | Normal stop after 396.12 seconds, invalid edit batch |
| What passed after repair? | No candidate | No candidate |

The new request took longer than the old deadline. The changed prompt, edit representation and time rule were tested together. The evidence cannot isolate their individual effects. This was a regression on known work, so it gives no estimate of reliability on unseen assignments.

## Why this repair was rejected

The numbered draft ended at line 17. The model requested replacements for lines 11 through 18. Each replacement was a copy of the preceding original line with its indentation removed. The out-of-range target violated the edit contract. The first replacement would also leave the existing conditional without an indented body. No one renumbered, reindented or executed any of these replacements.

The raw explanation mentioned invalid levels and clock wrap. The grade records `MISSING` because the invalid batch yielded no accepted diagnosis. The private read-only evidence check records the presence of the raw explanation separately. The explanation identified two symptoms but gave no mechanism or remedy for the shared state across four channels.

| Public symptom | What the draft did | What correct behaviour requires |
| --- | --- | --- |
| Invalid level | Accepted a Boolean as an integer | Require exact integer values |
| Simultaneous edges | Sorted events before interpreting them and shared one state across channels | Keep capture order and store each channel's open interval independently |
| Ambiguous gap | Allowed a stop 128 ticks later | Reject any forward step greater than 127, including the final step |
| Clock wrap | Used the numerical order of raw ticks | Accumulate modular advances into an absolute timeline |

These observations were assessed after closure. The engineer saw public evidence only.

## Independent verification

| Suite | Methods passed by draft | Nested subtests in inventory | Repair |
| --- | ---: | ---: | --- |
| Public | 0 / 4 | 0 | No candidate |
| Hidden | 7 / 16 | 50 | No candidate |
| Integration | 0 / 4 | 48 | No candidate |
| Total | **7 / 24** | **98** | **Ungraded** |

Subtests confirm inventory coverage. Each top-level method counts once. The verified control solution passed 24/24. Of 12 deliberately faulty variants, the public suite detected 6, the hidden suite detected 12 and integration detected 8. The draft's public evidence matched the archived measurements before dispatch. Both code distributions reproduced the frozen 0.4.4 DMA, 0.4.5 pulse and 0.4.6 targeted grades byte for byte. There is no valid comparison of restored or regressed methods for the new repair. Those fields remain null.

## Actual cost

| Stage | Input | Generated | Combined | Model seconds |
| --- | ---: | ---: | ---: | ---: |
| Carried draft | 344 | 263 | 607 | 188.85 |
| One new repair | 642 | 311 | 953 | 396.12 |
| Sum | 986 | 574 | 1,560 | 584.97 |
| Ceiling | Shared | 768 | 3,072 | 600 |

The conservative repair prompt bound was 2,003 tokens. Including the old draft and 416 reserved output tokens gave a preflight bound of 3,026. Metered use left 15.03 seconds against the cumulative ceiling. The trial charged the old draft once. The earlier 320-second timeout belongs only to the earlier experiment. Reported times exclude implementation, verification and operator activity.

The local runtime was Ollama 0.40.26 with Qwen2.5-Coder 7B, temperature zero, seed 44 and a 4,096-token context. The service log recorded one new chat request. The model identity, reservations and receipts reconciled with the owner-approved scope.

## Engineering checks and remaining limits

- **Clean source suite.** 529 tests passed in this distribution. Both distributions include the same 41 additional tests, so their counts overlap.
- **Reusable workflow.** A valid line edit on a toy task completed the full workflow using a simulated provider. Offline tests covered the local 14B and 32B routing rules, including a missing specialist and conflicting credentials or parameters. No larger model ran on this assignment.
- **Adversarial review A.** Corrected ambiguous observation labels and line separators, inconsistent meter inputs and a gap in the minimum edit allowance. A 900-case budget sweep retained every failing method in all 612 admissible cases. It blocked 288 cases below the 64-token floor.
- **Adversarial review B.** Corrected drift between original and reproduced symptoms, incomplete closure handling and creation of directories during status queries. Simulated lost or partial replies remained ineligible for retry. Both reviews reconciled this live trial independently after closure.
- **Installation and replay.** Tested the bundled wheel in a new environment with a space in its path. The detached preview matched the source scope. Demo, audit, capture, lab, native, parallel and manager-coaching checks passed on Linux. Deployment and other operating systems remain untested for this build.

### A failure in the initial qualification run

Each first full suite exposed one deadline test failure. Both workers timed out, including the worker expected to finish immediately. A cold-start probe recorded that worker at 0.522 seconds without its callback marker. The worker's timer includes loading the mock adapter. Loading the full test module was unnecessary for that task.

The mock now loads from a small separate module. Both tests keep the half-second limit and all earlier assertions. They additionally prove that the callback ran, and that the late worker caught the timeout before returning. Both repeat probes recorded the fast worker at 0.003 seconds. The production worker and timeouts were unchanged. The clean suite results above are from the reruns.

## Recommendation

Retain targeted edits as an experimental option. Stop repeating this pulse exercise. Use a new multi-module assignment to measure whether the lead can assign independent work, reject a broken dependency, preserve unrelated progress and resume without duplicate calls. Record the raw diagnosis separately from eligibility in the next controller revision. Escalate failed engineering work with its evidence. Keep model changes subject to the owner's approved scope.

[Guide](targeted.md) · [Architecture and legend](../ARCHITECTURE.md) · [Machine-readable checks](qualification/0.4.6/checks.json)

Scope ID `51c361e93cc3d69dd2218a02159af4efbb320756892bff9bb15f116257d95118`

SHA-256 of the independent grade file `b1da246df783953419b5694d6dae17c669dc4869cda5252eff8513e19dce1b91`
