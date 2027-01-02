# TeamWright architecture

TeamWright runs on one trusted host. A reporting line tells the programme manager who owns a problem. A data dependency tells the scheduler when a job may start. A review decision controls which result can enter integration. These three relationships serve different purposes.

## From a goal to a verified result

TeamWright connects a public work description to the existing agreement, queue and verifier. It accepts ordered or unordered contracts. A separate proposal can start with a natural-language goal using the same provider profiles as the engineering CLI. A planning model supplies proposed requirements only. The local planner owns staffing, timing and limits.

```mermaid
flowchart TD
    G["Owner goal"] --> D{"Public contracts available?"}
    D -->|No| I["Interview or model draft"]
    I --> C["Review interfaces and checks"]
    D -->|Yes| C
    C --> P["Group file owners and link producers"]
    P --> S["Compare staffing and deadlines"]
    S --> Q{"Questions or shortfalls?"}
    Q -->|Yes| C
    Q -->|No| H["Confirm the current plan"]
    H -->|Correction| C
    H -->|Yes| W["Queue eligible work"]
    H -->|No| N["Pause"]
    W --> O["Reserve a provider call"]
    O --> R["Inspect source and match receipt"]
    R --> V{"Independent verification"}
    V -->|Ready successors| W
    V -->|All accepted| J["Check integration"]
    V -->|Failed| B["Stop and escalate"]
    J -->|Failed| B
    J -->|Passed| F["Owner review"]
    classDef owner fill:#fff2cc,stroke:#936600,color:#352a00
    classDef work fill:#d9ebff,stroke:#335b9c,color:#123566
    classDef quality fill:#d9f1dc,stroke:#26743b,color:#153d24
    classDef stop fill:#ffe0d7,stroke:#b44021,color:#682011
    class G,D,C,H,F owner
    class I,P,S,W,O work
    class R,V,J quality
    class Q,N,B stop
```

**Legend** — Gold marks owner and lead decisions. Blue marks planning, assignment and generation. Green marks review. Coral marks a decision to pause, revise or escalate. Arrows show prerequisites. Each return to the queue releases only work with verified inputs. An independent branch may finish even if another branch is blocked.

### Responsibilities and reuse

| Component | Function |
|---|---|
| [Design](aura/design.py) | Validate the data flow, group changes by module, check the collapsed graph again and assign stable task IDs in topological waves. |
| [Forecast](aura/estimate.py) | Reuse the existing minute estimator and conservative bound. Compare up to four caps, holding reservations through verification. The one independent reviewer serializes reviews. |
| [Organisation](aura/organisation.py) | Keep the existing reporting tree and verification branch. The coordinator can cover the programme and engineering lead roles. Domain leads receive separate proposed coordination seats. Operators are advisory. Queue IDs remain the logical role names. |
| [Approval](aura/dialogue.py) | Freeze the selected cap, original requested ceiling, all alternatives, inputs, decisions, scope and one-attempt policy. Rebuild from the original options and compare the selected queue cap. |
| [Worker](aura/worker.py) | Reuse queue pickup and the built-in provider adapters. Apply the tighter of requested and profile limits. Keep the saved proposal and its receipt distinct from submitted source. Check them again at submission and audit. |
| [Quality](skills/engineering/verify.md) | Separate implementation from verification. Check the reviewed source against independent contracts, then verify the integrated result. |

### Scheduling model

The effort prior starts at four minutes per file, adds two per check, two if any contract has elevated risk and two for each additional upstream owner after the first. Double that result for the high scenario. The reviewer needs two or four minutes per assignment, plus four or eight for integration. These are transparent planning assumptions. The trial cannot calibrate real developer speed. The high and low runs start work immediately after the preceding verified dependency clears, subject to capacity. The conservative bound accounts for different submission orders.

With a deadline, select the smallest number of slots whose conservative bound fits. Without one, minimise high elapsed time, then low elapsed time, then slots. A design that cannot fit the deadline or total output allowance needs revision. The smallest acceptable team depends on the objective. A single-slot plan can be preferred when its longer elapsed time fits a declared deadline.

### Operational boundaries

The new contract path is opt-in. Existing explicit missions retain their agreement, retry and replay rules. A designed mission has one call per eligible assignment. A timeout or malformed output consumes that attempt. The cap covers requested generated tokens. Inputs, optional planning calls, external charges and billing rounded by providers are outside that cap. An expired client timer cannot stop an already running remote server. Installed custom adapters execute as the local user and must honour their own settings.

The final verification role, checked receipt, task graph and tests are local evidence. They cannot prove the identity of a remote user or independently authenticate a rewritten history. Accepting a plan never authorises deployment. General-purpose autonomous discovery from arbitrary repositories, reliable estimation and general model engineering ability remain open.

## Resource-aware planning and recovery in 0.4.8

### From task scoping to an approved queue

Existing contracts define module owners, interfaces and risks. Skills determine which profiles are admissible. A design with a capacity policy also checks host throughput and limits. The owner sees the selected profile, missing experience, estimated cost and available alternatives before a queue can be created.

```mermaid
flowchart TD
    A["Goal and acceptance criteria"] --> B["Lead scopes modules and staffing"]
    B --> C{"Open questions?"}
    C -->|Yes| D["Ask owner and update offer"]
    D --> B
    C -->|No| E["Find eligible skill profiles"]
    I["Profile limits and timing records"] --> F["Check time and output per module"]
    E --> F
    F --> G{"All jobs fit the total budget?"}
    G -->|No| D
    G -->|Yes| H["Present scope, costs and trial skills"]
    H --> J{"Owner decision"}
    J -->|Correct| D
    J -->|Pause| K["Withdraw offer"]
    K -->|Resume| D
    J -->|Yes| L["Lock design and bounded queue"]
    L --> M["Dispatch approved work"]
```

**Legend.** Rectangles represent data or actions. Diamonds are decisions. An arrow points to the next permitted step. The loop returns changed assumptions to the owner. No provider is contacted by the capacity calculation.

### How supervision handles a failure

```mermaid
flowchart TD
    A["Programme reads queue and receipts"] --> B{"Original evidence intact?"}
    B -->|No| C["Hold affected work and reconcile"]
    C -->|Restored| A
    B -->|Yes| D{"Task result"}
    D -->|Timeout| E["Review runtime and budget"]
    D -->|Code rejected| F["Review public contract"]
    D -->|Verified| G["Preserve exact handoff"]
    E --> H["Report owner and blocked descendants"]
    F --> H
    H --> I["Continue independent work"]
    H --> J["Propose eligible alternative or rescope"]
    J --> K["Fresh owner decision required"]
    I --> A
    G --> L{"All components verified?"}
    L -->|Pending| A
    L -->|Yes| M["Independent integration"]
    M -->|Failure| H
    M -->|Pass| N["Export for owner review"]
```

**Legend.** Solid links show decisions, data flow and follow-up. The two arrows leaving the failure report represent distinct actions. A replacement belongs to a new mission. A terminal failure never reopens the original attempt. Existing verified work stays in that run for inspection. New runs recheck every assignment.

### Implementation boundaries

| Responsibility | Existing mechanism | Change in 0.4.8 |
|---|---|---|
| Scoping | [Contracts](aura/design.py), [estimates](aura/estimate.py), [hierarchy](aura/hierarchy.py) | Apply a runtime floor to both planning scenarios and bound slots by requested concurrency. |
| Delegation | [Skill coverage](aura/routing.py) | [Capacity](aura/capacity.py) filters profiles and protects the minimum remaining output budget. |
| Consent | [Dialogue](aura/dialogue.py) and [intake](aura/intake.py) | Include the observations and allocation in the approval. Withhold replanning on inconsistent evidence. |
| Dispatch | [Queue](aura/queue.py), [pool](aura/pool.py), [worker](aura/worker.py) | Check effective limits before pickup, apply them to the request and check receipts. |
| Management | [Supervision](aura/supervision.py) and [programme](aura/programme.py) | Reconcile approved inputs, evidence and team counts. [Recovery](aura/recovery.py) classifies incidents and reports eligible alternatives. |
| Integration | [Verification](aura/engineering.py) and [audit](aura/audit.py) | Report readiness separately from completed integration. Preserve independent checks and replay. |

A single local host and mission are the scheduling boundary. The queue holds a slot through inspection and review. A cap of one also serialises these stages. Separate missions do not share a device-wide semaphore. An operator must verify imported measurements, credentials and the host identity. See the [guide](docs/capacity.md) and [study record](docs/review-0.4.8.md).

## Supervising a routed team in 0.4.7

The programme manager now tracks what can safely run, which handoffs remain usable and who must act next. One accepted design drives the staffing estimate, reporting relationships, profile selection and verification gates. The existing scheduler remains the only writer of task state.

```mermaid
flowchart TD
    P["Lead drafts contracts and skills"] --> S{"One approved profile covers each job?"}
    S -->|No| R["Present gaps and revise"]
    R --> P
    S -->|Yes| O{"Owner accepts current scope?"}
    O -->|Change| R
    O -->|Pause| W["Withdraw offer and wait"]
    W -->|Resume| R
    O -->|Yes| Q["Lock design and open SQLite queue"]
    Q --> D{"Independent input evidence intact?"}
    D -->|No| H["Hold consumer and reconcile evidence"]
    H -->|Restored| D
    D -->|Yes| M["Manager dispatches eligible work"]
    M --> A{"Assigned profile available?"}
    A -->|No| T["Report configuration hold"]
    T -->|Restored| A
    A -->|Yes| E["One pickup and provider request"]
    E --> I["Inspect proposal and receipt"]
    I --> V{"Independent checks pass?"}
    V -->|Failed or refused| F["Escalate and block descendants"]
    F -->|Independent work| D
    V -->|More eligible work| D
    V -->|All verified| J{"Integration passes?"}
    J -->|Yes| G["Export for owner review"]
    J -->|No| F
    G --> U["Replay trusted export for skill records"]
```

**Legend.** Rectangles denote actions or stopping points. Diamonds denote decisions. Arrows denote prerequisites and permitted next steps. A missing configuration can be restored only while its original ticket is unused and valid. A spent attempt has no retry path. A terminal failure requires a separate owner-approved plan for new work. The lead and programme manager are responsibilities operated on a trusted host.

### What failure isolation means

The existing six-module audio exercise assigns modules to three domain leads. The diagram shows one run where B fails validation. The controller allows both signal calculations to finish. It withholds the verdict and the report.

```mermaid
flowchart TD
    A["A. Decode frames"] --> C["C. Count clipping"]
    A --> D["D. Count gaps"]
    B["B. Validate limits"] -.-> E["E. Decide verdict"]
    C --> E
    D --> E
    C --> F["F. Produce report"]
    D --> F
    E -.-> F
    F -.-> J["Independent integration"]
    classDef done fill:#D9F4EA,stroke:#177760,color:#133E32
    classDef failed fill:#FDE8D9,stroke:#BA4727,color:#78270E
    classDef waiting fill:#E9EEF3,stroke:#607488,color:#233952
    class A,C,D done
    class B failed
    class E,F,J waiting
```

**Legend.** Green means independently verified. Orange indicates a failed component. Grey indicates work withheld. Solid arrows show available inputs. Dotted arrows show why later work cannot proceed. Only A to C and A to D were consumed in this run. All eight dependencies were consumed in a separate successful control.

### Implementation boundaries

| Layer | Reused component | Added behaviour |
| --- | --- | --- |
| Scoping | [Design](aura/design.py), estimates and owner dialogue | Bind module skills and selected profiles to the same presentation as staffing and budget. |
| Staffing | [Routing](aura/routing.py) | Match one profile per module. Prefer coverage from recorded work over unproven skills within a provider class. |
| Dispatch | [Manager](aura/manager.py), [worker pool](aura/pool.py) and [queue](aura/queue.py) | Restrict pickup to eligible work and selected profiles. A single-task request cannot lease its siblings. |
| Evidence | [Worker](aura/worker.py) and [audit](aura/audit.py) | Reconcile the public packet, receipt, source, input digests and recorded checks before consuming a handoff. |
| Supervision | [Programme](aura/programme.py) and [supervision](aura/supervision.py) | Identify failed prerequisites, separate verified work, report missing evidence and route follow-up. |

A handoff binds a verified source and check to an interface. Isolated component tests use the receiving module's own inputs. The integrated tests exercise the combined implementation. Neither the hidden test body nor an upstream private test record belongs in the engineer's prompt.

Future work includes authenticated, cross-host evidence and capacity accounting across multiple missions. A successful local replay alone cannot establish either property.

See the [operator guide](docs/supervision.md) and [evidence](docs/review-0.4.7.md).

## Targeted repair in 0.4.6

The lead restates the goal, assignments, time and resource limits. A change to the accepted plan requires a new preview and owner decision. In this pilot the lead is an operator using the controller. The verifier inspects the full candidate before any of its tests run. The engineer receives only public evidence.

```mermaid
flowchart TD
    L["Lead records owner approval"] --> D{"Carry a draft?"}
    D -->|Yes| B["Validate old receipt and charge"]
    D -->|No| N["Reserve and request draft"]
    B --> I["Verifier inspects exact source"]
    N -->|Valid| I
    I -->|Allowed| P{"Public checks"}
    P -->|First failure| R{"Reproduced and in budget?"}
    R -->|Yes| T["Select approved engineer and reserve once"]
    T --> E{"Usable edit batch?"}
    E -->|Yes| S["Rebuild and inspect full source"]
    S -->|Allowed| M["Measure final public checks"]
    M --> C["Close generation"]
    P -->|Pass| C
    R -->|Insufficient room| C
    E -->|No| C
    N -->|No candidate| C
    I -->|Refused| C
    S -->|Refused| C
    C --> V["Independent grader checks sealed candidates"]
    V --> G{"Complete final evidence?"}
    G -->|Yes| F["Pass or fail on all suites"]
    G -->|No| X["Inconclusive"]
```

**Legend.** Rectangles indicate actions or outcomes. Diamonds are decisions. Arrows indicate permitted transitions. The two paths into draft inspection are alternatives. A changed scope, receipt or observation stops processing. An orphaned reservation requires an explicit interruption record before closure. There is no path back from grading to generation.

| Responsibility | Implementation | Boundary |
| --- | --- | --- |
| Plan and dispatch | `tools/targeted46.py` reuses `tools/feedback45.py` | One locked plan per run directory. One reservation per allowed request. |
| Feedback | `aura/compact.py` | Preserve one symptom per failed public method, including ambiguous method names. Drop detail before losing coverage. |
| Assignment | `aura/targeted.py` | Match distinct failed methods to an approved local profile. The specialist can replace the repair engineer once. |
| Budget | `aura/paired_budget.py` and `aura/paired_model.py` | Charge measured draft usage. Reserve remaining whole seconds and a conservative input bound. Check the returned meter. |
| Candidate | `aura/edits.py` and the existing patch policy | Apply original line ranges together. Inspect the reconstructed module separately from the explanation. |
| Verification | Existing fixture, runner and grading code | Reproduce public evidence and check frozen hidden and integration inventories after closure. |

**What remains outside the pilot.** Operators supply distinct reviewers on a trusted host. Checksums detect accidental drift. They do not authenticate people or isolate submitted code. The candidate cannot call tools through this protocol. The host still executes allowed Python in a test process. Broader delegation across machines and arbitrary model families needs separate validation.

See the [operator guide](docs/targeted.md) and [trial record](docs/review-0.4.6.md).

## Engineering feedback in 0.4.5

A single engineer writes a draft. The tool runs the reviewed source on the public examples for that engineer. If a test fails, the tool can show the engineer its own draft alongside a measured failure and ask for one diagnosis and correction. The independent verifier receives the completed history. A public pass ends the engineering budget even if a hidden check later fails.

```mermaid
flowchart TD
    P{"Owner approves the plan?"} -->|Change| Q["Revise and restate"]
    Q --> P
    P -->|Yes| L["Freeze task, tests and budget"]
    L --> D["Reserve and write draft"]
    D --> R{"Verifier allows this source?"}
    R -->|No| I["Record incomplete run"]
    R -->|Yes| T["Run public examples"]
    T --> F{"Reproducible failure and repair left?"}
    F -->|Yes| B{"Fits remaining budget?"}
    B -->|Yes| A["Diagnose and repair once"]
    B -->|No| I
    A --> R
    F -->|No| S["Close generation"]
    I --> S
    S --> V["Recheck every measured public result"]
    V --> H["Grade frozen snapshots independently"]
    H --> O["Record changes and final verdict"]
```

**Legend** — Diamonds are decisions. Rectangles denote actions or recorded states. Arrows indicate prerequisites. The return from repair to inspection can occur once. Missing evidence stops the run. The negative branch from public evaluation can close on a pass or an exhausted repair. A failed public replay blocks hidden grading.

| Component | Reused responsibility | Change for this experiment |
|---|---|---|
| Engineering runner | Trusted temporary Python copies, deadlines and test inventories | Optionally record the first line of a public assertion or exception and its exact test ID. |
| Paired budget and model | Local identity, cold context, request fingerprint, conservative input bound and measured costs | Share one allocation across the draft and its conditional repair. |
| Feedback policy | Public assignment projection, proposal inspection and source change classification | Include only the full prior source and measured public examples in a repair request. |
| Local workflow | File lock, immutable writes, model transport and suite selection | Bind each step to its predecessor. A partial response or lost reservation never authorises another call. |
| Independent grading | Fresh suite execution against the frozen starter inventory | Repeat all public measurements before hidden checks. Report methods fixed and broken, retaining the suite name. |

The lead coordinates scope and evidence. The verifier signs off on a specific source digest before the host executes it. No manager offers engineering hints. This is a supervised local workflow. Local file digests detect drift when the other records are intact. They cannot establish who used the machine. The runner requires trusted, inspected code and provides no security sandbox.

See the [operator guide](docs/feedback.md) and [validation results](docs/review-0.4.5.md).

## Matched engineering comparison in 0.4.4

The comparison isolates one decision. Is a short management intervention worth spending some of a fixed engineering budget? One fresh contract drives two attempts on one local host. The lead acts only in the guided attempt. This is a controlled study using the existing adapters, advice validator and verification runner. It does not automatically enable coaching on normal assignments.

```mermaid
flowchart TD
    O{"Owner confirms scope?"} -->|Yes| P["Freeze inputs, checks and budget"]
    O -->|No or change| R["Revise proposal"]
    R --> O
    P --> A["Solo engineer"]
    P --> B["Manager"]
    B -->|Validated steps| C["Guided engineer"]
    B -->|Unusable reply| X["Record incomplete attempt"]
    A --> S["Seal both outcomes"]
    C --> S
    X --> S
    S --> H["Blind source inspection"]
    H -->|Approved source only| V["Same three test suites"]
    H -->|Rejected or missing| I["Inconclusive comparison"]
    V --> T{"Complete evidence for both?"}
    T -->|Yes| G["Report both results and costs"]
    T -->|No| I
```

**Legend** — Rectangles are recorded actions and diamonds are decisions. Branches show information flow. The model calls run sequentially, each in an empty context. The grader sees anonymised files before execution. Only the coordinator has the label mapping. This is procedural blinding on a trusted local machine.

| Boundary | Enforced behaviour |
|---|---|
| Planning | The owner confirms the contract, test inventory, single attempt and fixed allocations. Changing the public packet, grading inputs or request templates invalidates the approved scope. |
| Calls | `aura.paired_budget` checks the next maximum against actual prior usage. `aura.paired_model` uses the same model, seed, temperature and context. The manager sees the public task. Only unedited, structurally valid guidance is added to the second engineer’s public brief. |
| Cost | Both paths allow up to 3,072 combined tokens, including at most 768 output tokens, and 600 seconds of model requests. The manager consumes part of this allowance. Independent verification runs outside inference. |
| Failure | Reservations precede transport. A crash, timeout or unusable response never triggers a second attempt. Missing metering, rejected source or incomplete test evidence prevents declaring a winner. |
| Review | Both arms close before handoff. The independent verifier inspects exact source digests. The runner compares public, held-out and integration inventories and records each outcome separately. |

The experiment reuses the one-shot local transport, public packet projection, manager guidance, test runner and immutable evidence writer. It introduces no new job scheduler. The control and test arms are distinct budgets within one agreed study. See the [operator guide](docs/paired.md) and [review](docs/review-0.4.4.md).

## Manager advice in 0.4.3

The lead scopes jobs and assigns one owner to each module. An optional manager model can break a job into steps, ask for a clarification, assess recorded progress and propose a correction. It cannot create new jobs, extend deadlines or accept code. Each invocation requires an explicit profile. The scheduler and verifier keep their existing responsibilities.

### From a manager question to a checked result

```mermaid
flowchart TD
    A["Approved ticket"] --> P{"Manager requested?"}
    P -->|No| W["Engineer pickup"]
    P -->|Yes| M["Direct manager"]
    M -.->|One question| H["Hold this ticket"]
    H --> R["Named engineer replies"]
    R --> W
    R -.->|Optional follow-up| G["Steps tied to public checks"]
    M -.->|Guide| G
    G --> W
    W --> I["Inspect source and receipt"]
    I --> V{"Independent checks"}
    V -->|Pass| D["Release eligible dependants"]
    V -->|Fail| B["Block affected work"]
    W -.-> S["Manager assessment"]
    S -.-> T["Programme follow-up"]
```

**Legend** — Solid arrows show workflow transitions. Dotted arrows carry optional advice or observations. Diamonds mark decisions. A recorded question holds the one assigned ticket. A model request in progress leaves other work free to proceed. A competing pickup invalidates late planning advice.

### Recovery after a failed assignment

```mermaid
flowchart TD
    B["Closed blocked mission"] --> C{"Correction requested?"}
    C -->|Yes| M["Direct manager proposes steps"]
    M --> J{"Same design, owner and evidence?"}
    J -->|Yes| P["New proposal"]
    J -->|No| F["Rescope without old advice"]
    C -->|No| F
    F --> P
    P --> O{"Owner response"}
    O -->|Correction| P
    O -->|No| H["Pause"]
    O -->|Explicit yes| N["Fresh queue and tickets"]
    N --> V["Verify each component again"]
    V --> I{"Integrated checks pass?"}
    I -->|Yes| R["Ready for human review"]
    I -->|No| E["Escalate to quality"]
```

**Legend** — Rectangles represent recorded work or a handoff. Diamonds mark checks or decisions. The loop returns to the owner after each revision. A revised mission has a fresh budget. No previous acceptance or attempt transfers. An integration failure with no failed module goes to quality.

### State, evidence and reuse

| Component | Responsibility | Limit |
|---|---|---|
| `coaching_model` and `providers.lead` | Ask the selected adapter for a typed response using a public contract | The host checks structure and check numbers. Engineering quality needs independent evaluation. |
| `coaching` and `queue` | Reserve one call per phase in SQLite, release the write lock for inference and compare the ticket, stage and context on return | An abandoned reservation cannot be issued twice. An unanswered question retains the existing lease. |
| `worker`, `progress` and `audit` | Bind the original packet and actual guided request to their receipts and reconcile the history at audit | Local consistency checks assume a trusted host and storage. Role names do not authenticate a remote person. |
| `dialogue` and `engineering` | Carry a correction into one new assignment after explicit approval | Changed design, decisions, target, interfaces, checks or ownership invalidate the advice. |

This iteration reuses the existing queue, adapters, reporting hierarchy, role skills and independent verification. The model has no scheduler of its own. Noodle and Paperclip integrations remain proposed. See the [operator guide](docs/coaching.md) and [review](docs/review-0.4.3.md).

## Hierarchical delegation in 0.4.2

Each design starts with named outputs, inputs and observable checks. [Design](aura/design.py) combines contracts that write the same module, checks for cycles and compares staffing options. [Hierarchy](aura/hierarchy.py) maps that approved split into teams and lists each handoff that crosses a team boundary. Independent verification controls both the individual tasks and the integration result.

### Who can delegate

```mermaid
flowchart TD
    C["Chief"] --> P["Programme manager"]
    C --> L["Engineering lead"]
    C --> V["Independent quality lead"]
    L --> X["Team 1 · Input"]
    L --> Y["Team 2 · Measurement"]
    L --> Z["Team 3 · Decision"]
    X --> A["A · Frames and B · Limits"]
    Y --> B["C · Clipping and D · Gaps"]
    Z --> D["E · Grade and F · Report"]
    P -.-> T["Deadlines and escalations"]
    V -.-> Q["Six checks of ownership and source, then integration"]
```

**Legend.** A solid line shows a reporting relationship. A dotted line shows a responsibility outside engineering dispatch. The three domain leads shown here are specific to the six-module PCM example. Each pair represents two separate module owners. One operator can cover chief, programme and engineering leadership. Quality is separate.

### What can run

```mermaid
flowchart TD
    A["A · Parse frames"] --> C["C · Count clipped samples"]
    A --> D["D · Count missing packets"]
    B["B · Validate limits"] --> E["E · Grade capture"]
    C --> E
    D --> E
    C --> F["F · Format report"]
    D --> F
    E --> F
    F --> G{"Independent integration"}
    G -->|Pass| R["Ready for owner review"]
    G -->|Fail| H["Stop and escalate"]
    B -.->|Rejected| X["Block E and F"]
```

**Legend.** Solid arrows from modules require verified predecessors. Dashed arrows show failure propagation. Each module still needs source inspection and an independent component check. A and B have no predecessors. Failure of B leaves A, C and D eligible. The eight dependency edges include seven cross-team handoffs. E and F share the same manager.

### Runtime rules

- **Authority.** The existing SQLite queue remains the single scheduler. The manager filter intersects a subtree with the globally eligible window. A manager can release a descendant and cannot expand capacity, take a sibling assignment or perform its independent review. The first wave still dispatches automatically after confirmation. The unfiltered CLI coordinates all teams.
- **Ownership.** Each new claim records its requesting lead, direct manager and chain. Automatic claims attribute release to the responsible manager. The public worker brief includes the scoped checks, expected outputs and predecessor task IDs. Private grading files and past review comments stay outside new engineering packets. The audit checks the recorded route and capacity window for new designs. Earlier evidence retains its original protocol.
- **Timing.** The programme manager compares elapsed wall time since queue creation against the accepted budget and high-scenario milestones. Alerts never release work. The queue enforces individual leases and compute limits separately.
- **Recovery.** Failed prerequisites block their descendants. Preserve independent work until the mission closes. A blocked mission permits a new draft, with an original mission ID, plan and snapshot digests, attempts, prior verdicts and prior limits. Old tickets, answers and approvals carry no authority in the new run. Each design must receive a fresh explicit yes.
- **Scope.** Reconcile the current project and recorded consent before dispatch, pickup, submission, verification, integration and export. Each gate checks a point in time. The local files are cooperative inputs and are not locked for the entire execution. Preserve the exact project folder for later replay.

### Reuse and limits

The existing organisation builder caps direct engineering reports at three. It partitions tasks by plan order and adds deeper leads as required. The count is deterministic and may use more managers than a theoretical minimum. The existing duration estimator adjusts engineering seats to fit a deadline. Roles represent responsibilities on one trusted host. They do not authenticate people or launch independent manager models. No new orchestration service or external dependency was added. The [operator guide](docs/delegation.md) and [qualification record](docs/review-0.4.2.md) describe how to reproduce this version.

## Parallel proposals in 0.4.1

A confirmed design fixes the dependency graph, maximum occupied slots and one attempt per assignment. In the [build summary exercise](tests/fixtures/summary/design.json), two jobs can start together. Each needs its own inspection and independent verification. Both must pass before the report has a valid input set.

```mermaid
flowchart TD
    L["Lead presents scope and staffing"] --> Y{"Owner confirms?"}
    Y -->|Revise| L
    Y -->|No| H["Pause"]
    Y -->|Yes| Q["SQLite queue · two slots"]
    Q --> A["A · Count passing builds"]
    Q --> B["B · Validate target"]
    A --> IA["Inspect and submit A"]
    B --> IB["Inspect and submit B"]
    IA --> VA["Verify A"]
    IB --> VB["Verify B"]
    VA --> G{"Both verified?"}
    VB --> G
    G -->|Pending| W["Wait for remaining check"]
    G -->|Failed| X["Escalate and block report"]
    G -->|Yes| C["C · Compose report"]
    C --> I["Inspect, submit and verify C"]
    I -->|Pass| J{"Integration passes?"}
    I -->|Fail| X
    J -->|Yes| R["Owner review"]
    J -->|No| X
    Q -.-> M["Programme manager"]
    M -.-> S["Report owners and blockers"]
```

**Legend.** Rectangles show work or an observed state. Diamonds are decisions. Solid arrows indicate allowed transitions and dotted arrows indicate observation. A and B run in separate processes. The two verification boxes share one independent reviewer. Waiting consumes no additional attempt. Recheck the gate after the next verification.

| Responsibility | Implementation | Invariant |
|---|---|---|
| Lead and owner | [Agreement](aura/dialogue.py) and [design](aura/design.py) | The accepted scope, previous answers and current project must agree. A model cannot approve its own plan. |
| Programme manager | [Dispatch](aura/manager.py) and [status](aura/progress.py) | Fill only eligible slots. Show who acts next, even when a sibling fails. |
| Assignment owner | [Queue](aura/queue.py) | A transactional pickup precedes each provider call. A reservation stays occupied through review. |
| Engineers | [Parallel wave](aura/pool.py) and [proposal](aura/worker.py) | One child per eligible ticket. Enforce the tighter compute limits and keep proposal, receipt and original packet together. |
| Quality and owner | [Verification](aura/engineering.py) and [audit](aura/audit.py) | Review the submitted bytes, check the matching handle, verify every prerequisite and check integration before export. |

**Reuse.** The existing SQLite queue remains the sole scheduler. Python's spawn context gives each worker its own main thread for POSIX timing. Both CLI paths share the existing provider adapters, proposal validator and receipts. The pinned pstack engineering material remains in place. Noodle and Paperclip remain candidates for later comparison. This version adds no service, orchestrator dependency or second work queue.

**Recovery.** A programme manager can restart against the same intact run directory, discover surviving workers' results and resume manual review. If a worker disappears after pickup, the call may already have occurred. Its ticket stays reserved until expiry and the one-attempt limit then blocks it. The [operator guide](docs/parallel.md) covers intervention and the [offline proof](tools/check_parallel.py) exercises these controls.

## Delegation and recovery

The [recovery exercise](evidence/recovery-study/fixture.json) uses simulated approval and a prepared mission that allows rework. The queue records which process acknowledged each ticket. The trial uses real local processes and known, inspected outputs. The quality role has a separate review step for every task and a final integration step.

```mermaid
flowchart TD
    I["Lead presents scope and staffing"] --> Y{"Owner agrees?"}
    Y -->|Correction| I
    Y -->|Yes| L["Lock requirements and launch budget"]
    L --> Q["Programme manager assigns two slots"]
    Q --> A["A · Parse results"]
    Q --> C["C · Render summary"]
    A --> K["Worker stopped after pickup"]
    K --> R["Restart coordinator and wait for expiry"]
    C --> V["Quality verifies C once"]
    R --> T["Issue a new A ticket"]
    T --> S["Reject late result from A1"]
    T --> W["Quality verifies A2"]
    W --> B["B · Compute status"]
    B --> U["Quality verifies B"]
    U --> J{"Combined checks pass?"}
    V --> J
    J -->|Yes| O["Ready for owner review"]
    J -->|No| H["Blocked · Export refused"]
    classDef owner fill:#fff2cc,stroke:#936600,color:#352a00
    classDef work fill:#d9ebff,stroke:#335b9c,color:#123566
    classDef quality fill:#d9f1dc,stroke:#26743b,color:#153d24
    classDef stop fill:#ffe0d7,stroke:#b44021,color:#682011
    class I,Y,O owner
    class L,Q,A,C,R,T,B work
    class W,V,U,J quality
    class K,S,H stop
```

**Legend** — Gold indicates owner decisions, blue indicates coordination or worker activity, green indicates checks, and red indicates interruption, rejection or blocked output. Diamonds are decisions. Arrows show dependencies. C can finish independently while A waits for its lease to expire. In the diagram the quality checks on A, B and C succeed. Other failures remain subject to the queue's retry and escalation rules.

| Boundary | Rule | Implementation |
|---|---|---|
| Agreement | Recompute the current presentation before starting. An interrupted first launch preserves the chosen attempt limit. | [Dialogue](aura/dialogue.py) |
| Mission identity | Publish a complete database, then record its identity, plan, slot count, protocol and attempt limit separately. A missing identity may be recreated only for a pristine managed database before any assignment. | [Queue](aura/queue.py) |
| Delegation | Reserve work only after prerequisites verify and capacity opens. An opted-in consumer must win a transactional pickup for the current builder and ticket before work. One worker can hold one building task at a time. | [Queue](aura/queue.py) and [CLI](aura/__main__.py) |
| Follow-up | Distinguish dependency, capacity, dispatch, pickup, worker and review waits. Report occupied slots and verified tasks separately from integration. | [Programme manager](aura/manager.py) |
| Expiry | An expired builder loses its ticket. A new attempt receives a new ticket within the approved budget. Expired verification retains the proposal for a fresh check within its separate check bound. | [Recovery guide](skills/orchestration/recover.md) |
| Audit | Reconstruct the order across tasks, occupied slots, unique tickets, claims, worker identities, verifier reservations, deadlines and integration. Earlier archives retain the checks their records support. | [Evidence auditor](aura/audit.py) |
| Independent verification | Reconstruct both timelines, compare frozen bytes and exact cases, and rerun the inspected controls separately from AURA. | [Study verifier](evidence/recovery-study/qa/verify.py) |

### Limits of the guarantee

The pickup and ticket checks govern acceptance in the local queue. A worker might keep computing after its lease expires. A failed external operation cannot be assumed safe to repeat. A submitted result from an expired lease is rejected even if its source would otherwise be correct. The trial records one completed integration attempt in each scenario's event history, with a pass in one scenario and a test failure in the other. A later second request was refused in both. Other runs can retry an interrupted integration within their budget. There is no general guarantee of exactly-once external execution.

Legacy manual submissions remain available for assignments that no worker has picked up. Use pickup consistently for competing consumers. These process names and records provide local coordination on a trusted host. They cannot authenticate actors across machines. Keep the database, identity, turns and requirements together. If the durable records are lost together, the run requires investigation.

## Proposed extensions

These are evaluation plans. The current queue owns scheduling and the human owner retains release authority.

```mermaid
flowchart TD
    P["Approved project"] --> S{"Which scheduler is under test?"}
    S -->|Baseline| Q["Local SQLite queue"]
    S -.->|Proposed| N["Noodle adapter"]
    Q --> W["Worker contract"]
    N -.-> W
    W --> V{"Independent review"}
    V -->|Passed| R["Owner review"]
    V -->|Failed| E["Escalation"]
    Q -.-> M["Read-only Paperclip view"]
    N -.-> M
    E -.-> M
```

**Legend** — Solid arrows show the local control flow. Dotted arrows show proposed integration points. Diamonds mark decisions. The management view would observe status without issuing work.

1. **Engineering.** Retain the [pstack instructions and attribution](vendor/pstack/README.md). Measure first-pass implementation, diagnosis and repair separately on held-out work.
2. **Orchestration.** Compare a Noodle adapter against the existing scheduler with identical contracts, limits, restart cases, duplicate deliveries and cancellation rules. Allow only one scheduler to own each run.
3. **Organisation.** Evaluate read-only reporting in Paperclip. Test cross-host identity, permissions and recovery before allowing remote delegation.

## Review checklist

- [ ] Did the owner confirm the current goal, limits, resolved questions and team after the last revision?
- [ ] Does every file have one responsible engineer and every input have a producer or an external source?
- [ ] Do delayed results, interrupted work and exhausted attempts lead to the expected recovery or escalation?
- [ ] Can an independent verifier reproduce the checks on the exact submitted bytes?
- [ ] Does a failed prerequisite block dependent dispatch and final export?
- [ ] Are skipped checks, failed checks and untested integrations reported separately?

## Adaptive team formation and delivery review in 0.4.9

### Where an employee's experience lives

The roster records which named profiles can be proposed. A worker is a fresh process with a bounded assignment. Durable project knowledge lives in the agreed public brief, interface contracts, approved decisions and verified handoffs. The manager reads a separate register of timing reviews. Competence is recorded separately through the existing qualification mechanism. A lesson cannot award a skill. Neither a core member nor a new specialist sees the full register or the verifier's private cases.

```mermaid
flowchart TD
    A["Owner's goal and constraints"] --> B["Lead studies contracts and unknowns"]
    C["Roster and skill evidence"] --> D["Select named members"]
    B --> D
    E["Relevant lessons"] --> B
    D --> F{"Skill or onboarding gap?"}
    F -->|Yes| G["Propose specialist or clarify brief"]
    G --> B
    F -->|No| H["Compare slots and estimated ranges"]
    I["Observed provider speed"] -->|Warning only| H
    H --> J{"Explicit limits respected?"}
    J -->|No| B
    J -->|Yes| K{"Owner confirms latest offer?"}
    K -->|Correction| B
    K -->|No| L["Pause"]
    K -->|Yes| M["Lock roster and dispatch"]
```

**Legend.** Rectangles show records or actions. Diamonds show decisions. Arrows show the direction of data or control. A correction replaces an unapproved offer. An accepted mission is never edited to hire a replacement.

### What changes during execution

```mermaid
flowchart TD
    A["Approved queue"] --> B["Reserve a named member"]
    B --> C{"Device slot available?"}
    C -->|Busy| D["Report hold before pickup"]
    D -->|Still eligible| C
    C -->|Yes| E["Generate one proposal"]
    E --> F["Inspect and verify"]
    F -->|Reject| G["Isolate affected work and escalate"]
    F -->|Pass| H{"All components verified?"}
    H -->|No| B
    H -->|Yes| I["Independent integration"]
    I -->|Pass| J["Export and replay"]
    I -->|Fail| G
    A --> K["Programme observes event times"]
    K --> L{"Early, delayed or blocked?"}
    L -->|Yes| M["Review evidence and assumptions"]
    L -->|No| N["Continue monitoring"]
    M --> O["Project lessons for the next plan"]
```

**Legend.** The left branch executes assignments. The monitoring branch observes the same queue without consuming tickets. A busy device permits a later admission check on the same unused ticket. Explicit expiry still applies. Each return to a new assignment requires a valid dependency handoff and a free local slot.

### Reuse and ownership

| Decision | Reused mechanism | Change |
|---|---|---|
| Scope and staffing | Contract grouping, topological dependency order, reporting tree and two schedule simulations | Include input load, onboarding, novelty, uncertainty and profile availability. Keep count of actual selected profiles alongside task roles. |
| Member allocation | Routing records, trial permissions, profile fingerprints and aggregate output reservation | Consider the fewest eligible profiles first. Separate unavailable and temporary members. Avoid parallel assignment to the same member. |
| Follow-up | Existing durable claims, pickups, submissions, checks, integration and receipts | A read-only observer identifies early and late finishes, unresolved delay reviews and missing evidence. |
| Continuity | Explicit approval and public engineering packets | Bind the project brief and manager-only lesson excerpts to the offer. A new offer never inherits consent. |
| Resource sharing | Existing bounded worker process and reservation | Add local file locks across cooperating engineering processes before consuming a pickup. |
| Learning | Existing independent review and performance receipts | Store an operator's explanation alongside observed evidence. Keep request speed, skill qualification and delivery outcomes separate. |

Read [the team guide](docs/team.md), [the timing guide](docs/retrospective.md) and [the verification record](docs/review-0.4.9.md).

## Persistent workforce and model-independent memory in 0.5.0

```mermaid
flowchart TD
    A[Owner and lead] --> R[(Project roster)]
    K[Reviewed decisions and handoffs] --> J[(Knowledge journal)]
    R --> I{Current onboarding?}
    J --> I
    I -->|No| Q[Ask factual questions]
    Q -->|Verified| I
    Q -->|Missing or wrong| H[Hold employee]
    I -->|Yes| P[Match skills and estimate]
    P --> O{Owner confirms plan?}
    O -->|Revise| P
    O -->|Yes| D[Check binding at dispatch]
    D -->|Changed| H
    D -->|Current| W[Engineer works]
    W --> V{Independent review}
    V -->|Failed| F[Isolate and escalate]
    V -->|Passed| T[Integrate and replay]
    T -->|Qualified| R
    T --> C[(Delivery history)]
    F --> C
    C -.-> K
```

**Legend.** Rectangles represent actions. Diamonds represent decisions. Cylinders represent persistent records. Solid arrows show work or evidence flow. The dotted arrow indicates a proposed lesson requiring separate review. The lead and programme manager use deterministic rules for this workflow. A role need not consume a model call.

The local workforce database stores identities, knowledge events, exam records, qualifications and closed outcomes. The run directory stores the accepted plan and its immutable public snapshot. Approval checks the entire team. A claim or pickup checks the assigned employee, brief and required skill receipts. Replacing a model invalidates its current eligibility while preserving old outcomes. A prior integration stays auditable without the live database.

A separate benchmark uses the same roster, onboarding, resource admission and provider transport. It issues serial, fixed requests and records a receipt per run. The verifier sees the original answers and the pinned checks. Benchmark tasks bypass the general coding queue and never create skill receipts. They measure this worker inside the harness. They cannot establish benefits of a hierarchy or prove that a replacement learned a previous task.

[Workforce operation](docs/workforce.md) · [Benchmarks](docs/benchmark.md) · [Manager measures](docs/accountability.md)

## 0.5.1 · Which part is an LLM?

The model handles bounded requests. Python owns the durable workflow. The main software path verifies Python files, while other tasks require their own runner, evidence and acceptance criteria. A profile records the protocol and selected model. Several profiles can use the same provider. The local benchmark estimates the behaviour of a particular configuration on a specific host.

```mermaid
flowchart TD
    A["Owner approves scope"] --> B["Lead selects employee"]
    B --> C{"Provider changed?"}
    C -->|Yes| D["Bind reviewed handoff"]
    D --> F["Check new worker"]
    C -->|No| G{"Current induction?"}
    G -->|Expired| F
    G -->|Valid| H["Assemble public request"]
    F -->|Pass| H
    F -->|Fail| W["Hold assignment"]
    H --> I{"Named profile"}
    I -->|Local| J["Ollama"]
    I -->|Hosted| K["OpenAI or Claude"]
    I -->|Other| L["Compatible endpoint or adapter"]
    J --> M["Validate response"]
    K --> M
    L --> M
    M --> N{"Independent checks"}
    N -->|Failed| W
    N -->|Verified| O["Integrate and replay"]
    O --> P[("Evidence per binding")]
```

**Legend.** Rectangles are actions or inference destinations, diamonds are decision points and the cylinder is a durable record. The alternatives represent routing options. No automatic provider fallback occurs. The existing organisational tree still controls assignment and reviewer independence.

**Boundaries.** The explicit workforce switch binds an active employee to one independently reviewed handoff. History and active public decisions survive the transition. Credentials, private project records, hidden tests and the answer key stay outside prompts. The receiving model starts with a new binding and needs fresh induction. Context is supplied at request time. Model weights are unchanged.

**Review depth.** Verification decides whether an implementation meets its contract. Review examines the contract and the system enforcing it. Two independent perspectives were useful for changing the personnel and benchmark rules together. A routine bounded implementation can use a single reviewer. See [the operating checklist](skills/organisation/model-handoff.md).

**Evidence.** The model switch was live between two sizes of the same Ollama family. Cross-provider messages for OpenAI and Anthropic were simulated. Gemini remains a proposed, separately approved hosted test. A control that fails to recognise a missing rule makes the comparison inconclusive. A bad application remains a failure regardless of recall.

## 0.5.2 · From a change of model to an assignment

The active staffing decision is derived on demand. A project exam can invalidate earlier proofs across that project. A later binding requires a worked example and a factual question in one reviewed exam. Old results remain in the journal. A successful induction permits consideration for staffing. Normal skill, trial and owner checks still apply.

```mermaid
flowchart TD
    A[Active employee] --> B{Replacement?}
    B -->|First binding| C[Current factual exam]
    B -->|Later binding| D[Recall and application]
    C --> E{Current proof?}
    D --> E
    E -->|No| F[Hold employee]
    E -->|Yes| G[Check skill and trial evidence]
    H[(Capability registry)] -.-> I[Scope and review plan]
    G --> I
    I --> J{Elevated risk?}
    J -->|No| K[One reviewer]
    J -->|Yes| L[Two reviewers]
    K --> M[Confirm scope and roles]
    L --> M
    M --> N[Dispatch eligible work]
    N --> O[Independent verification]
```

**Legend.** Rectangles are steps or proposed assignments. Diamonds are decisions. The cylinder stores replayed historical results. Solid arrows show the decision flow. The dotted arrow is advice for the lead. The diagram assumes approved scope and required evidence before dispatch. Every plan has a separate verifier. A review assignment does not prove that a review occurred.

**Reuse.** The existing onboarding journal and workforce checks enforce practical eligibility. The original planning and hierarchy code validates a panel without adding new participants to the execution queue. The registry reuses the pinned coding grader and transfer verifier. No benchmark record produces a skill certificate.

**Pilot boundary.** Two separate SQLite ledgers support a local echo, duplicate receipt, acknowledgement and confirmation. The [operator guide](docs/handshake.md) distinguishes local verification, private delivery and unattended triggers. No provider, mailbox, webhook or repository is connected by the command. See [qualification procedure](skills/organisation/qualification.md).

## 0.5.3 · Provider readiness and independent review

The lead can prepare a case for changing a model without giving the proposed model any work. The coordinator checks delivery, the reviewer checks the contents, and the owner decides whether to authorise a future pilot. Three independent records support that decision.

```mermaid
flowchart TD
    M["Manually matched reply"] --> Q[("Readiness queue")]
    Q --> C{"First delivery?"}
    C -->|Identical| D["Keep existing review"]
    C -->|Conflict| H["Hold and investigate"]
    C -->|Yes| R["Review evidence"]
    R --> E{"Identity, quota and cost current?"}
    E -->|No| H
    E -->|Yes| P["Prepare owner brief"]
    A[("Archived transfer")] --> V["Recheck the handoff"]
    V -->|Valid| T["Preview three phases"]
    V -->|Invalid| H
    T --> P
    G[("Capability registry")] -.-> S["Advise on task scope"]
    S -.-> P
    P --> O{"Owner decision"}
    O -->|Pending or declined| W["Keep work paused"]
    O -.->|Separate future scope| F["Reviewed hosted driver"]
```

**Legend** — Cylinders hold local evidence. Rectangles show actions or outcomes. Diamonds show decisions. Solid arrows describe the operator workflow. Dotted arrows show advisory information or a future interface. The hosted driver and unattended delivery are outside this release.

| Component | Reused capability | Decision boundary |
|---|---|---|
| [Model advice](docs/model-advice.md) | Existing replay registry and configuration identifiers | Suggest a supervised trial, hold the configuration or request task-specific evidence |
| [Review queue](docs/coordination.md) | Local SQLite transaction and existing identity checks | Record one reply, absorb a duplicate and escalate a conflict even after review |
| [Readiness](docs/readiness.md) | Existing strict JSON decoder and standard decimal arithmetic | Show measured capacity separately from required capacity and cost separately from authority |
| [Rehearsal](docs/gemini-pilot.md) | Original transfer verifier, onboarding prompts, provider encoder and independent calibration checks | Preserve the blinded control and the prerequisite. Fixture results cannot enter the live skills registry |

Automatic routing stays outside these commands. A name match or a successful handoff under another configuration is insufficient. The operator verifies account evidence privately and combines the reports for review. There is no automatic transition from an acknowledged reply or an eligible dossier to dispatch. See the [operator checklist](skills/organisation/provider-readiness.md).

## 0.5.4 · Routing and autonomous delegation

A lead can opt into a new allocation when preparing a workforce design. The authority to plan, assign, generate, inspect and verify remains divided. The queue may issue already approved work. A different employee requires a fresh agreement.

```mermaid
flowchart TD
    C["Study contracts and risks"] --> A["Match skills and availability"]
    W[("Workforce and induction")] --> A
    A --> R["Rank eligible engineers"]
    E[("Reviews and benchmarks")] -.-> R
    R --> B{"Complete and within limits?"}
    B -->|No| S["Report shortage and revise"]
    S --> C
    B -->|Yes| O{"Owner confirms?"}
    O -->|No| P["Pause or clarify"]
    O -->|Yes| L["Lock assignments"]
    L --> D{"Manager finds ready work?"}
    D -->|Held| H["Preserve affected ticket"]
    D -->|Ready| Q["Reserve one attempt"]
    Q --> F["Worker and inspection"]
    F --> V{"Independent checks"}
    V -->|Pass| J{"All modules verified?"}
    J -->|No| D
    J -->|Yes| I["Independent integration"]
    V -->|Fail| X["Isolate failed branch"]
    X -->|Independent work| D
    X -->|On closure| T["Record reviewed outcomes"]
    I --> T
    T -.-> E
```

**Legend** — Cylinders hold durable records. Rectangles show actions. Diamonds show decision points. Solid arrows indicate the operational path. Dotted arrows indicate information used in a later decision. The owner and verifier make independent decisions. A held ticket can be reconsidered only when its original conditions are satisfied.

| Layer | Responsibility | Boundary |
|---|---|---|
| Engineering | Current skill credits, authorised trials and independent review | The exact employee, binding, configuration and prerequisites are rechecked before use |
| Planning | Contract complexity, scarce skills, task-specific history, optional cost and token ceilings | An advisory forecast cannot extend a request limit or authorise a worker |
| Delegation | The existing queue, reporting tree and direct manager reserve eligible assignments | One active job per member per mission through review. Durability comes from the existing queue |
| Recovery | Separate skill, evidence, capacity and implementation failures | No hidden retries. Any replacement is a proposal under a fresh scope |
| Learning | Capture the original closed result, keep employee generations separate and prepare a fresh snapshot | Historical observations never grant new qualifications |

**Reuse** — The opt-in path extends the current design planner and skill matcher. It uses the capacity allocator, programme manager, workforce gate, queue transactions, recovery cases and independent audit. It introduces no second scheduler or external dependency. Existing contracts without a delegation snapshot retain the original ranking. The pre-claim holds apply to confirmed workforce missions regardless of ranking mode.

**Limits** — A coordinator cycle runs when invoked. It does not install a listener, fetch a credential or execute code generation. A different live model or paid run needs separate qualification and approval. See [allocation decisions](docs/allocation.md), [the coordinator cycle](docs/delegate.md) and [adversarial review](docs/review-0.5.4.md).

## 0.5.5 · Three-way engineering comparison

The comparison measures two choices. The first is how an engineer receives the work. A solo engineer writes three functions in one request. A team receives three separately metered requests. The second is how the coordinator assigns the same three specialist roles. Fixed assignment uses position. Dynamic assignment calls the existing routing planner with declared skills. Every request contains the complete public contracts for its assignment. No response or result enters another prompt.

```mermaid
flowchart TD
    A[Public contracts] --> B[Freeze three approaches]
    B --> C[One generalist]
    B --> D[Fixed roles]
    B --> E[Skill planner]
    C --> F[Review scope and limits]
    D --> F
    E --> F
    F -->|Revision| A
    F -->|Owner agrees| G[Reserve one local request]
    G --> H[Record reply or failure]
    H -->|Next planned request| G
    H -->|All attempts recorded| I[Check receipts]
    I -->|Incomplete| J[Inconclusive]
    I -->|Consistent| K[Grade independent helpers]
    L[Private checks] --> K
    K -->|Both pass| M[Grade combined function]
    K -->|Any failure| N[Block combined function]
    M --> O[Compare results]
    N --> O
```

**Legend** — Solid arrows show data or control flow. Branch labels specify decisions. The loop advances to a different scheduled request. It never retries a previous request. The private checks enter the verifier after collection. The coordinator neither generates code nor changes a contract during the run.

| Module | Reuse and boundary |
|---|---|
| `comparison_cases` | Three public specifications per assignment. Separate private examples and independent reference implementations remain on the verifier host. |
| `comparison_route` | Existing contract checks, routing plan and ranking rule. One model with prompt roles, no real employee records, previous performance or skills awarded. |
| `comparison` | Benchmark lock, local model discovery, provider client, conservative prompt bound and one-use receipts. The full schedule and code fingerprints freeze before inference. |
| `comparison_grade` | The existing HumanEval isolation helper with an explicit Python subset, strict nested result types, two prerequisite decisions and a separate integration child. |
| `delegate` | A competing coordinator can restore the winning ticket during the gap between a committed claim and its packet. Refresh state and recheck the workforce and handoffs first. |

See the [study design](docs/comparison-0.5.5.md) and [independent review](docs/review-0.5.5.md). An offline control proves the implementation can grade known answers. A live comparison needs a distinct approved run and its raw evidence.

## 0.5.6 · Verified work between roles

The four-way study reuses the public contract planner, role definitions, Ollama adapter, budget, ledger primitives and restricted Python evaluator. The new coordinator reserves one slot for each helper and one for the final worker. The diagram follows the fourth approach. The other two teams give the final worker only the shared public contract and role instructions. The solo worker produces all functions in one response.

```mermaid
flowchart TD
    P["Lock public contracts and budgets"] --> A["Generate helper A"]
    P --> B["Generate helper B"]
    A --> H["Recheck producer receipts and public examples"]
    B --> H
    H --> G{"Both verified for delivery?"}
    G -->|Yes| I["Send exact sources to final worker"]
    G -->|No| W["Record withheld slot"]
    I --> R["Close the complete ledger"]
    W --> R
    R --> T["Run hidden checks and test helper use"]
    R --> V["Independently reconstruct requests and usage"]
```

Arrows show dependencies. The study issues serial requests with fresh context. A missing or altered receipt stops replay. An ordinary failed public example withholds only its dependent call. A broken verifier leaves the result inconclusive. A valid handoff means the final request contained the recorded source. Separate functional checks establish whether both helper results affect a correct result on a tested input.

| Component | Responsibility |
|---|---|
| cases56 | Six public interfaces and a separate set of literal expected outcomes |
| collaboration56 | Four policies, balanced pair order, metering, terminal receipt and offline replay |
| handoff56 | Public checks, exact delivery, isolated downstream dependency tests |
| queue_handoff | Optional local view of direct dependency source using existing workforce admission, claims, worker lineage and receipt checks |

The general work queue has a different trust boundary. It requires existing VERIFIED jobs from a confirmed workforce mission. It keeps only references and digests in the handoff file and retrieves the checked source on demand. It leaves the original outbox, allowed files and model dispatch path intact. See the [operator guide](docs/collaboration-0.5.6.md) for the distinction between observed live use and offline queue coverage.

## 0.5.7 · Worker delivery and independent scoring

An approved workforce plan can opt into source delivery. At pickup the queue binds the active ticket, assignment, worker and verified predecessors to a receipt. Before generation the worker rechecks that evidence. The worker sees only its original write targets and read-only copies of the permitted helper implementations. Missing evidence blocks acceptance while preserving the ability to cancel.

For marked integration projects the private test carries a frozen component contract. The normal test suites and the dependency evaluator must both pass before review. Audit independently recomputes the grade.

The [matched experiment](docs/live-0.5.7.md) has separate permissions. Each serial trial can issue one public correction under fixed allowances. Only the verifier sees the hidden pack, after both collectors close and provide their receipts.

## 0.5.8 · Recovery after a rejected handoff

A blocked marked mission can supply a separate repair job. The original consumer evidence and both approved helpers must reconcile. The verifier exports a public contract, the three drafts and a commitment to the private cases. No authority to retry the original ticket crosses this boundary.

A restricted child reports the observed public error. The local collector assigns one component to its declared role and records the unedited answer. Only a changed proposal with every public example passing enters independent review. After collection closes, the verifier reproduces the record and checks the committed rows. Any lost check remains visible even if the total score rises.

The [repair guide](docs/repair-0.5.8.md) describes the evidence, limits and operator decisions. A verified exercise still requires the usual project review before adoption.

## 0.5.9 · Recovery of a closed sensor mission

The [recovery workflow](docs/recovery-0.5.9.md) binds the failed two-module submission and its original tests to a new job. The verifier checks that the original failure reproduces exactly and separates public requirements from the private acceptance record. Only an explicitly approved new directory can dispatch.

The coordinator uses the existing local model identity check, transport, reservations, receipt writer and deadline. A failed public check can trigger one correction for its owner. Neither a public success nor a partial project improvement promotes source. After the coordinator closes the collection, an offline verifier replays decisions and runs the two public suites, two private suites and the original integration suite. It compares method identities and reports every gain and regression.

The earlier queue, its attempts and its authorizations are unchanged. This importer currently supports one archived incident. Generic automatic pickup of arbitrary blocked projects and automatic deployment are outside its scope.

## 0.6.0 · Paired repair of a new failure

The [paired repair path](docs/quietcut-0.6.0.md) keeps the existing workforce queue unchanged. It is a standalone experiment on two functions in one project. One coordinator checks the original requests, original outputs and published expectations. Only a module with a measured public failure receives a pair of new requests. Every request sees the same starting version of its assigned module. The two policies never see one another’s replies.

The local transport, token accounting, deadlines, durable reservations, isolated function loader and static source comparison are reused. The new batch runner binds both the generated draft and the technique-specific instructions to the original inputs. The public evaluator supplies actual values or bounded error categories. Its comparison treats repeated source lines as distinct occurrences. The targeted policy uses an ordered line budget. Rewrites can change the entire body.

After both policies finish, a separate verifier replays the two collections before looking at the private cases. It grades each complete proposed pair and the pair the public policy retained. A successful project requires all checks and no regression. Failure routes to owner review for escalation. Neither route initiates paid inference, integration into another repository or deployment.

## Controlled repair study in 0.6.1

The experiment has three separate roles. The draft collector creates one common input per task. The comparison collector sees only the frozen public packet and persists a decision before it can reserve a repair. The private judge reconstructs that packet from the original receipts, checks the complete run against a separately recorded digest and replays all examples and withheld cases. A human or independent reviewer checks the accepted fault lines against the source. A measured mismatch by itself does not establish its cause.

These tools run from a source checkout on trusted hosts. A study can recommend a replacement within its own evidence folder. It never promotes that source to a live project, changes historical jobs or enables a paid route in the scheduler. See the [study protocol](docs/diagnosis-0.6.1.md).

### Limit handling after the frozen 0.6.1 study

For new diagnosis jobs the existing collector records a limit event before considering the next stage. An estimate miss is advisory within a hard allowance. An exhausted or over-limit stage cannot release unverified work. A refused reservation consumes no call. A timed-out request consumes an attempt. The private judge retains every project in the denominator, including the original failed program when a stage is unavailable.

Only the affected stage is isolated when safe. A provider rate limit holds that provider. A paid request with unknown usage blocks further spending on the run. Other jobs have separate approval and capacity. The pre-existing queue still owns task dependencies. See [limit handling](docs/limit-handling.md) for decision rules and evidence.

## Measured traces in 0.6.2

The [paired experiment](docs/trace62.md) isolates the value of showing output evidence during diagnosis. The trusted judge executes the original programs and a reviewed one-statement intervention per fixture. It locates the first deviation and checks which additional probe independently reproduces the failure. Only after this check does it encode a commitment to the line, cause and reproducing input.

The existing collector alternates conditions across projects and records a diagnosis gate before each repair. A repair receives only the common specification, code, probe and verified diagnosis. The private judge reconstructs the packet, verifies the externally pinned closure and evaluates regressions. It counts requests using the replayed meters, so a stage skipped before dispatch costs no attempt. The experiment does not alter the workforce scheduler or promote a repair.

## Internal state and delayed output in 0.6.3

The [state diagnosis protocol](docs/state63.md) separates the moment a variable first becomes incorrect from the later tick where the error is visible in an output. A trusted evaluator measures each frozen program unmodified, then repeats it with a post-tick observation. Output agreement is mandatory. A reviewed single-statement intervention must restore the reference outputs and states.

The collector sends the same main failure to each paired worker. The tool condition includes the measured outputs from additional probes. No internal state trace or private case is sent to the worker. Each diagnosis gate commits to one exact structured answer. Repairs receive only a verified diagnosis and the common problem statement. Grading checks replacement behavior without imposing a particular internal representation.

The experiment uses the existing reservation, limit and replay machinery. The packet pins both the collector and the state prompt module. The new job accepts only two local profiles. Published 0.6.1 and 0.6.2 records can be replayed without running a provider. No worker receives approval or deployment authority.

## Audio recovery and helper verification in 0.6.4

The [archived project study](docs/blocks64.md) ties the original input and both diagnosis arms to three distinct consumer tickets. Each producer passes ordinary review before its source becomes visible to the consumer. The model sees only the public contract, archived functions, example and public probe. A separate observer records the real helper returns on a fixed public input.

The collector enforces a typed diagnosis before each conditional repair. The verifier reconstructs the inputs from the original response and ticket receipts. A failed diagnosis cancels the dependent ticket, preserves both reviews and cannot produce an integration receipt. The reviewed offline import adapter is identified as a fixture, including when the original source was generated by a live model.

The historical evaluator and the supplementary block-level dependency tests are both required for a replacement. A separately identified reference run exercises the normal join and audit without contributing to the live count. The study ends at owner review.

## 0.6.5 development · Local diagnosis before repair

For a marked recovery mission the existing scheduler assigns two independent producers, then a diagnosis task and finally a repair. The diagnosis needs both producer receipts. The repair needs all three predecessors. The builder owns a single file in each task. Quality checks the structured diagnosis against a private commitment before it releases the successor. The same check applies at manual handoff, worker pickup, integration and replay. Changes to scope or team continue to require a new approval.

The local pilot reuses the workforce, approval, routing, queue, lease, handoff, verification, join and audit paths. Its demonstration uses a disclosed offline adapter. It does not start a service or paid fallback. A successful rehearsal qualifies the mechanism only. The [local development plan](docs/local-recovery65.md) records the missing live evidence.

## 0.7.4 · Investigation before repair and architecture review

A local experiment collects a provisional diagnosis, then adds two measurements using either a fixed input order or disagreement between candidate repairs. The revised diagnosis requires both a correct cause and a prediction. The writer receives measured evidence. The deterministic ranker receives public scores. A hybrid selector receives the same measurements and a menu. The experiment reveals no private grading results until all six proposals for a task have closed. Each proposal has its own single-attempt queue with a distinct reviewer and integration check.

The investigation driver is a separate experiment. It orchestrates observation and diagnosis outside the ordinary project scheduler. A passing lane verifies a small function in isolation. It cannot qualify general task splitting, cross-project staffing, distributed execution or collaboration between independent model workers. The next integration step is to deliver observations as checked predecessor artifacts within a normal mission.

Every release must compare the result with the original eight-page design and the current engineering record. The [release review](docs/architecture-review.md) covers all thirty checkpoints, supporting evidence, unresolved differences and score changes. Approval for engineering work leaves control of external actions with the owner.

## 0.7.5 · Verified investigation in the mission queue

Each bounded comparison mission creates investigation and repair jobs in the existing SQLite queue. Model-assisted work also requires a diagnosis job. An independent reviewer checks each data module before the successor can claim its ticket. The recipient retrieves the exact verified predecessor record. Joint tests exercise the repaired function against the recorded observations. The model cannot grant itself a repair attempt or a pass.

A proposed change must cite a new observation that contradicts the earlier interpretation and supports the replacement. All requested observations must agree with the replacement. A separate check permits a consistent, unchanged interpretation to cite a confirming observation. The locked comparison keeps its original stricter citation rule for reproducibility. A separate follow-up records first repair attempts released by the correction. The changed protocol earns no points in the original comparison.

The trial coordinator still creates missions and shares the bounded initial and revised responses. This integration proves queue handoffs in the local comparison. It leaves general-purpose investigation for arbitrary repositories, autonomous staffing and distributed scheduling open.

## 0.7.6 · Reasoning when every offered patch can be wrong

The [bounded repair study](docs/independent76.md) separates behavior selection from code selection. Initial choices are provisional under ambiguous observations. A subsequent change must identify a new contradiction. An unchanged decision may cite a genuine supporting observation. Every diagnosis is bound to the verified observation record and checked against a private specification before a model repair can be claimed.

The queue retains one reviewed predecessor per job. A model worker can now abstain or submit its own expression even with a menu present. Diagnostic letters and opaque patch identifiers have disjoint namespaces and different ordering. Two task menus omit every correct program. Count an original repair only after exhaustive verification, independent review and a successful join.

Evidence selection, code creation and integration are separate measurements. The model receives predictions and a verified description. The trial coordinator still owns task setup and provider dispatch. General project scoping, distributed execution and autonomous staffing require separate qualification.

## 0.7.7 · Public self-testing and bounded correction

The [self-testing study](docs/selftest77.md) retains the initial proposal and checks eight public examples. Each comparison branch receives the same draft and one public self-test job in the SQLite scheduler. The repair worker reopens the exact reviewed predecessor. A public failure may release one additional call. A clean draft moves directly to verification. Private failures never release another call. Unrelated work continues when one attempt reaches a limit.

The independent grader compares a proposed correction with the original program and the first executable draft over every legal input. A single new regression blocks admission. Accepted sources pass the public, private and joined checks before reuse. Each interface contributes at most one catalog entry. Archived failures remain a separate calibration set.

The local driver still prepares the exercises and supplies behavior specifications. The control, exact feedback and hybrid methods share the model, public examples and limits. Initial passes and historical recoveries cannot qualify as fresh evidence of effective coaching. General task discovery, staffing, distributed recovery and production delivery remain open.

## 0.7.8 · Recheck prior work and isolate the failed implementation

The [reconstruction comparison](docs/reconstruction78.md) checks a pinned tool catalog by interface and remeasures candidate implementations under the current specification before requesting any model work. A verified tool has a separate queue path and cannot count toward either model worker’s repair rate. An unsupported historical draft is held outside the comparison.

A reviewer checks the exact observation packet for each worker. Both workers see the measured failure and required outcome. Only the visible worker receives the failed source. An independent grader evaluates the submitted program against the original and the failed draft. The outcome distinguishes a verbatim repeat from a rewrite with unchanged behavior. Either outcome blocks admission. Only verified, integrated programs enter the local catalog.

The experiment driver still prepares inputs and dispatches requests. This tests one bounded handoff strategy on a single host. Automated discovery, cross-host isolation and general team staffing remain open. Human release authority stays with the owner.

## 0.7.9 · Investigate boundary cases before repair

The [measurement comparison](docs/evidence79.md) separates a fixed observation panel from an investigator that generates one-step experiments near earlier failures and selects contrasting pairs. Each method receives eight rows from the same measured pool, the same task contract and the same single-turn allowance. Both repair workers use a type-checked integer expression builder. A reviewed handoff ties each request to the exact observations.

A separate evaluator checks the original project and the failed draft across all legal inputs. It excludes the entire shared investigation pool and an additional reserved test from the withheld subset. The grader rejects partial results, unchanged behavior and regressions. Verified integrations remain subject to owner review. Historical recoveries are reported separately from fresh work.

The driver still relies on a trusted behavioral specification, a prepared initial panel and one local model. This experiment does not qualify autonomous task discovery, general staffing or distributed execution.
## 0.8.0 · PCM16 full-scale frame reporting

The local [WAV project](docs/wav80.md) supplies a human-designed contract graph to the existing allocator and queue. Two producers fix channel extraction and endpoint detection. Both verified implementations reach the diagnosis task. The approved diagnosis and both sources then travel with the repair ticket. An independent suite checks all three components and varies both dependencies before owner export.

The trusted host supplies parsing and CLI assembly. Workers supply the four module texts. Keep every model response and preserve a distinct offline rehearsal. One successful project can demonstrate integration and useful handoffs. Repeatability requires fresh projects, and a team advantage requires a matched solo comparison.
## 0.8.2 · Measured event traces and checked rules

The [measured WAV path](docs/measured82.md) uses the same queue and owner authority. Both approved helpers run with the frozen consumer in a separate measurement process. An independent check binds the trace to those sources before the diagnostic request. The worker predicts the withheld positions and states an integer rule. A correction must preserve prior correct observations. Neither the measurement nor its public grade releases the scanner.

A second verifier must accept the complete explanation and the original five-field diagnosis before the repair claim. A failure holds dependent work. This is a single-host experiment with reviewed inputs and a prepared task graph. It leaves general diagnosis, autonomous investigation planning and repeatable team advantage open.
## 0.8.3 · Verified hybrid investigation

The [hybrid PCM mission](docs/hybrid83.md) assigns diagnosis to a local deterministic tool within the existing approved worker queue. It tests seven named hypotheses, chooses one informative change of channel count and requires independent confirmation on a separate input. Unknown or ambiguous observations and stale evidence withhold repair. The tool has a distinct zero-call receipt and no provider credit.

The model supplies both helpers and the proposed scanner. The repair receives the verified public explanation and approved dependencies. The host retains the WAV reader and owner release boundary. A verified result on this known task would demonstrate hybrid integration, leaving transfer and matched team comparisons open.
## 0.8.4 · Fresh printer comparison

The [label encoder trial](docs/label84.md) uses one standalone SQLite mission per approach on the same three frozen modules. The solo role diagnoses and owns the entire repair. The hybrid workflow assigns diagnosis to a measured local tool and sends independently verified changes to the worker responsible for row alignment. Both use the same file command, inputs, independent verifier, release criteria and resource ceilings. All attempts are charged, including rejected responses. Keep last-turn and full usage separate.

The comparison uses the core queue with a prepared experiment graph, outside automatic staffing and the managed service. It tests a complete workflow and cannot isolate the effect of the model, coaching or the task split. Only inspected code runs on the trusted host. Export and deployment remain separate decisions.
## 0.8.5 · Measured feedback for a failed integration

The [feedback comparison](docs/feedback85.md) reopens one inspected draft from the printer study in two separate local queues. The diagnostic finding, accepted helper bytes, printer wrapper and public failure are fixed. Each worker receives one correction opportunity. The treatment adds only observations of the same public rows run together and individually. Neither worker receives verifier examples.

A candidate must pass public, independent and integrated checks. The verifier compares every case with the starter and the rejected draft, perturbs helper results and checks the binary file command. Failed or late attempts retain evidence without an accepted export. This tests recovery on a known draft, leaving fresh transfer and automatic task selection open.
## 0.8.6 · Reopen an integration from the contract

The [fresh implementation trial](docs/feedback86.md) reuses the label queue, time limits, inspected helper files and independent verifier. Only the outbound request changes. The prior failed implementations stay available for audit and regression checks. The worker sees the contract, verified helpers and measured public trace.

The earlier comparison supplies the baseline. A single metered attempt ends in a verified join or a recorded failure. Further model requests require a new decision. A successful repair would establish recovery on this project alone.
## 0.8.7 · Single-row worker with a fixed adapter

The [row assignment](docs/row87.md) separates prediction and implementation within one approved queue attempt. A correct public prediction unlocks the row implementation. The coordinator inspects its exact source. A fixed adapter owns row traversal and concatenation, preserving the worker function's syntax tree.

Verification compares predicted and observed helper calls, then checks the complete converter with the unchanged independent tests and queue join. The scope of any successful delivery includes the supplied adapter. The design leaves autonomous task splitting and transfer to an unfamiliar project open.
## 0.8.8 · One implementation request using measured helper calls

The [measured row assignment](docs/row88.md) passes the output of verified helpers to the worker. The manager allows one local coding request and compares the stored measurement to a fresh execution before accepting any result.

The adapter, public call recorder, independent checks and normal queue join remain in use. This trial measures assisted implementation on a known case. The earlier prediction result remains separate.
## 0.8.9 · Correction from public verification evidence

The [correction experiment](docs/row89.md) binds a single local request to the exact prior draft and its public rejection. The manager excludes reviewer diagnoses, edits and private tests. The coordinator inspects the new answer before it can run.

The original adapter and independent checks remain fixed. Corrected behavior must preserve the known image results and meet every helper and integration requirement. Only a fully verified repair can earn a new correction milestone.
## 0.8.10 · Diagnosis before a single developer correction

The [reviewed correction](docs/row810.md) uses two local model contexts. A coordinator checks the review and passes only verbatim observations to a separate developer. The workflow records each request, its usage and the exact handoff.

The developer gets one reply. Repeated source stops before execution. Changed code follows the existing inspection, independent acceptance and join path. The diagnostic reviewer has no approval role.
## Qualification, verification and recovery

The qualification runner keeps diagnosis and repair attempts separate. Only a confirmed budget and an unspent slot can release a new request. A transport failure is recorded as an uncertain outcome. Local workers write the intent before dispatch and keep the receipt apart from the submitted code. Automatic replay must never turn an interrupted paid request into a fresh call.

The independent verifier compares accepted source, behaviour and previous passes. The [record of earlier findings](docs/knowledge.md) and the [repair workflow](docs/stream-repair.md) retain failed proposals and prior working files. Evidence from controlled repairs cannot establish new model capability by itself.
## Customer approval and local proposals

The [discussion](docs/discussion.md) asks for unresolved information and a separate confirmation of the latest recap. A local model can suggest facts. Recognising every conflict in natural language remains an open problem. A reviewer must withhold approval if the recap is wrong.

In the [local engineering pilot](docs/local-delivery.md), a confirmed discussion and a technical contract become two separate chats for planning and implementation. A proposal is checked in a disposable environment. This path uses supplied technical interfaces and has not established repeatable delivery through the normal mission queue.
## One correction and an independent test writer

The [correction](docs/local-correction.md) keeps the earlier proposal intact. A separate tester can receive the confirmed public goal, contract, callable interface and observed failure in a new context. The tester receives no implementation, developer tests, private checks or reference answer. Review the exact outgoing request before using a single local turn. The test writer cannot modify a submission or grant approval.

Run the unchanged test on the old and corrected programs in separate disposable directories. An assertion must expose the reported defect. Errors that stop the test before the assertion give no credit. A test that passes both versions supplies no proof of repair. Report failures from the original author separately. A later assisted result never replaces a first-attempt result.

The [local tester](tools/local_tester.py) reuses the engineering journal and the runner availability check. The caller retains the recorded proposal and the existing approval state. The caller must independently verify the test and the application. Claims of team advantage need matched unseen projects with identical total budgets, including management work.
## Deliverable coverage and worker handoffs

A project author can name [required outputs](docs/deliverables.md) in the design. After validating ownership and dependencies, the lead follows each output back through the individual contracts, including steps owned by the same module. Missing targets and unused outputs block confirmation. The hierarchy recomputes coverage before displaying assignments.

Intake derives a public handoff for each job before calculating the scope identifier. The existing approval, queue and audit paths bind that handoff to the job brief. A consumer waits for the usual independent verification of all direct producers. The handoff describes interfaces. Tests must still show that the implementation uses those inputs correctly.
## Application delivery after integration

An optional [application contract](docs/application-delivery.md) binds one command entrypoint, public usage notes and public input and output examples to the approved design. The packaging step checks the live queue, saved export, assignment packets and submitted source before rerunning trusted tests. It runs each command in a fresh isolated directory, first with no previous output and then with an existing report. A separate control replaces each helper with its original implementation. If every successful example still produces the same answer, the lead needs to check the wiring or strengthen the examples.

Only the accepted modules and public review materials enter the archive. The package check repeats the source and contract comparison before creating a new file. The archive remains subject to owner review. A successful exercise establishes behaviour on the specified inputs and gives no authority to publish or deploy the application.
## Resuming a bounded application repair

The [repair exercise](docs/debug-recovery.md) sends each trusted worker a faulty draft, public cases and a ticket. The lead replays the public diagnosis before submitting the proposal to the queue. An independent check and a combined application run are still required. The fixture tests operator selection on known code. Model reasoning and general debugging remain unmeasured.

A single coordinator holds a local lock. A replacement checks the active assignment and reads the original adapter journal before resuming. Missing or conflicting records stop the run. Once a ZIP exists, a retry must reproduce its bytes without overwriting the file. A separate recipient check executes the delivered command in a clean directory. The local interruption test covers a live worker, a committed submission and a published ZIP. It leaves external provider accounting, host loss and distributed recovery open.
## Public checks on a paired delivery

The [offline reviewer](docs/paired-review.md) reconstructs each handoff with the previous role's exact files and an explicit byte allowance. A team tester sees only the contract. No stage can truncate the handoff or replace a frozen test. A reviewer checks the public reference before comparing the submitted assertions with it.

Two narrow proposals are possible. A damaged final module can be restored from an exact prior draft. A reproducible JSON recursion failure can be handled at a direct parse assignment. Both preserve the original answer and require complete rechecking. A reviewable proposal still needs independent acceptance. The handoff records establish serialized size and content. They cannot establish inference cost or relative team quality.
## Predicting a failure before a repair

The [offline repair cycle](docs/repair-cycle.md) records an exact source line, a causal explanation, a falsifying control and the predicted outcome on a separate input. The coordinator measures that input after recording the forecast. A wrong prediction stops the attempt. One changed module is eligible for independent replay against the original contract and a separate case set. Failure or regression holds the result.

The reviewer supplies a decision on the pinned result. Only accepted evidence can contribute an advisory lesson to a new source. A lesson never grants a review decision. The local operator owns adapter review, role assignment, storage and the independent record of digests. The threshold example uses a deterministic comparison rule. It exercises the protocol without claiming general autonomous debugging.
## Choosing ownership from requirements

The [requirements planner](docs/requirement-planning.md) reads explicit products and acceptance checks. It holds unresolved decisions, unrecognised statements and inconsistent dependencies. It compares connected groups of at most three products and gives each elevated product a separate owner. Every eligible split uses the existing effort estimates and deadline checks.

A draft links each check to a source line, its owner and the final deliveries that depend on it. Revising a draft replays its inputs and traces effects through the old and new dependencies. The exported design still needs project fixtures and fresh agreement. Neither the planning digest nor the schedule proves the quality of a proposed split in operation.
## Staffing decisions and measured progress

The [local decision command](docs/decisions.md) compares staffing options using prior verified missions of the selected mode. The ordinary planning deadline and confirmation step remain in force. A separate target selects a feasible proposal or holds the work. The observer reconstructs the decision and checks current progress without issuing or cancelling a ticket.

The paired review scorer charges the common first submission to both the original author and the independent review arm. It checks method coverage, worker separation, lineage and stage limits. It relies on the operator for the original records and cannot infer model cost or prove who performed the work.
## Collaborative debugging and independent replay

The [debugging workflow](docs/debug-project.md) ranks lines reached by failing public methods and preserves passing controls. A local analyst records the diagnosis before the engineer submits a correction. The verifier replays the observation and compares both suites before and after the repair. Restoring each original module distinguishes lost checks from an incompatible import.

The reviewer checks the explanation and scope and replays verification against the retained result. An accepted repair can export the tested application and a separate principle for another project. The operator retains independent digests and controls access to private checks. A shared principle alone cannot prove coaching benefit or a team advantage.
## Comparing reviews on historical defects

The [historical review study](docs/review-study.md) checks that an original revision has both failing and passing tests and that its known fix passes every method. The operator retains the source history, input digests, reviewer assignments and scoring rules before issuing a case. Reviewers receive the same draft. Only the guided reviewer receives the registered advice.

Each review pays for the initial answer and one revision. The scorer repeats the tests in fresh offline sandboxes and compares corrections and regressions both against the original source and against the first answer. An advantage requires more completed repairs on every registered set. Worker assignments, timing and model identity remain operator records. An unchanged correct answer cannot demonstrate a coaching gain.

## Test-first review and upstream adoption

The local [review procedure](docs/review-study.md) can bind one executable prediction to an issued draft before the reviewer proposes a revision. The operator retains the probe ID and the timing record. A separate offline replay checks the original failure pattern, reference, draft and revision. Disagreements stay on hold for human review. A confirmed difference can justify a correction without establishing a team advantage.

The [adoption checklist](docs/adoption-checklist.md) tracks behaviors and source revisions for pstack, Noodle and Paperclip. The queue, approval boundary and existing 30 checkpoints remain unchanged. Reproducing an upstream case locally tests that specific behavior. Team comparisons require independent assignments with the same model and total limits.

## Swarm and Arena comparison

An operator [registers distinct projects](docs/arena.md) and equal total limits before issuing assignments. The solo engineer revises their own solution. One pair follows a registered split, a second follows a planner, and two independent proposals receive anonymous cross-review in opposite orders. Each step binds its parents. The verifier keeps losing work, rejected terminal submissions and all worker charges.

The local selector uses public tests and votes to choose whole functions. An externally retained identifier binds the assembly before private evaluation. The verifier repeats controls and checks the combined result, including the effect of every required function. A rejection prevents ranking. The operator remains responsible for trust, confidentiality, identity and timing. Fixed partitions and seeded repairs cannot establish a human comparison or a repeatable team advantage.

## Task-specific local routing and scoped delegation

A confirmed design may [pin one local task override](docs/task-adoption-839.md) within its source profile, skill and effort constraints. A recorded cooldown prevents early reservation. The worker checks the current route, transport and limits before pickup; receipts bind the task's actual parameters. No hosted escalation or automatic fallback is granted.

An operator-issued capability binds one accepted mission, manager, task, allowed action and expiry. The operator-mediated interface rejects expired, revoked and wrong-task capabilities. It projects only task metadata and preserves the existing dispatch checks. The trusted local operator interfaces remain unchanged; OS-level cross-user isolation is unverified.

## Adoption release inventory retention

An adoption advance requires independently pinned full first-parent qualification and confirms each prior passing test ID among current actual successes. [Rule G1](docs/retained-inventory-840.md) rejects missing or altered inventories before recipient qualification. It preserves the standalone host check and does not change runtime authorization, test execution isolation or architecture scoring.

## Matched scheduler and worktree comparison

The [Noodle comparison](docs/noodle-comparison-841.md) uses the actual reference scheduler and worktrees against the local queue on identical toy repairs, with no provider calls. TeamWright retains independent verification and rejects conflicting file scopes at intake, while Noodle can discover overlap at merge time. Reopening review state is not a power-loss test. Keep the observed upstream failure and differences visible; no architecture credit or comparative performance claim.

## Recipient verification and fresh engineering comparison

A separately installed [recipient verifier](docs/recipient-verification-842.md) binds an approved command, reviewed source digest and exact archive, checks the canonical handoff, then runs independent command cases under the existing execution boundary. An operator must authorize trusted source explicitly. Producer qualification alone is not acceptance. The [fresh transfer comparisons](docs/fresh-comparison-842.md) retain both adverse and tied outcomes; no teamwork gain or new score is warranted.

## Public repair selection and private verification

The offline [guided repair tool](docs/guided-repair-843.md) separates public observation, bounded repair and independent verification. The operator provides trusted inputs, an external commitment to the private cases and a separate receipt pin. The tool reuses the existing sandbox and operator edits. A public decision records both failed proposals and discarded alternatives. Only the verifier receives the held-out inputs. Its result does not authorize integration or delivery. The [roadmap](docs/adoption-checklist.md#roadmap) tracks later team, model and release work separately.
