# Follow up on early and late work

TeamWright 0.4.9 · [Architecture](../ARCHITECTURE.md)

The lead estimates work before approval. The programme manager compares observed progress with that original range and asks for a review when a milestone slips or a task finishes outside its range. A forecast alone never ends work or extends a provider request. The existing lease, attempt, token and explicit cost limits still apply.

## Observe the original agreement

Run these commands from the source root. Replace RUN with the folder of an approved design on this host.

```sh
python3 -B -m aura timing RUN
python3 -B -m aura timing RUN --count 4 --interval 10
```

The first command takes a single snapshot. The second returns up to four snapshots, ten seconds apart, ending early if the mission closes. A read-only database connection preserves the queue. A lease past its limit produces a follow-up signal. Only normal queue reconciliation can settle the lease. These commands make no provider requests or retries.

| Observation | Meaning |
|---|---|
| Task estimate | The approved build range, in minutes. Both endpoints count as on time. |
| Actual work | Seconds from pickup to submission, including any inspection before submission. A direct submission without a pickup uses claim time. A task awaiting pickup has no measured work. |
| Provider | Elapsed seconds from the original routed receipt, when present. This measures the provider request and response handling. Waiting to inspect a proposal belongs outside this figure. |
| Dependency and dispatch | Seconds spent waiting for prerequisite checks, then waiting for a reservation. A failed prerequisite can leave the second interval unknown. |
| Pickup and review | Time awaiting pickup, waiting for a reviewer after submission and running independent checks are separate fields. |
| Schedule delay | Seconds past the high-scenario submission or verification milestone, measured from queue creation. An engineer can finish quickly after a late handoff. |
| Overall | Seconds from queue creation to observation or closure, including waiting and final integration. Each mission keeps its own approved range. |

A verified component can be early, on time or late. A pending check cannot earn a finish label. The mission needs successful integration before any finish label. A failure, cancellation, missing evidence or an unmet prerequisite never counts as an early finish. A stalled observation warrants follow-up. The clock cannot establish whether an engineer is idle.

## Close the feedback loop

Keep a local SQLite file outside the run directory. The first reviewed note creates it. Use a task ID such as `a` or use `mission` for the whole run. This example illustrates an operator review. Substitute only facts you can support.

```sh
python3 -B -m aura lesson RUN lessons.sqlite a \
  --reason "The proposal waited for inspection while the reviewer was occupied." \
  --missed "We counted generation time and omitted the reviewer's availability." \
  --change "Check reviewer availability when scheduling parallel builds." \
  --evidence "Compare the pickup, provider receipt and submission with the review log." \
  --author "programme"
python3 -B -m aura timing RUN --register lessons.sqlite
```

Use the same fields for early completion. Check whether requirements or test coverage changed, whether a component was reused and which assumptions were too conservative. If the cause remains unknown, say so and record what would resolve it. The tool links event evidence and stores the explanation as an operator statement. It cannot verify the explanation. Omit sensitive material, hidden examples, endpoint details and raw logs.

Each alert now lists matching lesson IDs. An empty list means the current observation still needs a review. A later finish requires its own review even when an earlier delay has already been documented. Work and verification continue independently of this register.

## Use reviewed lessons in a future plan

```sh
python3 -B -m aura staff design.json roster.json --register lessons.sqlite --write revised.json
```

The proposed design includes the latest matching module notes from the chosen project. A mission-level review stays available to programme management. The roster project ID must remain stable. Older designs without an ID use a local digest of goal and project path, so lessons from those designs stay separate. Review all imported notes before agreeing to a new offer.

The register uses a local transaction and a digest chain to detect inconsistent entries. It is append-only through the application. Keep backups on a trusted host. Author labels are self-reported. Neither a recorded explanation nor a history of quick work awards a capability, changes a worker's weights or grants approval. Simulated approvals remain labelled `demo_replay`.

## How to read the evidence

The submission and review milestones have separate delay counters. A late submission can still finish review ahead of the final milestone. A routed receipt is bound to the original request. An older unrouted submission can have an unbound receipt. Inspect `receipt_binding` before using provider time. Mission reviews are tagged with `*` in the manager's planning copy. Per-module notes are associated with their original module.

Consent source and observed mode are separate. A person can approve a fixture. Check `mode` on each record. The manager should distinguish a simulation, actual provider work, manual work, mixed results or unavailable evidence. Review notes are explanations from their named author. They supply no automatic change to the estimate, model or permissions.
