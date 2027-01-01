# Select a team for a new goal

1. Restate the result with units, inputs, exclusions and a concrete example. Record questions. Use `aura design --goal "…"` for the offline interview or name a planning profile explicitly. Keep any response advisory.
2. Review each contract's write target, reads, output and observable check. Every input comes from the external list or one producer. Keep one owner per file. Ask the owner to resolve cycles, conflicting outputs or missing inputs. Never guess the intended producer.
3. Run `aura design PATH/design.json`. Compare the time scenarios, critical path, conservative bound, service limits and number of worker slots. Choose the fewest slots meeting a deadline, or prefer the fastest high scenario and break ties on low time then fewer slots. Declare where the provider will serialize calls.
4. State the number of assignment owners, concurrent engineers and coordination seats separately. One operator can cover the coordinator, programme manager and engineering lead. Assign a separate quality reviewer. Explain any subteams or shared resources. A worker blocked on earlier verification consumes no reserved slot.
5. A trusted project author independently prepares the public briefs, starter modules and both test sets. Show the resulting `aura new RUN PROJECT` offer. Hold dispatch until explicit approval of this version. Reopen corrections and restate the goal before confirming. Budget shortfalls require revision.
6. For a designed job the CLI reserves one proposal per task. Inspect the original saved proposal before submitting with the reported worker. Never silently edit the worker's text. Require checks by quality and a joined verdict. Preserve completed work on a failed sibling. Escalate on failure or exhausted allowance. An operator decides whether to scope another run.

## Delegate an accepted design

Read the hierarchy before dispatch. The chief owns the whole engineering tree, the engineering lead coordinates domain leads and each domain lead controls its descendants. Quality and programme roles do not issue engineering assignments. Use `aura delegate RUN MANAGER` to reserve eligible work or restore that team's missing packets. The optional `--manager MANAGER` on `aura parallel` also limits the provider pickups. Neither operation lets a team skip another team's place in the approved capacity window.

A replan is a fresh decision. Check the original blocked task, past attempts, previously verified work, changed contracts and available slots. Reconsider the previously permitted worker range under the new deadline. Show any increased budget or new roles and ask all open questions again. Do not copy approvals or grant prior test credit.
