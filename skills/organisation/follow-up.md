# Follow up across teams

Inspect the durable status, current owners, lease deadlines and unresolved predecessors. Fill spare capacity without occupying pending review slots. When results arrive, show the reviewer the submitted change and the handle that identifies it. Escalate failed integration with the failing suite name even if all component checks passed. One failed workstream cannot erase completed evidence for another.

## Designed missions with parallel proposals

- Start with `aura status RUN`. Reconcile the approved team and compute limits, occupied slots, attempts, verified count and integration status. A pickup only proves a worker took the ticket. It cannot establish liveness or useful progress.
- Use `aura follow RUN --rounds 10 --interval 2` for bounded follow-up. Stop on a conflict or an inspection handoff. Only an authorised operator may request the next wave using `aura parallel RUN --profile NAME`.
- Separate outcomes from this invocation from the entire run's outstanding inspections and issues. For each exception name its owner, failed prerequisite or missing evidence, lease and next action. Continue independent work within capacity.
- A candidate with a matching receipt and packet still needs source inspection. Give the verifier the exact submitted handle. Count only verified jobs. Present integration separately. Escalate exhausted attempts to the lead and request explicit approval of any revised plan.

## Follow the approved schedule

Use `aura status RUN` to inspect `programme.timeline`, `teams` and `escalations`. Report elapsed and remaining planning minutes, delayed handoffs, verified counts, current owners and the first blocking prerequisite. A timeline alert is advisory. It cannot waive quality checks or extend a lease. A blocked branch and an exhausted mission are different situations.

Route a failed assignment through its direct manager to the engineering lead and chief. Keep integration issues with quality. Continue unrelated assignments. When the mission closes as blocked, ask the lead to prepare `aura replan RUN NEXT` and compare the old and proposed team, budget and checks. Wait for a fresh owner decision before issuing work.

## Clarification and advice

When a task shows `AWAITING_ANSWER`, identify the assigned engineer, question and lease from `aura status RUN`. Continue other eligible work. Recheck the current stage before acting on an assessment. Treat a model's status summary as advice and use the queue for progress counts. If the assigned manager recommends a correction, show the owner its steps and affected checks in a fresh proposal. Record a new explicit confirmation before starting work.
