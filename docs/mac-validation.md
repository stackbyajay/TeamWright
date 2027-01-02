# Mac validation for the v0.8.36 source line

This companion change targets the [PR #11 source](https://github.com/stackbyajay/TeamWright/commit/2d51a9eabb36cb34e37c4d569b1c5d06a308bda1). It adds a portable check for planning, delegation, budgets, review, PCM reasoning and offline profile handling. The application, candidate runner and full Linux validation gates are unchanged. No live inference, deployment, administrator access, package installation or keys are needed.

## Run the portable checks

Use Git and Python 3.12 as a regular user. Obtain the full **companion** commit and tree IDs from the reviewed PR, separately from the checkout. Use a new directory and keep logs outside the repository. The original PR #11 commit does not contain this tool.

```sh
git clone --single-branch --branch fix/v0.8.36-mac-validation https://github.com/stackbyajay/TeamWright.git tw-mac-check
cd tw-mac-check
git rev-parse HEAD 'HEAD^{tree}'
git status --porcelain --ignored
```

Compare both IDs with the retained values and require an empty status. Set COMMIT and TREE to the independently retained IDs. Do not derive the expected values from a checkout you are trying to verify.

```sh
python3.12 -IBS tools/mac_check.py --commit "$COMMIT" --tree "$TREE"
git status --porcelain --ignored
```

The command compares the checkout to the Git archive and tests an extracted copy. It uses a temporary home and a restricted environment. The test process blocks ordinary Python socket and subprocess events. This guard catches accidental calls in reviewed tests. Use trusted code only. The guard does not sandbox arbitrary submissions.

| Field | Expected result |
|---|---|
| Original inventory | 2,664 unique names with SHA-256 `09092a9da002c83e825fcc3e04bec2eab358379293470fda5f66fd70c10e945a` |
| Original methods executed | 194, chosen before testing |
| Validation controls | 10 |
| Total selected | 204, all must pass with no skips or errors |
| Original methods outside this check | 2,470, including unassessed and Linux-specific methods |
| Full qualification and Linux isolation | NOT_TESTED |

Exit 0 with PORTABLE_PASS covers this selection only. Exit 1 means a selected method did not pass. Exit 2 indicates a precondition or execution problem. Keep the report and exit code, even for a failure. Report unsatisfied methods by ID. Do not send raw environment dumps or credentials.

The selected review-study unit tests simulate the trace backend. Real isolation, native builds, adapters, delivery, recovery and provider compatibility require separate evidence. No code changes turn a Linux failure into a Mac skip. The ordinary `make test` and `unittest discover` commands still request the full suite. Run them on the supported Linux host, where a missing sandbox or skipped check must remain visible.

## Understand the earlier count

Discovery counts methods. The unittest summary counts methods that started. One error or skip in setUpClass can prevent an entire class from starting. Here is a testable explanation for 2,581 starts on a checkout containing 2,664 methods.

| Fixture groups in the original checkout | Methods that would not start |
|---|---:|
| Four explicit Linux setup skips in exercises51, grade55, handoff56 and human_eval50 | 23 |
| Two restricted judge setups in trace62 and state63 | 27 |
| Five shared dispatch setups in dispatch813, interrupt813, journal813, reconcile813 and signoff813 | 33 |
| Total | 83 |

These numbers come from the class inventory. Check the actual setup errors and skip reasons to confirm the explanation on a given machine. The arithmetic alone cannot explain the remaining failures. The Linux execution path uses libseccomp, namespaces and bubblewrap. Do not remove those checks or run submitted code without isolation to obtain a passing result.

## Validation checklist

| Revision | Decision | Evidence and remaining work |
|---|---|---|
| 0.8.36 Mac companion 1 | Keep the original version, test IDs and Linux gates. Add a separate offline selection. No change to the scoring rubric or upstream dependencies. | Preliminary Linux rehearsal passed 204 checks. A native Mac report is required. Preserve the earlier failed full-suite result and distinguish discovery from execution. |
