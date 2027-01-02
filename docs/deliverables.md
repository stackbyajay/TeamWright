# Check a task split before approval

A field report needs validated readings and merged capture windows. Two specialists can prepare those inputs in parallel. A third worker must use both results to produce the report. The planner can check this structure before anyone starts.

## Compare three designs offline

Run this example from the checkout. It reads the existing field report design without editing it or calling a model.

```bash
python3 -B - <<'PY'
from copy import deepcopy
import json
from pathlib import Path
from aura.design import preview

original = json.loads(Path("examples/fieldlog/design.json").read_text())
for case in ("complete", "no report", "bypass windows"):
    plan = deepcopy(original)
    plan["deliverables"] = ["report"]
    units = plan["contracts"]
    report = next(u for u in units if u["produces"] == "report")
    if case == "no report":
        units.remove(report)
    if case == "bypass windows":
        report["reads"] = ["samples", "intervals"]
    result = preview(plan)
    trace = result["recommendation"]["coverage"]
    print(case, result["status"], trace["missing"], trace["unused"])
PY
```

| Design | Status | Missing | Unused |
| --- | --- | --- | --- |
| Complete | DRAFT | None | None |
| No report | NEEDS_REVISION | report | samples, windows |
| Bypass windows | NEEDS_REVISION | None | windows |

## Use the check in a project

Add `"deliverables": ["report"]` alongside `inputs` and `contracts` in the project’s `design.json`. Use 1 to 48 distinct output names from the contracts. Name each required result, including any intermediate result that must also be delivered separately. An external input alone cannot satisfy an output requirement. Existing designs without the field keep the original planning behaviour.

Run `python3 -B -m aura design PROJECT/design.json` to preview the split. Inspect `recommendation.coverage.contributes_to` for each output and `hierarchy.assignments` for each owner’s delivery details. If a result is unused, check for a missing dependency before removing the work. Declare extra deliverables only when the customer actually needs them.

The normal project workflow still requires starter files, independent checks and confirmation. Changing the target list before confirmation produces a new recap. The worker brief lists direct input producers and their checks, plus the tasks and final targets that need each output. It contains no new source files or private tests. Workers under the same manager receive the same interface detail as those in different teams.

## What this check can miss

The planner follows declared links. It cannot infer an omitted requirement from prose or tell whether a function ignores an input at runtime. Test the joined result with cases where changing each helper’s output should change the answer. For this report, vary a reading and then move a window boundary across that reading.
