# Partition engineering work

Extract an independently testable module and one observable failing example for each assignment. Use separate write scopes. Introduce a predecessor only for a true ordering constraint. Shared interface changes require one owner. Define the product-level test before a worker starts. The pilot supports ordering between isolated jobs, with cross-module behaviour tested at integration.

## Lead checklist

- Restate the observable output, explicit exclusions and unknowns. Ask for the one decision that changes ownership or time most.
- Write a valid input, an invalid input and a boundary case for each file. Define a shared example from input through final output. Include units, inclusive or exclusive endpoints and expected errors.
- Link every file to one builder, one manager and a distinct reviewer. The engineering lead resolves conflicting units or interface assumptions before either worker begins.
- Separate waits for a verified predecessor from waits for a free slot. A worker can begin after all predecessors verify and a slot opens. A dependency supplies ordering only. If one worker must import another worker's implementation, rework the module boundary for this pilot.
- Forecast the review queue and integration time. Keep a one-engineer option when a separate handoff adds no observable value. Ask for explicit confirmation again when the split changes.
- On a failed public example, return its exact input and expected result to the assigned engineer when rework is allowed. In a fixed one-shot evaluation, preserve the failure and stop. Keep held-out examples private.
