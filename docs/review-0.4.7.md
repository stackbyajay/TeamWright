# TeamWright 0.4.7 · Vibration monitor

27 December 2026 · Ajay Kumar Nandam (@stackbyajay), assisted by OpenAI

**Engineering decision — BLOCKED.** 6 passed, 1 failed and 26 untested out of 33 planned checks. Integration was withheld. The alarm-limits code passed both public checks and four of five hidden checks. It enforced the numeric ranges but accepted invalid input types. The independent verifier rejected it.

**Orchestration decision — failure isolation demonstrated.** The first timeout was assigned to the responsible domain lead. The scheduler reserved A and B at confirmation. B remained eligible and started after A timed out. Both jobs that needed the decoder kept their unused attempts. The verifier withheld integration. There was no hidden feedback, code editing, retry, paid call, external publication or deployment.

## Live execution

The owner approved a four-job vibration monitor. One coordinator covered three management responsibilities, supported by two domain leads, an independent verifier and two adversarial reviewers. The accepted plan allowed two engineering slots and serial inference. A single operator selected one eligible job per invocation. The estimate was 34–68 minutes for a complete assignment. The measured request window was 15.92 minutes and ended before the downstream jobs could run.

| Assignment | Outcome | Receipt time | Generated tokens | Observed generation speed |
|---|---|---|---|---|
| A · Decode signed samples | Timed out | 600.141 s | At least 115 | 0.27 tokens/s |
| B · Check alarm limits | Rejected | 345.319 s | 60 reported | 0.31 tokens/s (mean) |
| C · Compute sample changes | Held for A | No call | 0 | — |
| D · Report shock runs | Held for prerequisites | No call | 0 | — |

Two serial requests used local Ollama 0.40.26 and Qwen2.5-Coder 7B. The second request began 9.82 seconds after the first receipt closed. Each request was limited to 512 generated tokens and 600 seconds. The four-module ceiling was 2,048 generated tokens. Requests were never repeated. The worker records include the time needed to handle a timeout and update the queue. The two requests generated at least 175 tokens. Only the 60 tokens in the completed response were fully metered. The timeout prevents an exact total.

The decoder contract specified little-endian two-byte words with signed 12-bit samples and zero upper padding. The threshold range was 1–4,095 inclusive. The minimum run length was a positive integer. The report would use inclusive indices of the later samples and choose the earliest occurrence of a tied peak. The verifier specified these interface details before the test freeze.

## Understanding the result

**A · Runtime limit.** The first model runner took about 67.1 seconds to start. The service logged a 650-token input. It last sampled 0.27 tokens/s during generation. Those measurements describe this host on this run. The timeout supplies no evidence about the correctness of code that never arrived.

**B · Code defect.** The second request returned 60 generated tokens from a 636-token prompt. The runner took 45.33 seconds to start, about 109.63 seconds to process the prompt and 189.61 seconds to generate the response. The proposal omitted the explicit check for built-in integers.

One hidden method, `test_only_builtin_integer_pairs`, exercised both argument positions. The implementation accepted True, 1.0 and an integer subclass, causing six assertion failures. A string and None raised TypeError instead of the required ValueError in either position, causing four errors. The verifier recorded ERROR for that suite. These ten subtest outcomes count as one unsuccessful method.

**C and D · Dependencies.** After A failed, C needed A and D needed C. After B failed, D also lacked its limits input. The closed queue retained C and D with zero attempts. No combined source was accepted. Seven methods for A, seven each for C and D and five integration methods remained untested. No profile earned new skill evidence.

The independent verifier froze eight public, twenty hidden and five integrated methods. Its separate reference passed all 33. For each module, a deliberately defective implementation passed its two public methods and was caught by hidden and integrated checks. None of these control results is counted as model performance.

## Evidence and recommendation

Replaying the closed evidence against the portable and internal source trees yielded matching results. Both task packets were independently reconstructed from the original approved scope, tickets and public tests. A missing response is recorded as untested. The check for damaged evidence rejected 7 of 7 altered copies. No further inference was used.

For engineering work, have the lead list type rules and error behaviour alongside numeric boundaries before delegation. Keep hidden examples private. Before a new complex assignment, have the lead compare measured startup, prompt processing and generation speed with the task budget on the target host. Present any capacity shortfall with the scope. Keep the current attempt closed. A new model, host or budget would need a fresh comparison and owner decision.

## Status by evidence type

| Evidence | Result |
|---|---|
| Internal regression suite | 643 passed |
| Portable regression suite | 570 passed |
| Two offline audio exercises | Failure isolated and successful control integrated |
| Vibration-monitor test controls | 33 of 33 on the reference, four defects caught |
| Live engineering acceptance | BLOCKED |
| Live model skills earned | 0 |
| Deployment | Not attempted |

The regression suites overlap. Both include the same 41 new cases. The Git history preserves the offline checkpoint and this live study separately.

## What changed for the lead

The lead provides a list of required skills for each module. The planner checks whether one approved profile can cover them, explains gaps and includes the chosen routes with the team and time estimate. The owner can approve an explicit trial for missing evidence. A correction requires a new offer. Supervision now ties each eligible job to the approved profile and the accepted inputs it depends on. The programme manager identifies the first failure, affected jobs, usable work and next owner.

The implementation extends the existing design planner, confirmation dialogue, provider adapters, SQLite queue, process pool and verifier. Routing and supervision run locally without extra manager model calls. A reporting relationship assigns responsibility. A dependency determines when work can begin.

## What the team did when a module failed

Both exercises used the same stereo PCM task, three named profiles and reviewed fixture sources delivered by worker processes. The verifier compared each proposal to the expected source before executing trusted tests. The second exercise began from a clean directory with the correct fixture. It did not repair the first run.

| Observation | Deliberate limits defect | Separate correct control |
|---|---|---|
| Work issued in each wave | A + B, then C + D | A + B, then C + D, then E, then F |
| Jobs picked up | 4 | 6 |
| Verified outputs | A decode, C clipping, D gaps | All six |
| Limits validation B | Public failure, hidden checks withheld | Verified |
| Verdict E and report F | Blocked, no attempt spent | Verified |
| Dependency handoffs consumed | 2 of 8 | 8 of 8 |
| Integration | NOT TESTED | PASS |
| Reusable skill records | None | 6 fixture records |
| Final state | BLOCKED | READY FOR REVIEW |

All six follow-up assignments retained the fixture label when the successful export was replayed and used in a new draft. None earned live-model credit. Repeating the wave request before inspection produced no duplicate pickups.

## Independent challenges and corrections

Two adversarial reviewers examined the change separately, used disposable runs and rechecked corrections. The following cases are covered by the regression modules.

| Reproduction | Risk | Correction and recheck |
|---|---|---|
| Remove a prerequisite receipt or alter a recorded review before dispatch. | A downstream worker could consume its only attempt with invalid inputs. | Check the original evidence before leasing. The affected job waited, independent work ran, and restoring the original allowed progress. |
| Select one task while others are eligible, or let another coordinator pick up work while a profile is unavailable. | A sibling could be reserved, or the report could describe a stale hold. | Filter before reservation and reconcile current state. Rechecks found no duplicate work. |
| Change a packet or receipt before inspection, or remove a failed worker receipt. | The status report could present stale evidence as usable. | Match the ticket, approved profile, receipt and original packet. Missing or inconsistent evidence is flagged. |
| Remove a rejection, failed review or failed integration record. | The manager could report an ordinary failure without trustworthy evidence. | Check the recorded decision against its original event. Missing records produced an evidence gap and follow-up for the programme manager. |
| Reuse a simulated success as provider credit or combine two partial skill sets. | The lead could overstate the selected engineer's experience. | Require one matching identity per module and keep fixture credit separate. Uncovered work needs explicit trial permission. |

## Regression evidence

| Check | Result |
|---|---|
| Internal engineering suite | 643 tests passed |
| Portable TeamWright suite | 570 tests passed |
| New regression cases included in each suite | 41 passed, covering 14 routing, 15 supervision and 12 dispatch cases |
| Offline installation | Both wheels installed in fresh environments with spaces in their paths |
| Demo and independent audit | Both source distributions and both installed wheels passed |
| Existing replay, capture, lab and native targets | Passed in both distributions |
| Earlier pulse-decoder grades | Both distributions reproduced the saved 0.4.5 and 0.4.6 grades byte for byte |

The suites overlap. The internal distribution retains additional history and checks. The original pulse draft still passed 7 of 24 methods. The subsequent invalid edit produced no replacement to grade, so the targeted repair remains inconclusive. No model weights were trained or changed.

[Operating instructions](supervision.md) · [Architecture](../ARCHITECTURE.md) · [Regression evidence](qualification/0.4.7/checks.json) · [Live evidence](qualification/0.4.7/live.json)
