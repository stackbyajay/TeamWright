# Running a supervised engineering team

Version 0.4.7 · [Architecture and diagrams](../ARCHITECTURE.md) · [Lead checklist](../skills/orchestration/supervise.md) · [Test record](review-0.4.7.md)

## Try it offline first

Use Python 3.11 or newer on POSIX. From the extracted project directory, run these commands without a model, API key or network connection.

```sh
python3 -I -B tools/check_supervision47.py
python3 -B -m unittest tests.test_routing47 tests.test_supervision47 tests.test_dispatch47
python3 -B -m aura design docs/vibration-plan/design.json
```

The first command runs two disposable six-module exercises with reviewed sources. Expect one deliberately blocked run and one complete run. The second command checks the manager, assignment rules and handoffs. The third prints a staffing proposal. The planning input and local profile accompany the frozen [closed exercise](vibration-plan/README.md). The design command does not launch a job.

## Decide who can do the work

Use the installed `aura` command, or substitute `python3 -B -m aura` from source. The following command describes the example configuration locally.

```sh
aura route-profile --config docs/vibration-plan/local.toml --profile local_coder \
  --trial-skill adc --trial-skill detection --trial-skill differences --trial-skill validation
```

Look at the `routing` section of [the example](vibration-plan/design.json). For an executable project, define the required inputs, outputs, checks and costs. List required skills for every module in `needs`. Put the descriptors under `profiles` and supply a list of approved qualification `records`, empty if none. Keep credentials out of contracts. Use only trusted configurations and inspect the endpoint and model before dispatch. A descriptor identifies configured settings. It cannot guarantee that model weights or a hosted service have stayed the same.

The lead checks each module against one complete profile. It prefers a provider adapter over a custom fixture, then fewer unproven requirements, then the profile name alphabetically. If no candidate has coverage, the offer needs revision. A plan cannot combine partial matches across different workers for a single assignment.

| Route | What the owner is accepting |
|---|---|
| TRIAL | The named profile has permission to try specified skills for which evidence is absent. |
| FIXTURE | Prior replay for a custom worker supports a workflow exercise. |
| EVIDENCED | The supplied records cover every required skill on the matching provider profile. They document earlier accepted work, without guaranteeing a new result. |

## Operate one wave at a time

Uppercase words below are placeholders for an executable project, fresh run directory, local profile file and values printed by the CLI. The [parallel guide](parallel.md) explains the older workflow for designs without routing. Use `supervise` for routed work.

1. **Lead.** Use `aura new RUN PROJECT`. Review the goal, questions, module boundaries, dependencies, staffing, trial skills, timing scenarios, acceptance checks and spending limits with the owner. A correction requires a revised offer. A no withdraws the offer. Before resuming, present a fresh offer. Record `aura reply RUN yes` only after an explicit yes to that complete offer. For a new profile or changed scope, present the revised plan for a fresh decision.
2. **Programme manager.** Use `aura status RUN` to observe the queue. It does not issue jobs. `aura follow RUN --rounds 2 --interval 2` can reserve eligible work. It never calls a model. Use status alone for observation.
3. **Engineering lead.** Use `aura supervise RUN --config FILE` to start one eligible wave. Restrict it to one team with `--manager engineering-1` or one assignment with `--task a`. For serial inference, run one task at a time and wait for completion. The staffing cap alone does not enforce a serial policy. Supervision reports profile mismatches against FILE. Status has no configuration input and cannot detect them. A provider request may incur charges.
4. **Engineer.** Review the receipt, named worker and exact proposal without executing it. Submit an acceptable proposal with `aura submit RUN TASK PROPOSAL --worker WORKER`. Use the recorded worker, such as `provider-a`. Escalate an unusable proposal. Each designed job gets one attempt.
5. **Independent verifier.** Use `aura inspect RUN TASK` and inspect the returned source. For a rejection use `aura request-changes RUN TASK HANDLE --reviewer quality --reason "specific defect"`. For trusted code use `aura verify RUN TASK HANDLE --reviewer quality --trusted-code`. Verify the exact handle. Keep hidden checks and their failure details out of engineer prompts.
6. **Programme manager.** Read `supervision` in status. Continue only eligible branches. Report the root failure, affected jobs, already accepted outputs, missing tests and next owner. A pickup proves a reservation, never that the worker is still alive. Restore missing original evidence or settings before an unused lease expires. Escalate a spent or expired attempt without reissuing it.
7. **Independent verifier.** When `join_ready` is true, inspect the assembled source and run `aura join RUN --reviewer quality --trusted-code`. A failed or missing integration prevents acceptance. After successful integration run `aura export RUN`. For trusted exports, `aura qualify RUN PROJECT --rerun-trusted-code` replays the checks and produces records for a later plan. Have the owner review them before reuse.

## Operating limits

The local queue stores assignments, decisions and receipts. Roles describe responsibility. Operators on the same host must enforce separation of duties, confirm the origin of imported records and protect the working directory. Local hashes detect changes against retained evidence. They provide no independent authentication. No hidden manager inference, automatic retry, publication, merge or deployment is part of this procedure.
