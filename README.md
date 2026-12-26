# TeamWright

By **Ajay Kumar Nandam** ([@stackbyajay](https://github.com/stackbyajay)), assisted by OpenAI.

TeamWright helps a lead decide how much engineering work can happen in parallel and when a change is ready for human review. It turns a goal into a proposed team, asks for explicit approval, issues bounded assignments and tests the combined result.

The Python package and CLI retain their existing `aura` name. This project is a single-host pilot for trusted Python exercises. It also includes a separate C17 checker.

## Try it without a provider

Use Python 3.11 or later on Linux or another POSIX host. From the repository root, run the following three commands. No account, model download or service is needed.

```sh
python3 -B -m aura design examples/fieldlog/design.json
python3 -B -m aura demo runs/first-demo
python3 -B -m aura audit runs/first-demo examples/pcm --rerun-trusted-code
```

The first command compares worker limits for a board telemetry report. A parser and a window merger can run independently. A summary requires verified results from both. These estimates include one independent reviewer and a final integration check.

| Engineering slots | Low estimate | High estimate | Implication |
|---|---:|---:|---|
| 1 | 36 min | 72 min | The two independent jobs run in sequence |
| 2 | 28 min | 56 min | Both jobs start together |
| 3 | 28 min | 56 min | The third slot is idle while the summary waits |

These are planning scenarios. Actual time depends on model speed, the time needed for review and available resources. The example includes the public planning contract. Its held-out grading materials stay outside this repository.

The second and third commands exercise the scheduler and verifier with reviewed PCM teaching files. The demo uses a simulated confirmation and stored source code. It makes no model request. Choose a fresh run directory for each demonstration.

## Work with a real assignment

1. Start with `python3 -B -m aura design --goal "Describe the required result"`. The default interview is offline. With an explicit `--profile`, the selected provider can propose contracts for review.
2. For an executable exercise, a trusted project author supplies matching briefs, starter modules, public checks, private checks and an integration suite. See [the project guide](docs/team-design.md).
3. Present the plan with `python3 -B -m aura new runs/job path/to/project`. Review ownership, missing decisions, staffing, costs and deadlines. Only an explicit yes to the current offer releases tickets. No pauses the job. A correction requires another presentation.
4. Use the selected worker or ask the configured model for an inspectable proposal. A designed job allows one provider request per assignment. Expired or conflicting results are rejected.
5. Review the proposed source before executing it. Require independent component checks, then integration, then the owner's release decision. Keep incomplete, failed and untested outcomes visible.

## Architecture

```mermaid
flowchart TD
    G["Goal and requirements"] --> P["Lead compares team sizes"]
    P --> A{"Owner decision"}
    A -->|Revise| P
    A -->|Pause| H["No dispatch"]
    A -->|Approve| Q["Local queue"]
    Q --> W["Eligible worker"]
    W --> V{"Independent checks"}
    W -->|Expired| B{"Attempt left?"}
    B -->|Yes| Q
    B -->|No| X["Escalate"]
    V -->|Failed| X
    V -->|Release dependent work| Q
    V -->|All verified| J{"Integration"}
    J -->|Failed| X
    J -->|Passed| R["Owner review"]
```

**Legend** — Rectangles show work or recorded states. Diamonds show decisions. Arrows indicate the next permitted transition. A failed prerequisite blocks its dependants. Other eligible work can continue.

## Configuration and verification

- [Architecture and recovery diagrams](ARCHITECTURE.md) show the current workflow, proposed integrations and review checklist.
- [Team design and approval](docs/team-design.md) describes data contracts, roles and planning limits.
- [Local profile examples](docs/local-comparison.toml) and [hosted provider examples](docs/hosted-profiles.toml) use explicit selection. They contain no API keys.
- [VPS validation](docs/vps-validation.md) separates offline qualification from an optional hosted call.
- [Third-party notices](vendor/pstack/README.md) document the pinned pstack material.

Use `python3 -B -m unittest discover -v` to run the included regression suite. A C17 compiler and Make are needed for native exercises. Run `python3 -B -m aura --help` for all commands.

**Execution boundary** — The Python test runner uses temporary directories on the current machine. It does not isolate untrusted code from host resources. Inspect code and use an appropriate separate environment before executing external submissions. Keep credentials, working databases, private fixtures and raw conversations outside commits. A successful run permits human review only. TeamWright never publishes a release automatically.
