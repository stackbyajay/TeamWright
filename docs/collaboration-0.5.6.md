# Verify a collaborative engineering result

## What changed

In the earlier comparison, each specialist saw the same task description and its own role. The final specialist could only infer how the helpers behaved. The fourth approach passes both actual implementations in a fresh final request. It verifies each public example first. A helper's author cannot approve it. No correction or extra call follows a failed check.

## Scope and controls

Six Python assignments were written for this increment. Each first encounter used a clean model context with no feedback, previous output or hidden tests, except for the two checked helpers supplied to the fourth approach. Exposure to similar tasks during model training is unknown. Reusing the released contracts makes a replay or a new measurement on familiar tasks.

| Level | Task | Execution order |
|---|---|---|
| Simple | Saturating audio mix | Solo, fixed, dynamic, handoff |
| Simple | Shelf refill | Handoff, dynamic, fixed, solo |
| Medium | Peaks by block | Dynamic, handoff, solo, fixed |
| Medium | Frequent event IDs | Fixed, solo, handoff, dynamic |
| Complex | Uptime windows | Solo, dynamic, handoff, fixed |
| Complex | Event bursts | Fixed, handoff, dynamic, solo |

Within each level, every pair of methods leads once. Each assignment includes two independent helpers and one final function. A single generalist gets one 768-token call. The fixed team has three roles in position order. Dynamic routing uses the existing planner and declared task skills. The fourth arm uses the same dynamic assignments. Each team has three 256-token slots. Fixed and dynamic use identical requests for the mix and event ID tasks. The roles run on the same model with separate context. They establish no general skill qualification.

The local model is Qwen2.5-Coder 3B Q4_K_M with Ollama 0.40.26, seed 55, temperature zero and 4,096 tokens per context. Each method has at most 8,192 combined tokens, 768 generated tokens and 900 request seconds per task. The three-call teams get 300 seconds per slot. Prompt bytes count toward a conservative reservation and Ollama counters measure usage. Handoff context counts against the same ceilings. No unused allowance transfers between slots. Request time includes model loads and excludes local checking and scheduling. Actual inputs and time can vary. One model and six tasks allow a descriptive comparison only.

## What the checks establish

1. Before the run, freeze the tasks, 16 source files, role assignments, base requests, budgets, location and an individual trial identifier. A consumed approval cannot be reused. Record each start before the request and chain its receipt to previous work.
2. For the fourth method, check one published example for each helper in the restricted evaluator. Record both producers, functions, exact source identity, checked outcomes, public contract, role and target request. Re-read the saved evidence. Append both source strings to the final message if valid and within budget. A refused slot remains visible and uses zero model tokens. Public checks earn no hidden points.
3. After the terminal receipt, grade five private rows for each helper. Only two complete 5/5 helpers make the final function eligible. All five final checks remain in the denominator when blocked. On at least one common nonempty correct example, changing either helper result separately must affect the result. This finite check can detect discarded returns. It cannot prove general correctness or a model's understanding.
4. A solve requires 15/15. Each approach has six opportunities and 90 checks. Report full solves first, then checks, conditional integration passes, elapsed request time and usage. An empty eligible set has no success rate. Output format covers complete JSON entries for the requested names. Python syntax and allowed operations are graded separately. The restricted interpreter can reject valid Python outside its subset. The prompts do not enumerate every exclusion. Keep these outcomes distinct from numerical errors.
5. The target for the fourth approach is more solves than dynamic, at least 80% of eligible integration checks, complete response format and correct handoff decisions. A withheld call can be the correct decision. It never counts as successful delivery. Keep the no-paid-call, no-retry and no-false-pass requirements. Reject conclusions on invalid receipts or unmeasured responses.

## Reproduce the result offline

Start in the extracted source directory next to Evidence. Use Linux with Python 3.11 or newer and libseccomp. The standalone audit reads code as data and recalculates expected values, schedules, requests and receipts. The verification command runs restricted submitted functions. Keep the record unchanged.

```sh
set -eu
e=../Evidence/collaboration
out=$(mktemp -d)
python3 -B "$e/independent/audit56.py" "$e/record" > "$out/audit.json"
cmp "$out/audit.json" "$e/independent-result.json"
python3 -B -m aura.collaboration56 verify "$e/record" > "$out/scores.json"
cmp "$out/scores.json" "$e/scores.json"
python3 -B -m unittest discover -v -p 'test_*56.py'
```

An offline replay can check consistency. The original model service, weights, host and elapsed time cannot be recreated by a replay. Both reviewer notes and the independent inspection are included with the record. No follow-on model call is authorised by these instructions.

## Use the existing queue locally

Use an approved workforce run with completed and verified routed producers. Dispatch the dependent assignment, then read the context while its first claim is active and before pickup. Replace the variables with the run path, task name and the ID returned by prepare.

```sh
python3 -B -m aura.queue_handoff prepare "$run" "$task"
python3 -B -m aura.queue_handoff consume "$run" "$task" "$id"
```

Prepare stores a proof without producer source. Consume checks the current confirmation, admission, claim, lease, direct file ownership, transitive producer lineage and saved proof inside the existing queue transaction. It returns an augmented brief on local standard output with the verified direct source. The original writable file list stays fixed. An expired ticket, pending question, conflicting output, invalid queue or changed proof returns WITHHELD and exit status 2. Treat the returned source as private input on the trusted host. The view is a read at a point in time. It does not grant a lease, run a worker or send the brief to a provider. Automatic context delivery in this version is limited to the fourth benchmark workflow.
