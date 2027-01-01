# Independent review in a local mission

The existing queue can require one or two independent reviewers before the verifier runs any proposal or combined candidate. Each decision binds the bytes, ticket and attempt. Integration also binds the component check results. Approval lets the assigned verifier proceed. A passing integration leaves the candidate ready for the owner. No release or deployment occurs.

## Try the offline exercise

Use a trusted Linux checkout with Python 3.11 or later. The demo uses separate CLI processes, two parallel developer submissions and a deliberate incorrect wrap calculation. Its fixture confirmation applies only to the exercise. It uses saved reference implementations and scripted notes. No model, credentials or network access are needed.

```sh
python3 -IBS tools/peer_demo.py
```

Use `--run NEW_DIRECTORY` to retain the queue, packets, feedback, repaired files and evidence. Always reuse the same run directory for work on an accepted assignment. The demo alone requires a new directory. The PCM utility also [works by itself](../examples/pcm_progress/README.md).

## Enable in a project

Add a review request to a fixed mission's scope.json or a designed mission's design.json before presenting it. This example requests two reviewers. The planner selects the number using the [existing review policy](review-plan.md). Leaving out required keeps the previous advisory behavior.

```json
{
  "review": {
    "required": true,
    "risks": ["complex_subsystem"],
    "owners": ["audio-review", "test-review"]
  }
}
```

The owner sees the reviewers before confirmation. Keep the accepted inputs and original workspace intact. Reviewer names must be distinct from the builders, assigned workers and verifier. These are local workflow roles on a cooperative host. TeamWright does not authenticate people or guarantee separate model contexts. Independent reviewers should inspect the submitted files and write their own notes before sharing decisions.

## Review a submission

Use the normal mission commands for agreement, pickup and submission. Replace the names and handles below with the actual values. Inspect displays the proposal without executing it. Status identifies pending owners. No command here sends messages or starts inference.

```sh
python3 -B -m aura status RUN
python3 -B -m aura inspect RUN position
python3 -B -m aura peer-review RUN position HANDLE --reviewer audio-review --decision APPROVE --note "Cumulative wraps are preserved."
python3 -B -m aura peer-review RUN position HANDLE --reviewer test-review --decision APPROVE --note "The equal-offset case covers multiple wraps."
```

To return the submission, a pending reviewer can use `--decision REQUEST_CHANGES` and supply an actionable observation in `--note`. The review closes that submission without running it. The next dispatch carries the feedback if the approved attempt budget permits rework. Otherwise the task is blocked. A fresh submission needs fresh reviews even for identical files. Repeating the exact same approval while pending is harmless. Conflicting decisions and stale handles are refused.

After all reviews, the assigned verifier must independently inspect the trusted source. The commands below execute Python. Use only for code and tests that you trust. Temporary process isolation does not make unknown code safe.

```sh
python3 -B -m aura verify RUN position HANDLE --reviewer quality --trusted-code
```

Verify the other tasks in the same way. Then inspect the combined files and have each reviewer record a separate integration decision using the new handle.

```sh
python3 -B -m aura inspect RUN @integration
python3 -B -m aura peer-review RUN @integration MERGED_HANDLE --reviewer audio-review --decision APPROVE --note "Both modules use absolute frames."
python3 -B -m aura peer-review RUN @integration MERGED_HANDLE --reviewer test-review --decision APPROVE --note "The combined trace covers repeated and wrapped offsets."
python3 -B -m aura join RUN --reviewer quality --trusted-code
python3 -B -m aura export RUN
python3 -B -m aura audit RUN PROJECT --rerun-trusted-code
```

An integration objection blocks the mission and sends the issue back to the lead. It grants no extra attempt. The local database records the decision and its exact subject in one transaction. Reopen with status after a process restart. Verification lease expiry can return the same accepted submission for checking under its original budget. Keep the same database and do not replace or roll it back. Local receipt checks detect drift in the recorded workflow and assume trusted storage.

The separate `aura.durable` local Ollama runner still owns model heartbeats and transport recovery. The peer-review command does not automatically dispatch a developer, call a model or install a service.
