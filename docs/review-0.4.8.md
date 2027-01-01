# TeamWright 0.4.8 · Independent checks of planning and recovery

27 December 2026 · Ajay Kumar Nandam (@stackbyajay), assisted by OpenAI

**Offline orchestration passed. The vibration monitor remains blocked.** The new planner asks for a revised offer in the historical stress scenario. A separate six-component simulation shows how to finish unrelated work, escalate a defect and obtain a new decision before attempting a replacement. There were zero new live calls, no manual model edits and no new model qualifications.

[Operating guide](capacity.md) · [Architecture and legends](../ARCHITECTURE.md) · [Measured results](qualification/0.4.8/checks.json) · [Original trial](review-0.4.7.md)

## What the lead would change

The previous run allowed 600 seconds and 512 generated tokens per request. We tested that allowance against the slowest archived request-wide prompt and output rates of 5.80 and 0.27 tokens/s. We charged 67.13 seconds of startup on each request and added a discretionary 10-second reserve. Every rate and time is specific to this historical environment. The archived excerpts provide limited observations. The complete server log was unavailable.

| Assignment | Scenario input and output tokens | Forecast | Historical outcome |
|---|---|---|---|
| A · Decode samples | 650 and 512 | 2,085.496 s | Timed out at 600.141 s including bookkeeping |
| B · Validate limits | 636 and 60 | 409.009 s | Responded in 345.319 s but accepted invalid input types |
| C · Calculate changes | 650 and 512 | 2,085.496 s | Held for A |
| D · Find shock runs | 650 and 512 | 2,085.496 s | Held for A, B and C through dependencies |

The 512-token rows test the full allowance. C and D have hypothetical inputs. B reuses completed request counts, so it is a retrospective check. With 650 prompt tokens the estimate leaves room for 110 generated tokens. The actual timed-out request produced at least 115. A conservative estimate can undershoot throughput. It cannot tell the lead how many tokens a correct implementation needs.

The lead returns `NEEDS_REVISION` before dispatch. On reading the original run, the supervisor separately assigns the timeout and implementation failure to engineering-1. The historical contract had no capacity records for alternatives. The original 6 passed, 1 failed and 26 untested checks remain unchanged. Neither downstream job consumed a call. Integration was withheld.

## What happens after failure

The PCM control uses six modules and local fixture workers. In the first mission A and B started together. B failed validation. C and D could still finish. The supervisor preserved the three verified results, held E and F, identified the responsible engineering lead and offered one feasible alternative. The slower replacement was excluded. No retry occurred.

The revised mission had zero inherited approvals. A simulated owner accepted the changed offer. All six modules ran again under a one-slot cap. Independent component checks changed the integration gate to `READY`. The integration check then changed it to `COMPLETE`. An exported replay produced six fixture-only records. The original failed run remained unchanged. This exercises recovery logic without assigning model credit.

## Two adversarial reviews

| Reviewer | Failure found | Correction and repeated check |
|---|---|---|
| Capacity and allocation | Changed timing values could retain the old source digest. | Bind imported fields to their observation and verify the archived scope. Mutated or incomplete imports are rejected. The ID checks consistency and does not establish authorship. |
| Capacity and allocation | An expensive option could displace a feasible set of smaller budgets. A blocked plan could still list an unaffordable equal-cost alternative. | Reserve minimum feasible caps first. Four 60-token caps fit 240 and fail at 239. An infeasible 2,047-token plan cannot offer a 512-token replacement for one of four 512-token assignments. |
| Supervision and recovery | Missing consent history or missing failure evidence could leave the board reporting success or suggesting a new run. | Reconcile approval, proposal, receipt, packet, output and integration records. Withdraw readiness on evidence loss and require restoration before replanning. |
| Supervision and recovery | Ownership, counts and eligibility could disagree across views. | Use the same reconciled board. Race two coordinators at one and two slots, remove evidence and restore it. Each eligible job was picked up once and evidence gaps went to programme management. |

Independent arithmetic checks matched 12,000 exact reference calculations. A second probe enumerated candidate combinations for 5,000 small scenarios, including 1,393 ties and 2,208 affordable substitutions. These counts are separate from the automated regression suites. The three new modules contain 20 planning, 15 recovery and 7 observation tests. Both distributions run these same 42 checks.

## Boundaries for the next decision

Capacity checks are opt-in. The cap applies to active assignments in one mission and includes review time. A single slot held for missing configuration delays its siblings until resolution or expiry. Multiple missions sharing a host need separate resource coordination. The deterministic allocation order favours earlier modules after preserving overall coverage. It cannot optimise correctness.

Before a new live assignment, measure the intended host and estimate demand from representative complete responses. Agree any adjusted limits, decomposition or model change explicitly. Keep type checks independent of the time forecast. No new model, paid call, publication or deployment was authorised by this exercise.
