# Team design and approval

## From a goal to a queue

A lead can propose named contracts or start with a plain-language request. The local planner checks the data flow and assigns one owner to each file. It checks the graph twice, first by produced value and again after grouping changes to the same module. Missing inputs, duplicate producers and circular handoffs stop the plan.

See [the public example](../examples/fieldlog/design.json). Every contract names a module without its extension, declares the values it reads, produces a single named output, states an observable check and assigns standard or elevated risk. Use lowercase identifiers. List inputs supplied outside the project separately. Each question needs an `ask` field and may have explicit `choices`.

The design file includes worker and compute limits. The supported range is 1–12 module assignments and up to four simultaneous reservations. A separate quality role verifies submitted changes. The lead and programme manager are logical roles that one coordinator can cover. Larger plans can include domain leads. The queue holds each reservation until verification finishes.

The planning prior starts at four minutes per target. Add two per contract, two for elevated risk and two for each predecessor after the first. Double the result for the high scenario. Review takes two or four minutes and integration takes four or eight. These assumptions are deliberately visible. They are not provider latency predictions.

With no deadline the planner prefers the fastest high scenario, then the fastest low scenario and then fewer slots. Given a deadline, it prefers the smallest team whose conservative time bound fits. If the deadline or output allowance cannot be met, revise the request before trying to approve it. For example, compare these two previews.

```sh
python3 -B -m aura design examples/fieldlog/design.json --budget 55
python3 -B -m aura design examples/fieldlog/design.json --budget 72
```

## Project inputs

Choose either `design.json` or the existing prepared pair of `mission.json` and `scope.json`. A contract-only preview can run without any Python files. For an executable mission supply the following inputs under a separate project folder.

| Input | Purpose |
|---|---|
| `brief_MODULE.md` | Public task and interface contract |
| `base/MODULE.py` | Starter with reproducible failures |
| `public/test_MODULE.py` | Examples available to the engineer |
| `private/test_MODULE.py` | Independent acceptance checks |
| `private/test_integrated.py` | End-to-end checks against the combined implementation |

The [PCM example](../examples/pcm) shows the prepared format. Its tests are public teaching material. Use separately held grading checks for a new real assignment.

## Owner and reviewer workflow

Present a complete project with `aura new RUN PROJECT`. Use `aura status RUN` to see blockers and owners. An explicit `aura reply RUN yes` accepts the latest complete offer. Use `aura reply RUN no` to pause. A correction reopens the plan. Use `aura revise RUN "Revised outcome" --answer KEY=VALUE` and review the result again. A changed project must be reconfirmed.

For a designed job, `aura propose RUN TASK --profile PROFILE` reserves the ticket and stores a single proposed change and a receipt. A failed request consumes the attempt. Inspect the output before submitting it with `aura submit RUN TASK PROPOSAL.json --worker WORKER`. Use the exact path and worker label printed by the proposal command. Review the source with `aura inspect RUN TASK`. The independent verifier checks the current review handle before using any trusted-code options. No automatic merge follows a pass.

A status report distinguishes capacity, pickup, verification and dependency waits. A restart resumes the saved run. Keep its database, identity, requirements, turns, receipts and evidence together. Policies for older explicitly authored missions can allow bounded retries. See [the recovery guide](../skills/orchestration/recover.md).
