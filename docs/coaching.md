# Manager advice and corrective delegation · 0.4.3

A direct manager can break a module into steps, clarify a detail with its engineer and assess the handoff. The owner decides scope. The queue controls tickets, leases and dependencies. Quality controls acceptance. No manager command executes a proposal.

## Try the complete flow offline

From a trusted checkout on POSIX with Python 3.11 or newer, run `python3 -I -B tools/check_coaching.py`. The exercise uses reviewed, fixed code and simulated approval. It needs no model, key or network.

| Stage | Observed behaviour |
|---|---|
| Clarification | The clipping engineer answers whether retransmitted stereo samples count. The worker receives the steps. The separate limits assignment stays available. |
| Original failure | The limits implementation accepts a Boolean. Public tests pass. Independent checks reject it. Parsing, clipping and gap detection verify, while grading and reporting stay blocked. Export is refused. |
| Correction | The manager proposes checking the exact integer type before comparing the value. A new offer awaits confirmation. The original mission stays blocked. |
| Recheck | Only the limits engineer receives the correction. All six assignments go through verification again. A combined check and fresh replay cover 22 test methods. The result awaits human review. |

## Preview one public module

This optional command contacts the selected model. Use a configured local Ollama installation and an available model. The preview reads a public design with no ticket. It cannot dispatch or reserve work. Each invocation is a separate request.

```sh
python3 -B -m aura coach-plan tests/fixtures/delegation/design.json engineering-1 b \
  --config aura/profiles.toml --profile local --model qwen2.5-coder:7b
```

A manager should tell the limits engineer how to validate two non-negative integers. Parsing and packet counting belong to other assignments. The validator checks format, step count and links to checks. **Review relevance, technical correctness and edge cases yourself.** Two validly numbered steps can describe the wrong job. The [review](review-0.4.3.md) gives actual examples.

## Work on an approved assignment

Use `aura` after installation or `python3 -B -m aura` from source. Substitute your own paths, roles, references and profiles. A fresh [designed mission](team-design.md) starts with `aura new RUN PROJECT`. Resolve questions, restate the goal with staffing, timing, dependencies and acceptance checks, then present the revised offer. Only the owner's explicit yes to the current complete offer starts work.

1. Read `aura status RUN` and find the assignment's direct manager, builder, current stage and lease. A parent who can dispatch the branch cannot coach in place of its direct manager.
2. Request advice using `aura coach RUN MANAGER TASK --profile NAME --config FILE`. The stage selects the actions below. Use a profile authorised for these public details and costs.
3. If asked, have the assigned engineer run `aura answer RUN TASK QUESTION_REF "One public implementation detail." --engineer ENGINEER`. Use the question's exact `ref`. The answer cannot change a requirement. For a scope change, pause and return to owner review.
4. Optionally ask the manager for steps after the answer and before pickup. With or without that follow-up, the clarification reaches the assigned worker. Use `aura parallel RUN --manager MANAGER --profile NAME --config FILE` for an authorised engineering wave. Manual workers must read the original outbox and the guidance returned by `pickup`.
5. Inspect proposals and receipts using the [verification procedure](parallel.md). Check exact source before running any trusted-code command. The verifier reviews the submitted handle. Only successful component checks release dependants. Integration and release remain separate decisions.

| Current state | Manager response | Effect |
|---|---|---|
| Dispatched and awaiting pickup | `guide` or `ask` | One plan or one question. A question places this task in `AWAITING_ANSWER`. |
| Answer recorded before pickup | `guide` | One optional follow-up. A competing pickup wins if it happens first. |
| Worker reserved, submitted or checking | `assess` | A progress snapshot can support a handoff. No source execution, approval or ownership change. |
| Blocked mission with a failed module | `correct` | A new proposal is possible. No automatic retry. |

Use `tasks.TASK.coaching` to inspect decisions. Historical assessments can age. Use the current stage, inspection records and verified counts to determine what to do. `aura follow` stops for clarification. An unanswered question occupies its slot until resolved or expired. Other eligible tasks can proceed within capacity.

## Carry a correction into a fresh proposal

```sh
aura coach RUN MANAGER TASK --profile NAME --config FILE
aura replan RUN NEXT --correction CORRECTION_REF
```

Select a recorded `correct` reference. Review the previous failure, proposed steps, budget and team. Use a fresh directory outside the previous run and project. Answer all requirements questions again. The design, agreed decisions, effective outcome, ownership, interfaces, target sources and checks must still match. Scheduling may change within these limits.

Revision text on a correction-bearing offer is a discussion note. It cannot replace the outcome sent to the manager. For a new outcome or checks, use `aura replan RUN NEXT --project REVISED_PROJECT` with a fresh destination and omit `--correction`. Only an explicit yes to the new complete offer can issue tickets. Keep the original evidence. Prior verification does not carry over.

## Limits, privacy and recovery

- The manager receives one public contract, goal, outcome, agreed decisions, constraints, handoffs, stage, limited status facts and any clarification for that task. Keep these fields public. The request excludes source, tests, execution tickets, raw reviewer messages and provider secrets.
- Each call requests at most 768 output tokens and has a 180-second local deadline. Lower profile limits apply. A single check requires two distinct steps. Multiple checks allow 2–12 steps covering all checks. Engineering budgets are separate. Forecasts exclude manager time and cost. The manager adapter does not independently meter billable usage.
- Live coaching requires an explicit command, with at most one plan, optional follow-up, assessment and correction per ticket. A timeout, invalid reply or stale result consumes that phase. A crash can leave `RESERVED`. Do not replay the request. A reservation alone permits pickup. A recorded unanswered question holds it. Normal lease expiry and escalation apply.
- The original outbox stays unchanged. The receipt identifies the original and augmented requests. Local checks detect mismatched records on trusted storage. Someone controlling all files could rewrite them. Role names are local labels.
- This pilot assumes trusted local code, providers and operators. It has no autonomous polling daemon, remote identity service or isolation for arbitrary generated code. See [architecture and legends](../ARCHITECTURE.md).
