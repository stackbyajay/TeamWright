# Running a targeted repair

Use this supervised pilot on a trusted POSIX host with Python 3.11 or newer. It has one lead, one engineering assignment, an independent verifier and two review passes. The controller has no automatic generator loop. Keep the lead, engineer and verifier responsibilities separate. Reviewers are assigned by the operator.

## Start without inference

From the extracted source directory run the following commands. The preview reads the bundled pulse assignment by default. The fixture checker executes trusted controls locally.

```sh
python3 -I -B tools/targeted46.py preview
python3 -I -B tools/check_pulse45.py
python3 -B -m unittest tests.test_edits46 tests.test_compact46 tests.test_targeted46 tests.test_targeted_flow
```

Specify global options before the command. Use the same options and source for every operation.

| Option | Effect |
| --- | --- |
| `--project DIR` | Load a compatible single-module assignment. Omit for the frozen pulse exercise. |
| `--baseline BASE` | Require a closed 0.4.5 run of that assignment with an inspected, publicly failing draft. Charge the stored draft, preserve the old outcome and require a new inspection. Always use a new output directory. |
| `--route FILE` | Include a named local specialist and explicit skill thresholds in the preview. Omit to keep the primary engineer. |

The older repair attempt stays in the older record. A baseline run measures a separate intervention on the same draft. Results from the two runs are not independent trials on new work.

## Supervise one run

1. Show the owner the goal, open questions, planned staffing, time range, acceptance checks, proposed models and caps. For a correction, revise the plan and preview again. For a no, stop. Record a yes against the exact current scope before locking.
2. Use a new run directory. The command below is an example for a fresh assignment. Replace the shell variables with the approved values. The lock runs the reviewed starter controls.

```sh
python3 -I -B tools/targeted46.py lock "$RUN" --scope-id "$ID" --reply yes --trusted-fixture
python3 -I -B tools/targeted46.py status "$RUN"
```

3. Run only the command appropriate for the reported action. The table shows arguments following the script and global options. Substitute the current stage, either `draft` or `repair`. Recheck status after each transition.

| Action | Arguments | Operator decision |
| --- | --- | --- |
| GENERATE | `generate RUN STAGE --live-local` | Confirm the model, output cap and remaining seconds. This is the only operation that requests inference. Never request a fresh draft with a baseline. |
| REVIEW | `inspect RUN` then `review RUN STAGE SUBJECT allow --rationale "…"` | The independent verifier reads the entire module for the exact subject hash. Choose `refuse` for code outside the trusted task. |
| PUBLIC | `public RUN STAGE --trusted-code` | Execute only approved source on the public suite. A changed baseline observation blocks repair. A passing draft ends generation. |
| INTERRUPTED | `interrupt RUN STAGE --reason "…"` | Confirm the process is gone. Record the abandoned reservation and any partial bytes. Never reissue it. |
| CLOSE | `close RUN` | Seal attempts and available measurements before final testing. |
| GRADE | `grade RUN --trusted-code` | The independent verifier reruns inspected candidates and checks frozen identities and inventories. |
| FINISHED | `status RUN` | Record the verdict. Retain the original inputs and evidence. |

Do not delete reservation files or edit responses. When a record is inconsistent, stop and preserve the directory. The cooperative lock serialises local operations. A missing reply can be closed as interrupted. A damaged record is a different condition and may require manual investigation. Generation returns exit code 1 when it produces no inspectable candidate. Grading returns 1 for FAIL or INCONCLUSIVE. Exit code 2 reports an invalid operation or input.

## What the engineer can change

A repair request includes the public brief, the full original module numbered as `n|source` and one concise observation per failed public method. The model returns a JSON object with a string `cause` and a nonempty `edits` list. Each entry specifies `start`, `end` and indented `text`. Ranges are inclusive and refer to the original source. Empty text deletes a range. The controller rejects overlaps, malformed edits, a full rewrite, a syntax error or a purely cosmetic change. At least one original non-comment code line must be untouched. A change meeting these conditions still requires inspection. A weak explanation can accompany a testable change. The grader records the explanation separately and makes no automatic claim about root cause.

## How the budget works

The total is 3,072 input plus generated tokens, including at most 768 generated tokens, and 600 seconds of model calls. Draft caps are 352 generated tokens and 280 seconds. The repair receives at most 416 generated tokens and the remaining whole seconds. If necessary, feedback detail and then the generation allowance shrink. If the shortest complete feedback leaves fewer than 64 generated tokens, the controller blocks the request. A conservative prompt allowance protects the cap before generation. The measured receipt determines actual cost. No additional calls are allowed for management or routing.

The primary pilot uses local Ollama 0.40.26 and the pinned Qwen2.5-Coder 7B manifest shown in the preview. The optional [example rule](targeted-route.json) and [profile](targeted-profiles.toml) illustrate a 14B route. Check the local manifest against the exact intended installation before approving a new run. Do an offline preview with `python3 -I -B tools/targeted46.py --route docs/targeted-route.json preview`. Two distinct clock-related methods must fail for this example to change the repair assignment. Repeated failures inside a single method count once. A selected model that is unavailable or mismatched stops dispatch. There is no fallback or extra call. Only local Qwen2.5-Coder 14B and 32B specialist profiles use this accounting path. Other provider adapters remain separate.

## Interpret results

PASS requires a fully metered, permitted final candidate passing every frozen public, hidden and integration method. FAIL means a tested final candidate missed at least one. INCONCLUSIVE covers missing or ungradable final evidence. Only two tested candidates support a change in passed methods. Compare restored and regressed method identities as well as totals. A correct control and failing mutants check the quality of the tests. A single successful repair would still need replication on new assignments.

The tools operate in a trusted checkout. File seals and reviewer labels cannot establish independent identities on a shared writable host. Never treat the runner as a general sandbox for arbitrary Python.

See the [architecture](../ARCHITECTURE.md) and [qualification record](review-0.4.6.md).
