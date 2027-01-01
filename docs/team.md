# How an AI team joins a project

TeamWright 0.4.9 · [Architecture](../ARCHITECTURE.md) · [Timing and lessons](retrospective.md) · [Machine capacity](resources.md) · [Planning checklist](../skills/organisation/team-learning.md)

## A standing roster with temporary specialists

A profile is a named engineer for planning. A model is the engine behind that profile. Several profiles can use the same model. Sharing a model does not give them different training, independent judgement or a common memory. The project owner decides who is available and what skills may be tried. TeamWright chooses from these named options and proposes a staffing change when coverage is missing. It cannot create credentials, buy compute or employ a person.

| In a company | In TeamWright | What persists |
|---|---|---|
| Permanent engineer | A core profile available to a project | Profile configuration, authorised trials and independently replayed evidence |
| New specialist | A specialist named in the roster and selected for this mission | The current approval and its history. The next offer selects again. |
| Unavailable employee | A profile kept for history and excluded from staffing | Earlier evidence remains associated with the original profile. |
| Project induction | Approved public decisions, contracts, assigned checks and relevant interfaces | A versioned offer and the exact public packet |
| Programme manager | A deterministic coordinator that monitors the queue and identifies the next owner | Events, evidence, escalations and review notes |
| Independent quality team | A separate review role and private component and integration tests | Verifier decisions and the checked deliverable |

In a real company, experienced engineers often know why earlier decisions were made. No single person is guaranteed to know the entire project. Here the reliable memory is explicit. Never assume that a long-serving model retains prior conversations. Core members receive the same current public decisions as new members. A specialist incurs extra onboarding time. Historical notes stay with the manager unless an owner deliberately summarises a relevant decision in the public brief.

## Try an existing design without any inference

```sh
python3 -B -m aura staff docs/capacity/vibration.json docs/team/vibration-roster.json
python3 -I -B tools/check_team49.py
```

The first command reconsiders a closed vibration trial without changing it. The second executes a fresh rail-freight exercise with reviewed local fixtures. A test profile supplies prewritten code. The supervisor, queue, independent checks, lesson register and replay run normally.

### Give the lead a roster

Use [the example roster](team/vibration-roster.json). Include every named routing profile. Use the same stable project ID across related missions. Reusing a label with a different provider configuration does not transfer skill evidence. Declare the roster inside a design under `management` or create a new design from a planning file and a roster.

```sh
python3 -B -m aura staff PLAN.json ROSTER.json --write draft.json
python3 -B -m aura design draft.json
```

Use a fresh filename. For the next live offer put the reviewed draft in a **new** prepared project as `design.json`. Standalone planning files do not supply stubs, public examples or independent verifier tests. Once those files are ready, `aura new RUN PROJECT` presents the full goal and scope. Resolve questions and record the owner's explicit yes against the final version. The manager then runs eligible work with `aura supervise RUN --config FILE`. Each invocation may contact the approved provider. Inspection and trusted execution stay separate. See [operating instructions](supervision.md).

### Who gets the work

1. Group contracts by code owner and determine interfaces, dependencies and acceptance checks. Count one engineering assignment per module. Reuse the existing hierarchy with a maximum of three direct engineers per lead. Management roles are software responsibilities. They need not each be a model call.
2. Filter to available profiles covering the full skill set. Trial skills require explicit inclusion in that profile. Consider jobs with fewer candidates first. Prefer a briefed worker, stronger evidence and core membership, then balance work before breaking remaining ties by timing or name. The planner compares slot counts for its selected allocation. It does not enumerate every possible team.
3. If a specialist is selected, supply the approved public brief before confirmation. If a skill is missing, the recommendation names the module and required skills. Add or qualify a profile and submit a fresh offer. A planning change cannot silently move an accepted ticket.
4. Keep a single member on one assignment through review within a mission. Independent tasks can progress while another branch is blocked. The same profile may later perform a different assignment. Distinguish the number of assignments, active members, concurrency slots and coordination roles.
5. After the mission, temporary assignments end. No background process retains an employment relationship. A specialist left in the roster remains available for a later proposal. Mark a member unavailable or change the next roster to remove them from consideration.

## Study a new task before estimating it

The inputs are structured contracts. The lead uses declared risk, the number of checks and inputs, incoming interfaces, trial status, onboarding, known uncertainties and the modules marked novel. An unfamiliar task can be planned without historical measurements. This is an explainable heuristic. It relies on the quality of the analysis supplied and cannot discover every unknown from prose.

The low estimate starts at 4 minutes, adds 2 per contract, 2 for elevated risk and 2 per additional upstream module after the first. The high scenario starts at twice that base. Both add 1 minute per distinct input after the first and 2 for a specialist. Only the high scenario adds another base for novel work, 3 for trial skills and 4 for a declared uncertainty. Component review and final integration have separate ranges. The scheduler includes dependencies and availability. It excludes time waiting for approval, unrelated device use and retries. These starting values require calibration on real projects.

| Question | Effect |
|---|---|
| How long might the work take? | Use task analysis to create a low and high range. Late work prompts review. |
| What if a previous model was slow? | Show a warning and the estimated headroom. A missing observation is also visible. A qualified cold start may proceed with explicit limits. |
| What if the owner wants a soft date? | Use `management.target_minutes`. Missing this target prompts discussion. |
| What if the owner declares a binding planning constraint? | A supplied `deadline_minutes` or `--budget` constrains approval. It does not cancel an in-progress request when that planning time passes. |
| What limits actual work? | Explicit request timeout, token allowance, attempt policy, the independent 60-minute builder lease and verification limits. Split a module if it risks lease expiry. A forecast cannot authorise more spending. |

The old capacity-only format remains available for exact replay and retains its former strict checks. Use `staff` or include `management` to apply the new policy. The new path neither modifies nor reopens earlier missions.

## Learn from results

Use `aura timing RUN` for follow-up. A completed component needs independent verification before an early or late label is issued. Compare handoff time, provider time and review time before attributing a delay. Use [the review instructions](retrospective.md) to record the cause, overlooked assumption, evidence, author and next change. A fast return can mean useful reuse, a simpler requirement, or an incomplete implementation. Confirm the scope and quality checks before treating it as an improvement.

For the next offer, use `aura staff PLAN.json ROSTER.json --register lessons.sqlite`. The lead receives up to 48 recent matching project and module notes. They accompany the estimate as review material. They do not silently alter it or train the model. The owner can revise the brief, unknowns, staffing or scope in response.

Use `aura calibrate RUN` to summarise existing, bound Ollama receipts with full duration counters on a managed project. It starts zero requests. It reports slowest observed prompt and generation rates plus maximum startup for each profile. Incomplete responses, fixtures, timeouts and other providers supply no rate. Host identity is an operator responsibility. Validate that the environment is comparable before using a rate as a new planning input. This release has no fresh live throughput benchmark.
