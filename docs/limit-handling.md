# Flag a limit and continue eligible work

This change is scoped to the TeamWright diagnosis collector. Existing v0.6.1 receipts remain replayable. No active study is upgraded in place. The older packet and job ID cannot be collected through this version. New packets use a fresh job identifier and include the new collector hash. Keep each model and study in a separate destination.

## What the operator sees

The collector emits a structured event on standard error as soon as a limit applies. The same event is written to a project and stage specific file ending in `.limits.json` before the next decision. The final receipt includes events, call count against the ceiling, known usage, unmetered calls, whether cost is known and the run status. The private grade repeats this information. A completed collection can be flagged even if every eligible stage ran.

| Observation | Action |
| --- | --- |
| Complete response at the token or elapsed ceiling | Record REACHED with zero excess. Apply all usual content and diagnosis checks. |
| Actual prompt tokens above the byte estimate but within 3,072 | Record INPUT_ABOVE_ESTIMATE. Proceed under the full reserved ceiling. |
| Projected input too large or insufficient funds to reserve the next full request | Skip that stage before dispatch. A later, smaller independent request may still fit. |
| Truncated, late or over-limit response | Count the attempt and all known usage. Discard it and consider the next independent project. |
| Local request timeout | Count one unmetered attempt and continue with the next independent project. |
| HTTP 429 or uncertain paid usage after timeout | Hold that provider for this run. Record the other stages as skipped. Never infer a reset time or treat unknown charges as zero. |
| Untrusted identity, corrupt evidence, invalid counters or other unresolved transport failure | Stop that collection for reconciliation. Preserve the reservation and the available evidence. No retries. |

The gate always runs before repair. Skipped or discarded stages yield LIMIT_BLOCKED. A correct diagnosis with a blocked repair still counts as a correct diagnosis. The original program stays selected. No failed project disappears from the denominator.

## Investigating a warning

Inspect the project, stage, action and reasons. For each measured threshold compare `actual`, `limit` and `excess`. A reservation shortfall is projected and consumes no money. A response records the provider's reported usage. The local breakdown, when consistent, separates load, prompt evaluation, generation and remaining wall time. Paid accounting separates input, visible output and thoughts in integer nano-USD, with thoughts counted once. The flags identify measured contributors. A reason such as HTTP 429 alone cannot distinguish provider quota exhaustion from a temporary rate limit.

Check `cost_known` before using the charge total. When false, totals contain only known counters. Reconcile with the provider before any new paid work. Malformed receipts or unexpected errors require a review of the recorded reservations. The destination cannot be reused. Do not substitute providers or repeat uncertain calls.

## Use and replay

From a source checkout, the offline preparation syntax for a separately authorized experiment is `python3 -IBS tools/judge61.py prepare DRAFT NEW_PACKET --job tw-unique` with a new lowercase identifier, e.g. `tw-pilot-02`. This uses the same controlled test tasks. It is not a fresh benchmark. Without a job argument, preparation reconstructs the archived packet for offline replay only.

Use the existing plan, verify, export and grade commands. A new paid collection also requires the operator's TEAMWRIGHT_LIMIT_RELEASE to match the destination-bound permit, alongside the existing the operator confirmation, fresh owner spending authorization and pricing checks. A plan digest alone does not establish permission to spend. This patch issues no calls and does not extend a prior approval.

The flags and reason counters are reconstructed from the immutable receipts on replay. Compare the externally supplied closure digest before relying on any verdict. A closure confirms a complete decision record, including skips. It cannot prove provider billing or guarantee correctness outside the tested inputs.
