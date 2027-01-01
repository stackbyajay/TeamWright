# TeamWright v0.5.7 development checkpoint

## Scope

This checkpoint reproduces two grading defects in the v0.5.6 study. It adds an offline evaluator and regression tests while preserving the original study design.

The architecture section [Verified work between roles](../ARCHITECTURE.md#056--verified-work-between-roles) describes the original delivery. This checkpoint adds a separate evaluation API. It leaves the existing live path unchanged so the original record can be replayed.

## How the checks work

| Operation | Inputs and consequence |
|---|---|
| evaluation57.language_guide | Describes supported methods and the final worker's responsibility. A future coordinator must include these instructions explicitly. |
| evaluation57.public_helper | Runs one advertised helper example. Only this example can contribute to its provisional result. |
| evaluation57.public_observations | Takes a public contract and source map. Checks helpers and, when available, one nonempty combined example. Marked PUBLIC_ONLY. |
| evaluation57.grade | Checks five private examples per component and any declared five-row helper boundary sets. Both helper results must matter on a common correct nonempty example for consumer credit. |
| calibration57.windows | Copies the existing outage case and adds five separately counted helper examples. This is a regression fixture. |

A helper has two possible sets of checks in this calibration. Its five original rows and its five new boundary rows must both pass before the evaluator can score the consumer. Missing work retains its full denominator. A runtime error, unsupported method, wrong value, missing source or unavailable verifier has a distinct reason. Inspect the overall status plus the individual component and boundary records. Any future coordinator must treat an evaluator error as inconclusive and report unsupported syntax separately.

The evaluator reuses the isolated Linux children from comparison_grade and handoff56. The extra method names add and fromkeys are allowed only in a new disposable child. No changes to historical source modules, response text, role assignments or requests are required. The original seccomp and resource restrictions still apply. This is for trusted exercises on a local host. Python method support is a restricted subset. Physical separation of private data from the host is outside this checkpoint.

## Corrections verified

- The previous evaluator rejected valid uses of set.add and dict.fromkeys. Both are now exercised in helper and integration checks, alongside deliberately incorrect deduplication.
- A coverage helper previously earned 5/5 while returning negative time for a span before a reporting window. The additional checks include earlier disjoint spans, a zero-width window, and a mix of relevant and earlier spans where clamping the final sum would still fail.
- A reviewer reproduced a misleading diagnostic when a final worker redefined a helper. It now reports SHADOWED_HELPER distinctly from MISSING_HELPER_CALL. These two cases retain zero consumer credit.
- A proposed negative control reversed the input before deduplicating. The example list reads the same forwards and backwards. The regression now demonstrates why a public success alone cannot establish correct ordering.

All cases above are known development examples. Rechecking them cannot establish an improved model score. The historical withheld response remains absent. No score, team advantage or token saving is inferred for a future trial.

## Reproduce from this source root

Use Python 3.11 or newer on Linux with libseccomp.

    python3 -B -m unittest -v tests.test_evaluation57
    python3 -B -m unittest discover -v

The development tests use local examples. The helper checks cover only one part of the v0.5.6 comparison. A full replay requires the original study records.

## Next integration decisions

- Compare the evaluator against independently derived controls. Reproduce any disagreement before collecting new results.
- Keep the first answer, public observation and any corrected answer as separate records. Use only public information when asking for a correction. Reject the correction if the remaining budget is insufficient.
- Charge prompts, handoffs, clarification, feedback, generation and request time to the same per-assignment limits. Give all four approaches equivalent correction opportunities. Compare both first-pass and final outcomes. Keep withheld work in the denominator.
- Use six new assignments only after the scope and limits are confirmed. Maintain an independent verifier and two adversarial reviews. A hosted trial requires separate owner authorization.
