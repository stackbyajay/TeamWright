# Reproduce the 0.5.1 local trials

These are separate, locked trials with no paid requests. The runner and verifier preserve the original 0.5.0 data. The local profile template is [trial-profiles.toml](trial-profiles.toml). The dedicated server used local Ollama on 127.0.0.1 port 11551 with cloud inference disabled, a single slot, 2048 context tokens, a single loaded model and two inference threads. Model digests, generation limits and prompts are in the lock files.

## Replay without inference

From the extracted **benchmark archive root**, run the following on Linux with Python 3.11+ and libseccomp. The original workforce snapshot in this archive is a synthetic test organisation. Do not reuse it for real staffing.

```sh
sha256sum -c SHA256SUMS
python3 -B -m aura.transfer verify evidence/lark
python3 -B -m aura.coding evidence/coding --dataset vendor
```

Inspect evidence/lark/receipt.json, evidence/coding/score.json and ratings.csv. The independent evaluator checks the exact original task sources and reservation records before evaluating outputs. The only worker input for each coding task is the matching request body in its lock. Reference solutions and tests stay with the verifier. The diagnostic on the earlier ten problems is historical evidence only.

## Repeat only after a new explicit decision

Do not point a new run at the evidence directory. Use a fresh trial folder and independent team directory for each approved repeat. The plan commands check local model metadata without generating a response.

```sh
python3 -B -m aura.transfer plan next/lark --config profiles.toml
python3 -B -m aura.benchmark plan coding-25 next/coding --config profiles.toml --profile original --dataset vendor
```

Review the scope, available models, prompt list, budgets and plan IDs with the owner. Record each decision. When authorised, substitute the confirmed IDs below. These two commands make model calls.

```sh
python3 -B -m aura.transfer run next/lark --approve TRANSFER_ID
python3 -B -m aura.benchmark run next/coding --team next/staff --approve CODING_ID --dataset vendor
```

The guard consumes a local run directory. A configuration digest is repeatable and cannot authenticate an owner. Another directory or snapshot can permit another run. Do not treat a second copy as authorisation. A partial or interrupted request stays reserved. Reconcile the existing evidence and respect the no-retry rule.

## What earns credit

- **Transfer.** A project-specific two-number rule is sent to the original 3B worker only after its project induction. The independent check validates the handoff exactly. The same employee moves to 7B, retaining its role and losing its prior approval and qualifications. The control measurement withholds the rule. The subsequent induction checks both facts against the key. The application uses the same input as the control with the reviewed handoff included. The new model must abstain on missing facts, recall both values and apply both correctly. A failed or contaminated control leaves the comparison inconclusive. A wrong worked answer fails the application independently.
- **Coding.** HumanEval/10–29 use the original prompts. The worker returns a function body. The first five entries in the sanitised MBPP data request complete functions and include an added signature. Their IDs 2, 3, 4, 6 and 7 lie in the original prompting subset. Report them as calibration. These 25 are fresh for this project's live trial, not a claim of absence from training.
- **Response handling.** Try the normal format. Permit exactly one outer triple-backtick block, either bare or labelled python, with no surrounding prose or embedded fences. Keep all interior bytes including indentation and the final newline. Do not repair code, remove an explanation, retry or choose among alternatives. Ordinary engineering proposals have the equivalent rule for JSON with the original ticket, key and file checks intact.
- **Grading.** A fully correct function earns 10, an incorrect or malformed answer earns 0 and unsupported syntax or unavailable verification stays ungraded. A truncated answer cannot earn credit. The function is checked by a restricted Linux subprocess with the original assertions. Preserve raw plain-response passes separately from successful wrapped responses. No benchmark result creates a skill certificate.
- **Timing.** Overall wall time covers the task window, including admission and recording. Subset times sum request latencies. Both exclude induction and offline scoring. Generation speed is total generated tokens divided by the sum of Ollama generation durations in seconds. Rates may vary with concurrent host load. See [Ollama's usage fields](https://docs.ollama.com/api/usage).

To compare a newly authorised repeat to a saved result use `python3 -B -m aura.coding next/coding --dataset vendor --baseline evidence/coding`. The comparison requires identical plans, different observed records and complete grading. Different problem sets, providers or protocol versions warrant separate baselines.

[HumanEval source](https://github.com/openai/human-eval) · [MBPP source and split](https://github.com/google-research/google-research/tree/master/mbpp)
