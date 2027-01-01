# Parallel proposals · 0.4.1

Run one group of eligible engineering assignments at a time. The queue decides who can start. Each worker proposes source and stops. An operator inspects it before submission. An independent quality reviewer checks the submitted version and decides whether to execute it.

## Try the offline example

Use Python 3.11 or newer on one POSIX host. From the trusted source checkout run the following command. No service, API key, install step or network access is required.

```sh
python3 -I -B tools/check_parallel.py
```

The check uses a fresh temporary directory, simulated confirmation and a trusted local adapter that returns reviewed [teaching files](../tests/fixtures/summary). It refuses a changed fixture, checks the proposed source before submission and compares the review handle and source again before execution. The verifier checks task order, observed process intervals and the saved evidence. It deletes temporary runs on exit and prints a JSON summary.

| Scenario | Required result |
|---|---|
| Normal | Two distinct processes reach the barrier together. A counts successful builds, B validates the target. C cannot compose the report until both pass. Three calls and one join lead to `READY_FOR_REVIEW`. |
| Coordinator killed | While A and B wait, the script stops their coordinator with SIGKILL. Re-entry observes both pickups. The surviving workers complete, both proposals are recovered for inspection and the same integration and replay checks pass. |
| Cancelled | Two calls have started. A stale submission and export must both fail. No new call or final candidate is allowed. |

The barrier deliberately holds the first worker. Positive overlap proves the scheduling path. It cannot predict model throughput or a time saving. The example tests workflow mechanics using fixed solutions. Its eight replay checks are teaching cases available in the checkout. Use an unseen problem and independent grading material for model evaluation.

## Operate a confirmed project

Only an executable project with `design.json` and the required source and checks supports this path. A planning contract on its own is insufficient. Keep existing prepared missions on their established workflow. Values in capitals below are placeholders. Use the CLI as `python3 -B -m aura` from source or `aura` after installation.

1. Run `aura new RUN PROJECT`. The lead must restate the goal, open questions, acceptance checks, engineer and manager responsibilities, dependencies, time scenarios and request limits. Resolve open questions and review the updated offer. Only the owner can accept the latest complete offer with `aura reply RUN yes`. A no pauses the run. A correction goes back to the lead for a fresh decision.
2. Check `aura status RUN`. Select a trusted, explicitly authorised profile. A real provider can receive the public task packet and incur charges. The offline check above is a separate path.
3. Run `aura parallel RUN --config FILE --profile NAME`. Add `--model MODEL` if the profile requires it. The command launches at most the accepted number of independent assignments once. No implicit fallback or retry occurs.
4. Inspect each task in `inspections`. Read the exact proposal and receipt at the paths under `tasks.TASK`. If acceptable, use `aura submit RUN TASK PROPOSAL --worker WORKER` with that task's recorded worker. If the proposal is unsuitable, withhold submission and escalate it. Never execute it to decide whether to trust it.
5. The separate reviewer runs `aura inspect RUN TASK`, reviews the source and matches the returned handle. Use `aura request-changes RUN TASK HANDLE --reviewer quality --reason "specific defect"` for a rejected submission. A designed task has one attempt. For reviewed, trusted code only, run `aura verify RUN TASK HANDLE --reviewer quality --trusted-code` using the assigned reviewer.
6. Check status again. Repeat the parallel command when newly eligible jobs can start. Once `join_ready` is true, the independent reviewer checks the combined source and runs `aura join RUN --reviewer quality --trusted-code`. Export with `aura export RUN` only after successful integration. The owner decides on any further action.

## Read the programme manager's report

`status` reads the mission and reflects expired leases. It issues no work. `follow RUN --rounds 10 --interval 2` can reserve eligible work and restore an absent packet for the same ticket. It stops for inspection, issues, submission, integration readiness or a closed run. It never calls the model or executes a proposal.

| Stage or field | Meaning and action |
|---|---|
| `DISPATCH`, `CAPACITY`, `DEPENDENCY` | Check eligible work, occupied slots and `waiting_for`. An item under review still occupies its slot. |
| `AWAITING_PICKUP` | An unused ticket exists. A worker can claim it. |
| `PROVIDER_RESERVED`, `WORKER_RESERVED` | Pickup is durable. Worker liveness is unknown. Check the lease deadline and keep the reservation. |
| `MISSING_PACKET` | Use follow on the intact run directory to restore the same packet. |
| `INCOMPLETE_ARTIFACTS`, `INVALID_ARTIFACTS` | Recheck after both writes finish. Investigate conflicts and preserve the original files. Other branches can progress. |
| `AWAITING_INSPECTION`, `SUBMITTED`, `CHECKING` | The operator, then the independent reviewer, owns the handoff. None counts as verified. |
| `BLOCKED`, `EXPIRED`, `PREREQUISITE_FAILED` | Check the failure, `blocked_by` and available attempts. Escalate to the lead. A new plan needs the owner's confirmation. |
| `outcomes` | Per-invocation results. A rival coordinator may have claimed work first. Check the mission-wide `tasks`, `issues` and `inspections` for its results. |
| `executed: false` | This invocation did not execute proposed source. The selected adapter itself is trusted executable code. |

For `parallel`, exit 0 includes a successful no-op or waiting for inspection. Exit 1 indicates a reported failure, evidence issue, blocked run or cancellation. Invalid requests normally exit 2. Always read the state, verification count and integration status before drawing conclusions.

## Recovery boundaries

Resume in the same run directory. Preserve the database, identity, agreement, turns, outbox, proposals and receipts. A missing database or changed project requires investigation. Do not clear a pickup to force another call. If a worker dies after pickup, the request may have reached its provider. The one-attempt policy holds the reservation until expiry and rejects late handoffs.

A local timeout or cancellation cannot guarantee termination at a remote provider. This pilot does not authenticate role labels across hosts or sandbox custom adapters and submitted code. Run only trusted material in a suitable environment. The [architecture](../ARCHITECTURE.md) explains the ownership boundaries.
