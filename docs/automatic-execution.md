# Run local developers and reviewers

A confirmed fixed mission can assign work to trusted Python programs, route their decisions, check accepted changes and leave a candidate for the owner. Each program receives one public packet. The example uses a bounded arithmetic search, a structural review and an independent clock calculation. No model, subscription or network is needed for this exercise.

## Try the PCM clock exercise

Use Linux with Python 3.11 or newer and a trusted checkout. Run from the repository root.

```sh
python3 -IBS tools/clock_demo.py --run ../clock-normal
python3 -IBS tools/clock_demo.py --interrupt --run ../clock-recovery
```

Choose a new directory each time, or omit `--run` for a temporary exercise. The demo replays agreement for this fixture only. See [PCM clock](../examples/pcm_clock/README.md) for the two tasks and the arithmetic that triggers a correction. The reviewer gives an example input and expected result. The developer searches again without receiving a replacement expression. Both the corrected proposal and the integrated files need two approvals.

The interruption test needs readable Linux procfs and pidfd support. A temporary copy of the first developer records each invocation and delays its first ticket. After observing a heartbeat, the harness verifies the process ancestry and command, kills the coordinator via its pidfd, and checks that the original worker finished once. It verifies all 11 calls, replays the audit and imports the exported PCM modules to check a second of packets. The temporary adapter includes a run-specific marker, so start a fresh demo to repeat the experiment. A retained directory contains the report in `clock-demo.json`, the files in `candidate/` and the evidence in `evidence.json`.

## Use a different project

Present the fixed mission with `python3 -B -m aura new RUN PROJECT`. Require [peer review](peer-review.md) in its scope. Pause for the owner's decision. Once they accept the actual offer through `reply`, begin automatic execution before any manual pickup. Keep the accepted project, roster and queue in place. Use the existing workflow for provider-routed designs.

```sh
python3 -B -m aura execute RUN --agents PATH/agents.json --trusted-agents --trusted-code --recover
python3 -B -m aura status RUN
python3 -B -m aura audit RUN PROJECT --rerun-trusted-code
```

Review the scripts and the code you authorize first. These are ordinary local processes with the account's permissions. A temporary directory and reduced environment provide no sandbox. Use only trusted inputs on a single cooperative host. The two permissions have different effects.

- `--trusted-agents` runs the configured adapters. Without `--trusted-code`, TeamWright can receive work and decisions but pauses at verification with `TRUST_REQUIRED`. Adapters themselves must observe the inspection-only review contract.
- `--trusted-code` also allows project execution. The first time this permission is supplied, both runs of each starter's public suite must show consistent assertion failures. After peer approval, the verifier tests components and then the combined candidate. Use the audit command on a completed run only if you trust these files.

Use the [example roster](../tools/clock_agents/agents.json) as a template. Each developer lists eligible task IDs. Tasks with fewer eligible developers are assigned first, breaking ties between equally loaded developers by name. Independent developers can work concurrently within the queue cap. A developer holds one active call at a time. Each reviewer needs a distinct name and distinct script bytes. These checks establish workflow roles. They cannot establish independent reasoning. Selected scripts, assignments and the deadline are bound to this run.

## Adapter contract

Provide a standalone Python script of up to 256 KiB. It runs with `-IBS`, a temporary working directory, and PATH, HOME and TMPDIR only. Use the standard library. Read a UTF-8 JSON object with `agent`, `role`, `task` and `packet` from standard input. Emit only one JSON object of up to 1 MiB on standard output and exit successfully within the configured 1–300 seconds.

- Developer packets include the ticket, brief, files and public tests. Return `ticket` and a `files` mapping containing the complete proposed source for each assigned filename.
- Reviewers receive the [review packet](handoffs.md). Copy `request_id`, `task`, `reviewer` and `handle`. Add `decision` of APPROVE or REQUEST_CHANGES and a concrete `note`. A veto closes the current review. The next attempt needs a new ticket and fresh votes. Repeating an identical rejected edit stops the run.

## Recovery and limits

The detached worker claims a unique call key in the same SQLite database before starting the adapter. A replacement coordinator waits for the original owner or consumes the saved answer. This prevents duplicate launches for that key with an intact database. The worker updates a heartbeat about every 250 ms. A heartbeat older than five seconds is stale. The heartbeat shows that the owner is alive. It cannot establish that an adapter is making useful progress.

- `--recover` runs a foreground supervisor. It permits one replacement after SIGKILL of a coordinator during journaled work on an open mission. It declines replacement during active verification or integration. `--steps` limits scheduling passes per coordinator process (default 192). A replacement gets its own pass limit. Task budgets and spent calls persist across processes.
- For an ordinary pause, repeat the execution command on the same directory. Inspect `execution.hold`, call status, heartbeat age and the next action in `status` before intervening. A step limit or a trust pause can return exit code 0. Only `READY_FOR_REVIEW` with `OWNER_REVIEW` indicates a finished candidate.
- An unavailable result, invalid decision, timeout or failed check requires inspection. A damaged or missing saved response blocks continuation. Keep the database intact and do not clear calls to force another attempt. Avoid mixing manual handoffs with automatic execution on one run.
- This test covers coordinator loss. It does not establish recovery after host failure, database rollback, supervisor loss or termination of the detached owner. The live owner enforces the process-group timeout. If the owner dies, external helpers may survive and require operator inspection. There is no automatic release, deployment or new model request.
