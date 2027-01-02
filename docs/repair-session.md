# Recover a trusted Python repair offline

**v0.8.17-dev · 2 January 2027**. Use only reviewed Python files and public tests in a disposable, credential-free environment. The runner isolates imports in new processes. It grants normal local code execution rights. Keep the journal in a private directory outside the repository. It contains source and public failure excerpts.

## Reproduce the historical problem

Run `python3 -B -m tools.repair_demo`. The replay verifies the hashes from the saved printer exercise. On the same pixels, encoding two rows together produces one byte, while separate calls produce two bytes. The packer receives data from different rows in the same call. Two passing helper checks pin those files. The deliberately faulty change loses a single-row check, so the original integration remains active. The final corrected encoder is an existing synthetic control. It can request independent review only.

## Apply the same mechanism to another inspected project

Use a local filesystem with process locks and SQLite transactions. Choose a new private directory for each distinct assignment. Reopen the same directory after interruption. Load the original assignment afresh from trusted sources and keep its complete test ID list independent of the proposed patch.

```python
from aura.repair_session import RepairSession
from aura.verified_findings import PracticeJob

job = PracticeJob(mission, requirement, original_modules, public_tests,
                  tuple(expected_test_ids), builder, verifier)
session = RepairSession(new_path, job, components=checks_by_module)
before = session.start()  # Once only
after = session.attempt(ticket, before['revision'], inspected_modules)
```

Each file map supplies complete Python source strings by filename. Each entry in `checks_by_module` maps a filename to the public test IDs required to freeze that file. Use dedicated component checks and include interaction and regression tests in the full suite. The default limit is one proposal. Only an explicitly bounded offline experiment should change it. Start a resumed process by reconstructing the session with the same inputs and calling `current()`, never `start()`. Reconcile external human edits separately. This API never writes to a project checkout.

- Read `files`, `revision` and `failed` for the accepted state. Inspect the last history entry for the proposed edit, changed files, newly fixed or regressed test IDs and bounded public assertion evidence. Use `checkpoint(ticket)` to recover any earlier accepted source without moving the active revision.
- A spent ticket, stale parent, changed protected file, invalid scope or repeated syntax tree is refused before testing. The comparison covers the baseline and all proposals in this session. The syntax heuristic ignores comments, spacing, docstrings and some literal differences. It cannot identify every semantically equivalent rewrite. A distinct edit with the same failure set on the same parent twice triggers escalation. This is a stopping rule, not a root-cause claim.
- Verifier runs use fresh directories twice, including at baseline. A strict reduction in failed IDs is the only way to advance. A single lost pass defeats any net gain. Incomplete or inconsistent evidence, execution errors and timeouts preserve the accepted files and stop further attempts. Verifier repetition checks consistency. An independent correctness review is still required.
- Each proposal is recorded before running. Committing the result atomically changes which snapshot is active. A process death releases the writer lock. On the next open, an unfinished slot becomes interrupted and stays spent. No automatic rerun occurs. Only a distinct proposal can proceed when budget remains. Check the next action before continuing.
- The ordered journal checks for accidental changes, missing rows and stale source, policy, tests or runtime context. It assumes trusted local storage. Replacing the whole journal with an older valid copy, disk loss, host power failure and remote billing are outside this test. Keep a separate backup for disaster recovery.

## Architecture and verification

The session reuses the trusted runner, verification observations, Python source comparison, per-case repair decisions and single-host lease. It exercises E3, E5, E8, O6 and O10 in practice. E4 still requires independent prediction of a fresh fault. E9 and E10 still require repeatable live engineering delivery. The active qualification, worker prompts, attempt limits and review authority are unchanged.

Run `python3 -B -m unittest -v tests.test_repair_session tests.test_verified_findings` to exercise actual staged files, forced coordinator loss, replay blocking, helper preservation and incorrect evidence. Four tests deliberately terminate disposable child coordinators.
