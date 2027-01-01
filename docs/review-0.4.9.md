# TeamWright 0.4.9 · Scope, staffing and learning

27 December 2026 · Ajay Kumar Nandam (@stackbyajay), assisted by OpenAI

**Offline verification passed.** The exercise covers executable scheduling, local custom workers, separate verifier methods, recovery and handoff. It cannot establish the coding ability of a live model. No live inference, publication or deployment occurred. The original vibration result remains closed.

[Team guide](team.md) · [Independent checks](qualification/0.4.9/checks.json) · [Architecture](../ARCHITECTURE.md)

## Planning comparison

The original vibration design with its historical capacity policy still reproduces its blocked 0.4.8 decision. The 0.4.9 example adds an explicit project roster, new-work declarations for sample changes and shock reporting, two uncertainties, one shared slot and a 60-minute planning target. These are illustrative inputs for the comparison. The target is independent of the preserved 600-second and 512-token limits per request.

In the new draft, the four assignments have ranges of 8–23, 7–16, 6–21 and 11–38 minutes. With serial execution, review and integration they yield 44–122 minutes. The three historical timing risks and the missed target appear as warnings. The draft has no dispatch permission. The old 6 passed, 1 failed and 26 untested checks remain unchanged.

## New offline engineering exercise

The contract asks for a weighted overload report across half-open freight bookings, simultaneous loading and unloading, exact type and range checks, merged equal adjacent spans and the earliest occurrence of a peak.

| Exercise | Independently checked outcome |
|---|---|
| Missing validation skill | An unavailable compliance specialist causes a staffing gap and prevents confirmation. |
| Proposed team | Three core members and one temporary specialist cover five assignments with two available slots. Analysis owns two linked assignments. The estimate is 48–116 minutes under the declared assumptions. |
| Deliberate validator defect | Two public methods pass on B. A separate private method rejects acceptance of a boolean. Across four attempted modules, 15 methods pass and 1 fails. Three verified modules survive. The final assignment consumes no attempt. Integration is withheld. |
| Fresh control | A separate simulated approval covers a complete recheck. All 20 component and 3 integration methods pass. The integration oracle includes 20 independently enumerated distance comparisons. Export replay produces five fixture-only records. |
| Lessons | A failed validator and an early completion due to prepared code appear in the next unapproved planning draft. The prior run is unchanged. |
| Time variance | Controlled clocks and a real queue show 7m 40s and 16m 20s against an 8–16 minute component estimate. The latter raises an overrun before submission. Both pass the component check. A further 20-second wait is recorded separately. |
| Shared machine | Separate local processes contend for a shared device and a named member. The losing assignment keeps its unspent pickup. The tests cover different limits, exception cleanup and forced process exit. |

The operating system, queue, provider adapter path, verifier and register ran locally. The workers returned inspected reference implementations or a deliberate mutant. The timing study advances the queue clock. Its elapsed times cannot be used as real performance data.

## Review findings and independent rechecks

| Area | Reproduction and impact | Correction and recheck |
|---|---|---|
| A · Scarce skills | A generalist takes a flexible job before the only job it alone can do. A second member remains idle and an otherwise feasible plan misses its deadline. | Start with fewer eligible members. Swapping member names now yields a 31-minute high scenario in both cases. |
| A · Historical bias | A slow historical core profile could trigger selection of an unbriefed specialist and block approval. | Check briefing and core availability before historical risk among equally qualified options. Slow history remains visible. |
| A · Independent roles | An engineering profile named quality or a case variant blurred who verifies work. | Reject reserved organisational labels and duplicate names ignoring case. The supervisor also checks that the reported roster and resource cap match the selected assignments. |
| A · First assignment | A profile with tighter configured limits and no speed record could be held indefinitely, or a fractional timeout could make its receipt unverifiable. | Apply the tighter pinned limits at runtime. The 30.5-second, 256-token control completes pickup. The exact approved limits still apply to measured profiles. |
| B · Timing evidence | Missing pickup or join events, or a contradictory review status, could create a false finish label. A quick review could conceal a late submission. | Reconcile event order, identities, results and integration. Preserve separate submission and verification delays. Missing or contradictory evidence invalidates the observation. |
| B · Learning continuity | Repeated observations could duplicate a note. Fallback project IDs could prevent later import. Simulated providers could be confused with operator approval. | Deduplicate by events, validate a portable project ID and preserve execution mode separately from consent. Both mission and module notes appear in the next offer. |
| B · Availability | Case changes could acquire another member slot. A long estimate could hide expiry risk. | Use case-insensitive member locks. Warn if a range reaches the 60-minute ticket limit. |

Independent checks also simulated 500 dependency graphs and 2,500 schedules, including 1,500 mixed-duration cases. The observed schedules respected their modelled ceilings. These probes are separate from the two overlapping regression suites. A second small fixture with repeated members passed independent component review, integration and replay.

## Remaining limits

The manager is a deterministic policy on a trusted host. It needs structured task descriptions, real skill evidence or explicit trials and named profiles. Allocation is heuristic. The lead still owns the assumptions. The register records an author's explanation and evidence, without independently proving causation. The manager uses the register when it is supplied for the next planning review. Long-term model memory, automatic hiring from external services, continuous background monitoring, distributed scheduling and an automatic update to model weights are outside this release. New live qualification is untested.
