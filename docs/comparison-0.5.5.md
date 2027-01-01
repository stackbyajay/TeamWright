# Compare one coder with two staffing policies

28 December 2026 · TeamWright 0.5.5

## Decision

Measure whether a single generalist, a fixed specialist team or TeamWright's skill planner produces more complete Python solutions at the same total budget. Completion requires 15 of 15 checks on an assignment, including actual use of both helpers. Retain partial credit as a second measure. Report per-assignment ratings out of ten and time and token consumption separately.

These exercises were written for this increment and were absent from the earlier project benchmark sets. Training exposure to related problems is unknown. They are unseen only on a model's first attempt at these public contracts. Replays can test consistency.

| Assignment | Independent work | Combined result | Evaluation order |
|---|---|---|---|
| DMA ring | Count retained and overwritten frames, map wrapped slots | Oldest-first retained slots and loss | Solo, fixed, dynamic |
| Alarm | Apply inclusive thresholds, find the first trip | Validate limits and return the trace with its first trip | Fixed, dynamic, solo |
| Dispatch | Rank stable priorities, accept affordable jobs | Original indices of accepted jobs in execution order | Dynamic, solo, fixed |

Each approach runs first, middle and last once. Collection is serial. No model receives prior answers, hidden examples, test feedback or a second chance. The same control inputs repeat across approaches by design. Prior provider evidence is never promoted into a benchmark qualification.

## Staffing

One deterministic coordinator uses one Qwen model for every request. Independent grading and two adversarial reviews are outside model generation. Each team has three prompt roles covering bounds, sequence and summary. Fixed assignment always uses that order. Dynamic assignment runs the v0.5.4 skill planner. Each role has one declared skill for this exercise. Both teams get identical prompts on the ring assignment. Alarm and dispatch rotate all three skills. The ring result tests repeatability. Only two assignments distinguish the routing policies.

The solo generalist has a single JSON response for all three functions. One malformed response can cost that arm all three functions. A team uses one response per function, paying repeated prompt and model load time. Workers coordinate through the public function contracts. Integration is generated independently and evaluated only after both prerequisites pass. This keeps the amount of feedback equal. The comparison measures splitting and role matching. It does not estimate the benefits of production onboarding, automatic retries, learned routing, concurrent employees, manager coaching or a different model.

## Limits and preflight

| Quantity per approach per assignment | Solo | Fixed team | Dynamic team |
|---|---:|---:|---:|
| Calls | 1 | 3 | 3 |
| Maximum generated tokens per call | 768 | 256 | 256 |
| Maximum request seconds per call | 900 | 300 | 300 |
| Maximum total generated tokens | 768 | 768 | 768 |
| Maximum combined tokens | 8,192 | 8,192 | 8,192 |
| Maximum total request seconds | 900 | 900 | 900 |

The three assignments allow 21 calls in total, 6,912 generated tokens and 135 minutes of provider request time at the ceiling. The initial elapsed forecast is 20–70 minutes, subject to hardware, cold loading, response length and test runtime. The forecast is advisory. Report unexpected delays, early finishes or blocking infrastructure separately. Quotas are ceilings. Each approach uses only the tokens it requests. No extra request can consume a saving.

Use the reviewed Linux host with Python 3.11+, libseccomp and a dedicated local CPU Ollama 0.40.26 serving qwen2.5-coder:3b, Q4_K_M. The expected model digest is `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`. The host must have the model locally and disable cloud inference. Use port 11555 on 127.0.0.1, one slot and one loaded model. Requests have four threads, context 4096, temperature zero, seed 55 and immediate unload. The coordinator checks the local model identity and waits for an empty resident list before each request. It requires zero reported prompt cache use. It never selects a hosted provider or downloads a model.

The preflight bound uses the earlier Qwen byte budget for the known prompt template. It includes all system and public text. The server must report positive counts consistent with these bounds. Actual token counts include all returned completion tokens. Malformed text, truncation and non-compliant Python cannot earn recovery calls. Transport, identity, timing or verifier failures prevent a full quality comparison. An incomplete ledger is rejected.

## Operator sequence

1. Review all public requirements, the desired staffing and caps with the owner. Use a fresh private trial folder on a trusted local filesystem. Keep the absolute location unchanged through collection. Run the following command from the source directory. It creates a preview with a unique trial identity and prints the plan ID. There is no model request.

    ```sh
    python3 -B -m aura.comparison plan ../new-trial
    ```

2. Inspect the preview. Record the owner's explicit yes to the exact scope before making a request. A correction requires another preview. The following is the live command for an authorised operator only. Replace the placeholder with the reviewed plan ID. Neither the preview nor the CLI flag authenticates the owner.

    ```sh
    python3 -B -m aura.comparison run ../new-trial --approve REVIEWED_PLAN_ID --answer yes
    ```

3. Preserve the entire folder, including starts, responses and failures. An interrupted run cannot resume on the same approval. Keep one authoritative copy. A user who restores a prior filesystem snapshot or rewrites all local records can defeat local duplicate tracking. These records are consistency checks on a trusted machine.

4. Have an independent verifier review the submissions. Run offline verification on the unchanged folder and save results **outside** it. Only run the verifier on the intended isolated Linux system. Never execute the candidate modules on the host.

    ```sh
    python3 -B -m aura.comparison verify ../new-trial > ../scores.json
    ```

## Read the result

Each answer must be a JSON object containing exactly the requested function keys, each with one ordinary definition of the requested name and positional arity. The verifier uses a restricted Python subset. It permits simple builtins, comprehensions, list operations and sorted keys. Unsupported constructs, incorrect value types and runtime errors are reported separately. Expected answers remain in the verifier. A nonempty valid integration must call both helpers in the same example at least once. This shows invocation, without proving the data flow through every return value.

Each function has five private input sets. A failed helper blocks the integration and retains the independent helper's score. All 15 checks remain in the denominator. `COMPLETE` means the comparison has usable measurements, even with coding failures. Look at `solved` for end-to-end passes, `passed` out of 45 for partial progress, `rating` for each assignment, and `control_same_sources` for repeatability. An unreadable control yields null. `INCONCLUSIVE` requires investigation before a ranking. Generation speed uses provider evaluation time. Solves per request-minute uses measured request time including model load and prompt processing. Neither includes setup or human review time.

The first experiment is a small pilot. Keep the three paired results, the control and all negative results. A single win is insufficient evidence for choosing a permanent default.
