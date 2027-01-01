# Delegate and replan · 0.4.2

A lead can see the complete hierarchy before accepting a plan. After approval a manager can release work within an assigned team, inspect progress and escalate blockers. Use the [PCM walkthrough](TeamWright-Delegation-0.4.2.html) for a worked example. The [architecture](../ARCHITECTURE.md) shows the reporting and dependency diagrams with legends.

## Reproduce the local exercise

From the trusted source root with Python 3.11+ on a POSIX host, run the following commands. The planner only reads a file. The checker uses separate temporary runs, simulated owner consent and known, inspected teaching code. It has no model dependency.

```sh
python3 -B -m aura design tests/fixtures/delegation/design.json --budget 96
python3 -I -B tools/check_delegation42.py
```

Six module owners report to three domain leads. The engineering lead coordinates the branches. One operator can cover the engineering lead, chief and programme roles. One quality role verifies each submission and the combined implementation. The single-host pilot labels these roles. It does not launch six model sessions.

| Planning budget | Slots selected | Time scenarios | Action |
|---|---:|---|---|
| 95 min | No feasible option | Fastest estimate 48–96 min | Revise before approval |
| 96 min | 2 | 48–96 min | Present both starting assignments |
| 128 min | 1 | 64–128 min | Present A first, B waits for capacity |

These are planning assumptions. The checker uses the first feasible two-slot plan on its normal and faulty branches. The separately confirmed revision reserves one slot. The exercise stops there for the revised mission.

## Run an approved workstream

Use `aura` after installation or `python3 -B -m aura` from source. Substitute actual run paths, project paths, task IDs, handles and role names for the uppercase placeholders. Each new goal needs a reviewable contract and executable checks. Use a distinct, trusted location for each run.

1. Use `aura new RUN PROJECT` and review the goal, constraints, unknowns, staffing options, deadline and `hierarchy`. The lead must resolve questions or revise the proposal and ask again. Only the owner's `aura reply RUN yes` on the latest complete version releases tickets. No pauses. A correction calls for an updated offer.
2. Read `aura status RUN`. Review `hierarchy.teams`, each task's manager chain, incoming and outgoing named values, required checks, the independent reviewer and `programme.timeline`. Each approved module has one write owner. A cross-team dependency releases only after its producer verifies.
3. Use `aura delegate RUN MANAGER` to claim eligible work for one subtree or restore its missing active packets. The returned `delegated_team.tasks` lists the full responsibility of the selected lead. Check `tasks` for actual stages. A busy team, pending dependency or a filled global window can yield no new ticket.
4. To request proposals for just that branch with an explicitly authorised provider use `aura parallel RUN --manager MANAGER --profile NAME --config FILE`. This may send the public packet to a provider. Use the [inspection and verification procedure](parallel.md) for each submission. The profile must be trusted. Omitting the manager selects the existing whole-mission path.
5. Use `aura follow RUN --rounds 10 --interval 2` for bounded, whole-mission follow-up. It can dispatch work across teams. For observation only, use `status`. Follow-up never approves a submission or launches an inference call.
6. Read `programme.teams` for verified totals, current owners and upstream causes. Read `programme.escalations` for action and route. An expired reservation and a missed planning estimate have different consequences. A missed estimate does not cancel a ticket or extend it. A failed predecessor prevents dependent work, while independent branches may finish.

## Replan after the old mission closes

A component failure can leave the run open for another branch. Wait for `programme.replan_allowed` and `state=BLOCKED`. A cancelled, successful or still-active run cannot use this command. The previous run stays intact.

```sh
aura replan RUN NEXT --budget 128 --cap 1
aura status NEXT
```

The destination must be new and outside the previous run and project folders. Use `--project NEW_PROJECT` to propose revised inputs. Retain the old project for audit. With no overrides the planner reconsiders the original permitted slot range under the old effective deadline. It can recommend a different number of active seats when the deadline changes. The source project's own limits still apply.

The offer records the old mission, prior scope identifiers, verified and failed tasks, attempts and budget. A new run can incur a new full budget. It carries no automatic approvals, provider calls, accepted source or previous test credit. Resolve open decisions again, compare the new assignment list and request explicit confirmation. An invalid change leaves the proposed destination available for a corrected command.

If a source or brief changes after approval, return to the approved version for that run. Check the relevant action again. Keep prior evidence and the database together. Approval, engineering checks and export are distinct decisions. A trusted-code flag is an operator assertion. This pilot cannot isolate arbitrary untrusted code, authenticate remote reviewers or make a release decision.
