# Bounded diagnosis and repair

**2 January 2027 · v0.8.18-dev**. This offline tool is intended for trusted Python practice projects. It has no provider, queue, approval or deployment authority. Private checks execute Python code. Use a disposable credential-free environment. Keep source, the prediction and the SQLite journal private.

## Run a project

```bash
work=$(mktemp -d)
python3 -B -m tools.stage_repair examples/stage18/playback.json "$work/session"
```

Repeat with the same directory and original input to recover. Read the returned status before using any source. The new directory identifies a specific practice run. A different directory starts another experiment. Never delete the journal to retry a spent assignment.

- Supply a name, requirement, three distinct module stems in call order, full source files and public rows of four integers. Each row gives the input followed by the three required intermediate and final values. Choose distinct inputs that expose the failure. Include passing boundaries.
- Each ASCII Python file defines one function named after the file. It takes one argument and returns one integer expression. Supported operations include integer addition, subtraction, multiplication, floor division, remainder, bit operations and shifts. No calls, imports or branches. Inputs and values are capped at 128 bits. Use 1–64 public rows.
- The static evaluator records the predicted faulty values on the prescribed stage inputs and on the actual chained inputs. The plan binds the original files, public contract, predicted suspects and policy before any measurements. A fresh Python test suite independently evaluates these values twice. A disagreement stops repair.
- Only a stage that fails on the correct upstream value can become the target. Exactly one such stage is required. Working stages stay locked. The search substitutes an operator in its family or changes a nonnegative integer token by one. It compares each edit to the public stage examples without launching candidate modules. Only a unique match can reach the single proposal slot. The original formatting and other files remain untouched.
- The previous [repair session](repair-session.md) runs the candidate in two fresh processes, rechecking all isolated outputs and each prefix of the pipeline. The attempt is spent before running it. Missing or altered state can require manual investigation. An interrupted proposal stays spent. A partial repair cannot leave the public stage as a success.

## Independent review

`AWAITING_REVIEW` exposes a candidate for evaluation only. Other outcomes retain the original. Do not use the CLI output as evidence of an approval. An independent operator can use the following API after a public pass.

```python
from aura.stage_review import review

decision = review(session_path, original_project, tests=independent_test_files,
                  inventory=expected_test_ids, reviewer=reviewer_identity)
```

Supply a previously reserved independent unittest suite with a fixed inventory. The reviewer reads the recorded source from the journal. It requires a failing starting control and a fully passing candidate on two fresh checks. Insufficient evidence returns HOLD with the original files. Invalid identities or damaged state stop processing. A successful result goes to human review. The operator controls the identity labels, source and test independence. The review API does not authenticate people or persist human approval.

## Limits

This is deterministic synthesis over a small edit space. A unique match to finite examples can still be wrong, and correct intermediate examples are a strong assumption. Multi-fault, unsupported, ambiguous or out-of-family repairs are deliberately deferred. This exercises E3, E4, E5 and E8 on public practice work. It cannot establish model skill, a team advantage or the ability to write a missing algorithm. The existing live qualification remains separate.

Run `python3 -B -m unittest -v tests.test_stage_repair tests.test_repair_session` to check prediction errors, ambiguous fixes, independent vetoes, preservation and interruption handling.
