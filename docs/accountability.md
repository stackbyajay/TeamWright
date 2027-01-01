# Review delivery across worker and model changes

TeamWright 0.5.0 · [Team planning](team.md) · [Timing reviews](retrospective.md) · [Architecture](../ARCHITECTURE.md)

A programme manager can record a reconciled, closed mission in the organisation's local workforce database. The record preserves the original assignment, requested skills, model fingerprint, delivery timing and independent verdicts. A later model change leaves those historical results with the original employee generation.

## Record an outcome

Use an existing workforce database, a completed, blocked or cancelled managed team run, and the project ID from its approved roster. Run the first command while the accepted inputs, run directory and evidence remain available.

```sh
python3 -B -m aura accountability capture workforce.sqlite RUN
python3 -B -m aura accountability show workforce.sqlite PROJECT_ID
```

The capture uses the same approval and evidence checks as the timing observer. It never runs a candidate, awards a skill, changes the queue or contacts a model. An open mission or a missing approval or verification record needs attention before capture. A repeated capture of identical evidence returns the original record. Conflicting evidence for the same mission raises an error.

The journal keeps observed outcomes after the working directory has gone. Keep the original run and accepted source tree separately for audit and replay. The local integrity chain and head detect accidental reordering, changes and missing rows. They depend on a trusted host and cannot authenticate an author.

## Read the report

| View | Meaning |
|---|---|
| `records` | A historical entry per captured mission. An assignment includes its module, skills, actual timing, accepted estimate, direct manager, review result and receipt reference. No candidate source, private test output or lesson text is included. |
| `members` | One list per profile. Group by employment generation, model fingerprint, mode and attribution. A blocked dependency counts towards the plan and carries no skill credit. |
| `managers` | Direct assignment results per reporting role. Count each assignment once, without repeating it under every ancestor. Names such as `engineering-1` identify roles in the mission hierarchy. |
| `programme` | End-to-end delivery, integrated missions, integration outcomes, elapsed-time accuracy and use of local reservations. |

A registered assignment has `BOUND` attribution. A 0.4.9 team lacks a workforce identity, so its history stays `PROVISIONAL` even if the same label appears today. `FIXTURE` remains separate from `PROVIDER`, including when a human approved an offline worker. Mode describes the selected execution path. Only the task evidence can establish whether a particular assignment reached an actual pickup.

## Metrics and their limits

- **Quality.** `review_pass_fraction` divides passing reviews by recorded review decisions. The denominator excludes work without a review and cancelled assignments. The fraction is null when the denominator is zero. Failed assignments, held dependents and cancellations are separate counts. Integration status is an independent signal.
- **Time.** An 8–16 minute estimate followed by a verified 17-minute finish has an absolute range error of 60 seconds. Every verified finish inside the range contributes zero. `timed_completions` is the denominator of the mean. Failed, blocked and cancelled work contributes no timing score. Project timing uses completed integrations. See the timing guide for the distinction between submission, inspection and review.
- **Reservations.** `peak_reserved` counts the most simultaneous reserved engineering slots in one run. `reservation_fraction` divides summed occupied slot-seconds by available slot-seconds from mission creation through closure. Reservation time includes pickup waits and component review. This metric cannot measure GPU utilisation or concurrent usage across projects.

Compare similar tasks, risk, hardware, tests and budgets before interpreting changes over time. These observations describe delivery under each plan. They cannot establish a manager's causal impact without a separate controlled comparison.
