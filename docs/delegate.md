# Delegate the next ready work

Use this command after the owner has confirmed a workforce design. Point it at an existing run folder, separate from the project and the workforce database. Keep the same workforce database available through `AURA_WORKFORCE`.

```sh
python3 -B -m aura.delegate "$run"
```

The existing `aura delegate` command targets one manager. The `aura.delegate` module checks all direct managers and returns the combined operational report. Confirmation normally releases the first window. Run one cycle after a meaningful change, such as a completed component check or a coordinator restart. The coordinator finds each ready task's direct manager and hands the manager that task through the existing queue. It chooses no replacement and makes no model call. Running the command again does not spend a second attempt. No background process is installed.

## What one cycle does

1. Check the accepted scope, the current project and the stored assignment evidence. Detect interrupted or outdated work using the existing queue and supervision checks.
2. Consider the initial eligible window. Reserve tasks through their direct lead, subject to the accepted worker cap, employee availability, current onboarding and verified prerequisites. A named worker has at most one active assignment in this mission through component review.
3. Recreate a missing packet for a reserved assignment only when the employee and prerequisites still match. Preserve an existing conflicting file. Flag a pre-existing packet, proposal or receipt for an unclaimed task before spending its attempt.
4. Read the queue again. Report which tasks can be picked up, who owns each next action, which results remain usable and which work needs intervention. The queue rechecks eligibility again at pickup.

One cycle can overlap another. `claims_observed` records attempts that appeared between the two reads. A peer may have made the claim. `awaiting_pickup` lists currently usable assignments, including earlier ones. A packet path is relative to the run directory. The original worker command must still reserve the assignment before doing any work. A list, path or earlier status is never proof of a current reservation.

## Reading the result

| Field or stage | Meaning for the programme manager |
|---|---|
| `tasks` | Each task lists the reporting chain, direct lead, builder role, assigned profile and model, reviewer, prerequisites, stage, owner and next action. The owner can change as the task moves to inspection or verification. |
| `alternatives_for_review` | New allocation plans include options from the frozen proposal. Check availability and prepare a new agreement before any substitution. |
| `AWAITING_PICKUP` | The original engineer can attempt pickup through the normal worker path. |
| `AWAITING_INSPECTION` | An operator must inspect the original proposal and receipt before submission. |
| `SUBMITTED` or `CHECKING` | Independent verification is pending or in progress. No dependent ticket can consume this result yet. |
| `WORKFORCE_HOLD` | Reconcile the employee binding, skill evidence and reviewed knowledge. Do not transfer the reservation to a different profile. |
| `ARTIFACT_CONFLICT` | Unclaimed work already has an artifact on disk. Preserve it and reconcile the files with the original queue. |
| `blocked_by`, `escalations` and `recovery` | Identify root failures, affected descendants and retained work. Independent work can continue within the original scope. A changed assignment requires another approval. |
| `recovery.integration_gate` | READY permits a separate combined check. COMPLETE means verified evidence is available for owner review. Neither state publishes anything. |

Exit 0 means the coordinator observed no active escalation. Work may still be pending. Exit 1 reports an escalation, blocked run or cancellation. Exit 2 means the coordinator could not validate or complete the cycle. Recheck the durable queue before resuming because a prior claim may have succeeded. Files and processes share a trusted host. A cycle cannot prevent later changes to external artifacts or guarantee availability across other missions.

## Verify offline

```sh
python3 -B -m unittest -v tests.test_delegate54
```

The suite uses the local workforce fixture, a simulated worker adapter and real queue, component and integration checks. It covers two employee assignments, a concurrent restart, missing and conflicting packets, changed inputs and employee identity, and a rejected component whose independent sibling passes. The coordinator does not perform the separate worker or quality actions exercised by the tests.
