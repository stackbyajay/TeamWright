# Plan independent review during scoping

The lead proposes a single panel for the entire assignment, including integration. The owner sees the proposed roles before the approval prompt. One verifier, `quality`, still checks the submitted code and runs the independent tests. Additional reviewers challenge the implementation and evidence separately.

| Work | Verifiers | Additional reviewers |
|---|---:|---:|
| Routine change with bounded interfaces | 1 | 1 |
| Subsystem with several inputs or elevated contract risk | 1 | 2 |
| Organisational memory, model migration or scoring change | 1 | 2 |
| Conflicting evidence | 1 | 2 |

Plans are advisory by default. Set `review.required` to `true` before agreement to [require the planned decisions in the queue](peer-review.md). The verifier remains responsible for trusted execution.

## Try two offline examples

Run the following commands from the project root. Both read local files and print plans. Neither dispatches work.

```sh
python3 -B -m aura scope examples/pcm
python3 -B -m aura design tests/fixtures/summary/design.json
```

The PCM scope assigns `review-code` to examine implementation and regressions. The summary design adds `review-evidence` because of elevated contracts and a consumer with multiple predecessors. Both reviewers should write their initial findings independently, then reconcile disagreements against the original tests. If a dispute remains, escalate it to the owner with the disputed evidence.

## State risks that a task graph cannot reveal

Add an optional top-level `review` object to a copy of `design.json` or a fixed mission's `scope.json`.

```json
{
  "review": {
    "risks": ["model_migration", "conflicting_evidence"],
    "owners": ["pat", "lee"]
  }
}
```

The accepted risk names are `complex_subsystem`, `organisational_memory`, `model_migration`, `scoring` and `conflicting_evidence`. Declare these explicitly. The planner does not infer them from words in a goal or automatically revise a locked mission after a dispute. If evidence conflicts during work, hold the release, involve a second reviewer, and present revised terms before changing approved work.

The planner also adds a second reviewer automatically for any of the following signals.

- More than three assignments, an input from two or more predecessor modules, an elevated contract or at least three contracts in one module.
- Novel work or a named uncertainty in a management study.
- A selected replacement employee, identified by a binding generation above one, working on trial skills.

These are planning heuristics. Multiple signals still produce only two assignments. Declared risks can increase review depth. They cannot remove a review triggered by the work itself.

## Interpret the record

- `review_plan` identifies the verifier, reviewers, review focus, covered tasks, owner labels, observed signals and declared risks. Without named owners, the names are role placeholders. With explicit owners, provide the exact number in implementation-first order. Names must be distinct even after case folding and separate from engineering, management, verification and roster identities.
- New offers show `staffing.verifiers` and `staffing.reviewers` separately. In the existing queue each task's `reviewer` is still the quality verifier. Only that role has authority to check or integrate code. The estimate covers that verification and the build, excluding the additional independent reviews. Account for reviewer availability separately. No additional model call or budget is implied.
- `PLANNED` means a review was allocated. It gives no evidence of a completed review or signed acceptance. The operator must match the labels to independent people or sessions, retain findings and verify resolution before release.
- Changing a risk or owner before confirmation refreshes the offer and requires a fresh yes. Accepted scopes retain the approved panel. Historical agreements replay with their original fields and counts. The low-level `intake.prepare(project)` retains the historical format for unannotated projects to support frozen experiments. Use `intake.prepare(project, review=True)` in new Python integrations. The CLI and dialogue paths select the new format for all new offers.
