# Verified reuse and independent reconstruction

This local comparison tests whether a second worker repairs more failures when it receives no implementation to imitate. The experiment coordinator supplies a behavioral specification and eight public measurements. Neither worker chooses the specification or designs a test.

## Look for verified work first

The coordinator opens the pinned v0.7.7 catalog, checks the interface name and ordered parameters and deduplicates identical implementations. A catalog entry is a candidate. A separate evaluator measures the exact archived bytes against the current contract on all legal inputs and checks the full and withheld counts. If several entries pass, the shortest expression wins, then the stable role identifier. A failed match never grants an extra live attempt. In the locked comparison, changed availability requires a scope review.

The historical actuator and PWM contracts exercise the reuse route. The current actuator brief is more explicit than its stored description. Only a complete recheck can justify using it. The archived token-bucket draft contains an unsupported call, so it stays on hold outside this executable-draft comparison.

## Compare the same failure twice

Six fresh broken implementations cover interlaced scanout, reflected boundaries, PCM crossfading, turnaround timing, memory banks and a motor speed ramp. Separately, six executable failures retain their exact v0.7.7 first drafts and public inputs. The public rows use each failed draft’s actual outputs. For previously attempted tasks, a correction must preserve every correct result from both the initial project and the failed draft.

Every comparison uses two separate one-turn local Ollama chats with Qwen2.5-Coder 7B. Both receive the same requirements, ordered inputs, actual and required results, first failed row and output instructions. The visible worker receives one extra line containing the faulty expression. The blind worker receives neither the draft nor the original implementation. Neither receives a menu, held-out feedback, another submission or previous chat history. The order alternates within each group. Each worker may use one request per task, a 4,096-token context, at most 512 generated tokens and 300 seconds. Prompt lengths and actual time can differ. Limits and transport errors close one attempt while independent work continues.

The two branches share one model, so this study cannot establish independence between models. Isolation applies to model inputs on a trusted host. There is no hostile-worker sandbox.

## Decide whether a correction helped

Each branch has its own SQLite queue. An observation job creates a method-specific record. Independent QA checks it before the repair job consumes it. The repair module starts with a neutral placeholder, so neither the job baseline nor the blind handoff exposes the broken implementation. The original code and failed draft remain with the separate grader. The coordinator collects both replies for a case before grading them.

The system records exact copies, invalid results, distinct expressions with unchanged behavior, regressions and incomplete fixes separately. For an error-free Boolean predicate, no gains and no losses against the draft establishes identical behavior over the bounded domain. Exact and equivalent repeats retain any losses against the original in the evidence. A partial gain never compensates for a regression. Approval requires public and reserved checks, full-domain verification and a successful integration against the reviewed measurements. The queue stops at owner review.

The primary result is verified repairs per six fresh cases. Report the six historical outcomes separately. The preregistered T9 threshold requires more fresh blind successes than visible successes, a fresh blind-only win and an archived blind-only recovery. A retained tool contributes no coaching credit. This is a local checkpoint for this measured handoff strategy. It cannot establish a general coaching effect or qualify autonomous staffing.

## Replay and reuse

Run `bash replay.sh` at the extracted release root to check the receipts offline. From the source directory, `python3 -B -m tools.trial78 ../evidence` reconstructs the comparison from saved responses. The catalog rebuild additionally checks accepted source bytes, the original predecessor, repair ticket, review and integration records. Each newly solved interface retains one verified candidate. The lookup command requires the catalog identity and legal integer arguments. The release includes reproducible probes in separate processes.
