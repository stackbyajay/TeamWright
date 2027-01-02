# Diagnose and review a two-module repair

Use this offline workflow for small, **trusted** Python projects. A local operator supplies the public contract, private checks and worker edits. TeamWright runs the tests, records which lines they exercise and repeats verification before packaging. It neither requests model completions nor deploys the result.

## Inputs

Keep the project and the proposal separate. Keep the private folder and original digests with the reviewer.

| Location | Contents |
| --- | --- |
| project/public | core.py, pipeline.py, cli.py, README.md, test_public.py |
| project/private | test_hidden.py, commands.json |
| proposal | Exactly core.py and pipeline.py, including any unchanged module |

Use UTF-8, at most 256 KiB per file. The entry point reads one JSON value from standard input and writes one JSON result. The private command file is an array of 2 to 32 different input cases. For example, a doubled-magnitude exercise could use the following cases.

```json
[{"input": -8, "expected": 16}, {"input": 5, "expected": 10}]
```

Use ordinary unittest classes with up to 256 explicitly named test methods per suite. Passing methods must exercise production code and execute an assertion. Keep the trace under 64 KiB per suite. A skip, duplicate method, unstable observation or missing sandbox stops verification. This requires the existing Linux trial environment with user and network namespaces, bubblewrap and libseccomp. Review all source locally before enabling execution. Tests share a Python interpreter with the application and cannot authenticate hostile code.

## Workflow

Run from the repository root. The public suite must include at least one failure and one passing control.

```sh
python3 -BS -m aura debug-project inspect project --trusted-code --output observed.json
```

Each ranking entry shows a line reached in a failing test and the number of passing and failing methods that reached it. The order uses the squared Ochiai score, then module name and line number. A line near the top is a lead for the analyst to investigate. A cause can also involve a line that the failing input never reached.

Record the diagnosis before editing. For a function that returns its signed argument on line 2 and a caller that omits scaling on line 3, a possible diagnosis.json is

```json
{
  "causes": {
    "core.py": {"line": 2, "reason": "The function preserves the input sign."},
    "pipeline.py": {"line": 3, "reason": "The caller omits the factor of two."}
  },
  "principle": "Check the sign convention and where the scale factor is applied."
}
```

Substitute the actual line numbers and reasons. Independently retain each emitted ID and use it for the next command. The analyst may implement the fix or pass the diagnosis to an engineer. Choose a separate reviewer.

```sh
python3 -BS -m aura debug-project handoff observed.json diagnosis.json \
  --inspection-id "$INSPECTION_ID" --analyst Ana --engineer Ben --reviewer Chi \
  --topic magnitude --output handoff.json
python3 -BS -m aura debug-project verify project handoff.json proposal \
  --handoff-id "$HANDOFF_ID" --trusted-code --output result.json
```

Verification rebuilds the public observation, tests both versions in fresh sandboxes and restores each original module in turn. For each suite, reverted counts the methods lost when restoring that module alone. Counts can overlap. A coordinated API change can make a partial restoration fail at import. Two consistent missing imports are recorded in incompatible_on_revert, with null method counts. This shows an interface dependency only. Check the substance of both changes during review. Other import errors stop verification.

A remaining failure or an edit with no demonstrated dependency produces HOLD (exit 1). Invalid or unverifiable evidence stops the command (exit 2). READY_FOR_REVIEW requires passing public, hidden and packaged command checks and still needs a decision. Review the actual edits, explanation, test adequacy and scope before choosing ACCEPT.

```sh
python3 -BS -m aura debug-project review project handoff.json proposal \
  --handoff-id "$HANDOFF_ID" --result-id "$RESULT_ID" --reviewer Chi \
  --trusted-code --decision ACCEPT --note "Checked both signs and scaling" --export approved
```

Use REJECT without --export to withhold acceptance. An accepted replay can write project.zip, review.json and lesson.json into a new directory. The ZIP contains the five public files, with the repaired modules. Test it from an empty directory. No private tests or review records belong in the ZIP.

To reuse a reviewed principle on different production source under the same topic, supply --lesson FILE and --lesson-id ID at handoff and the same --lesson FILE for verification and review. Keep a trusted copy of the lesson ID. The reviewer remains responsible for checking applicability, accuracy and confidentiality. Digests detect changes relative to retained records. Names and digests alone cannot authenticate workers or establish when an edit was written.

Run the end-to-end magnitude example with `python3 -BS -m unittest tests.test_repair_team_cli`. The API edge cases are in `tests.test_repair_team`.
