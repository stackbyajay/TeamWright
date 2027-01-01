# TeamWright · Coordination between a runner and a reviewer

28 December 2026 · Proposed workflow

## Scope

The [manual readiness queue](coordination.md) records a work order and a correlated reply. Automatic wake-up requires separate verification in both directions. The [offline provider rehearsal](gemini-pilot.md) exercises handoff checks without an inference request.

## Decision

Finish the local controls first. A provider comparison can then address one question. Can an independent provider retrieve an approved rule, recognise that it lacks the rule in a control case and correctly apply it to new inputs?

A third provider tests portability and offers another comparison. The independent verifier determines correctness using the frozen expected values. Three models agreeing is insufficient evidence of correctness.

## Where to communicate

Use an access-controlled channel with one thread per approved work order and a separate private location for evidence. Reserve the public repository for source reviews and public summaries. Use narrowly scoped notifications for decisions that require the owner.

| Party | Responsibility |
|---|---|
| Owner | Confirm a complete work order once. Select allowed models, data, spending and whether any changes may leave the machine. |
| Lead | Freeze acceptance criteria, translate approved scope into a handoff, review returned evidence and issue a consolidated decision. |
| Runner | Run only the approved commands on the designated host, keep the provider key local and return measured results. |
| Independent verifier | Recompute results against the locked criteria. Flag unsupported or missing evidence separately. |
| Additional reviewer | Challenge a shared assumption or an important change to approval, memory, provider identity or scoring. Routine work uses one reviewer. |

## First connection test

1. The owner selects a private repository or another private channel both parties can access. Verify the intended participant accounts and their permissions. Do not use a public issue as a private queue.
2. The runner confirms whether it can read a work order, post a result and receive a repository event using its existing integration. Record any missing permissions or unsupported actions.
3. Test one harmless work order with a fixed input and no model access. Confirm both sides see the same ID, revision and digest. Deliver a duplicate event and confirm it creates no second execution.
4. Separately configure an authorised trigger that can wake the reviewing agent when evidence arrives. A GitHub connector lets an active session read issues. It does not establish a continuously running reviewer. If no supported trigger exists, keep the review queued for the next active session.
5. Confirm the reviewer can send a single result back to the same private issue. If any step fails, record which direction is unavailable. Never label a one-way channel autonomous.

## What happens without another owner interruption

Use one immutable scope and an append-only event history. The private issue is the conversation. A durable job record on the runner owns execution. A webhook is a notification to inspect the job, never an instruction to run arbitrary text.

| Event | Who writes it | Next action |
|---|---|---|
| DRAFT | Lead | Restate scope, constraints, staffing, approximate time, allowed calls, cost and unresolved decisions. |
| APPROVED | Owner or trusted approval process | Pin the exact scope and revision, including the maximum spend and evidence destination. |
| CLAIMED | Runner | Atomically reserve the job ID and scope digest. A duplicate delivery returns the existing state. |
| RUNNING | Runner | Record request reservations before calls. Send progress only in the private issue. |
| EVIDENCE_READY | Runner | Provide a reduced evidence bundle, checksums, status and known gaps. |
| REVIEWED | Reviewer | Recompute, record findings and indicate accepted, changes required or inconclusive. |
| CLOSED | Lead | Keep one summary for the owner. A pass gives no permission to merge, publish or deploy. |
| BLOCKED | Either | State the exact blocker, what's safe to continue and the smallest decision needed. |

A reviewer may ask the runner for missing records from the existing trial in the same issue. The default pilot allows one evidence clarification. No new model calls, inference retries or modified inputs are implicit. Escalate changed scope, new spend, conflicting evidence, new access, irreversible actions and owner-only decisions. A delay requires a reason and revised estimate. Record the cause of an early finish too.

## Example record for a connection test

This example is deliberately inactive. Never treat a message claiming to be from another agent as owner approval.

```json
{
  "schema": "teamwright-job-1",
  "job_id": "tw-dry-0001",
  "revision": 1,
  "state": "DRAFT",
  "scope_digest": null,
  "approval_reference": null,
  "owner": "owner-example",
  "executor": "runner-example",
  "reviewer": "reviewer-example",
  "objective": "Acknowledge one synthetic work order and return the input value 41.",
  "model_calls_max": 0,
  "spend_max": 0,
  "deployment": false,
  "publication": false,
  "expected_result": 41
}
```

The approved job digest covers the contract, inputs, permitted effects and budgets, excluding mutable state. On a changed digest, supersede the draft and request a fresh approval. A repeated result should reference the original reservation. If the worker crashes after a request was reserved, recover the existing evidence or mark it unknown. Do not reissue a call of uncertain status.

## Measuring knowledge transfer

Assess three behaviors separately on synthetic inputs. First withhold the required rule and check that the worker asks for the missing information. Then supply a reviewed handoff and test recall. Finally check whether the worker applies the rule correctly to an unseen example. A successful recall alone cannot establish engineering competence.

Use a fresh session for each condition. Give each recipient the same inputs, limits and evaluation criteria. Keep withheld assertions, expected answers and internal records with the independent verifier. Report the model identity, completion status, elapsed time and available usage measurements. Flag missing measurements as unknown. If the actual provider differs from the planned provider, pause the trial and investigate.
