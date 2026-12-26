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
