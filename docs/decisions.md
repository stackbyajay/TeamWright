# Choosing a plan from observed timing

Use `aura decide` to answer two questions. How many builders does a small local project need to meet a target? Is a previously selected plan still on schedule? The command runs offline. It never opens a queue for writing, accepts an offer, calls a provider, retries a worker or relaxes a deadline.

## Start without history

From a source checkout, try the [capture brief](../examples/requirements/capture.txt). Use new output names and keep the JSON private. It contains the source request and the decisions.

```sh
python3 -BS -m aura decide examples/requirements/capture.txt
python3 -BS -m aura decide examples/requirements/capture.txt --answer rounding=floor --window 2000
python3 -BS -m aura decide examples/requirements/capture.txt --answer rounding=floor --window 4100 \
  --write ../design.json > ../decision.json
```

The first command asks for the rounding rule. Without earlier measurements the original 34–68 minute range converts to 2,040–4,080 seconds. A 2,000-second target holds the work. The last command presents the plan and creates an ordinary design. Only PRESENT can write a file. Supply starter modules, briefs and independent fixtures through the usual [intake process](requirement-planning.md) before confirmation.

| Action | What to do |
| --- | --- |
| ASK | Supply the missing choices with one `--answer key=value` per decision. |
| REVISE | Correct the brief or revisit a hard planning limit. |
| HOLD | Examine the alternatives and the shortest high estimate. Change scope or the requested target before proceeding. |
| PRESENT | Inspect the selected staffing, checks and responsibilities before giving any approval. |

`--cap` limits concurrency from one to four. `--budget` retains the original hard planning deadline in minutes. `--window` is a separate target in seconds. The target is assessed against a high scenario, which is an estimate. It does not guarantee a finish time or change worker leases.

With a window, the command requests the existing planner's preferred ownership map for each builder limit up to the cap. It checks all permissible staffing counts for those maps. A `planned_cap` in the exported design pins a different eligible count when a faster team is needed. Reopening that design still checks the cap and budget. The ranking prefers a fit, then fewer active seats, fewer calls, a shorter high scenario and a smaller worker limit. An infeasible set cannot export a design. The search does not evaluate every possible ownership map against historical times. Without a window the original designer's choice stands.

## Add measured history

Use local directories containing completed, single-attempt design runs and their unchanged projects. Select similar work from the same environment. For example, with two manual runs and a fresh brief, try the following.

```sh
aura decide work.txt --history old-a --history old-b --window 300 \
  --write next-design.json > proposal.json
aura decide new-run --observe proposal.json --history old-a --history old-b
```

The second command is for a mission opened separately using the reviewed design. Use the same history directories as before. The observer checks the design, selected cap, execution mode and replay of the decision. It rejects self-training and histories that ended after the new mission began. A saved JSON digest detects accidental edits. It cannot prove when a forecast was made or authenticate the person choosing the history. Retain a separately pinned copy before starting work.

The default mode is MANUAL. Use `--mode FIXTURE` when proposing a development exercise based on previous fixtures. One to 32 distinct completed local missions are allowed. Provider work, mixed modes, custom staffing policies, unfinished verification and duplicate histories are ineligible. History supplied to this command is a local planning input. No private fixture text is exported from it.

For each mission the planner takes the median number of seconds per original low build minute. Build duration includes the pickup delay and work through submission. A review includes idle wait for the verifier and checking time, excluding overlap with a preceding check. Time from the last verified task through integration is measured separately. The usual scheduler models occupied slots, dependencies and a serial verifier. Time waiting for a manager to issue a new claim is not separately modeled.

Each mission contributes one value per measure. The typical estimate uses the median across missions. The lower and upper scenarios reduce the smallest and increase the largest observations by 50% for one or two missions, or 25% for larger histories. Time steps round to whole seconds with a one-second floor. These are explicit heuristics. The sample contains only successful work, which can understate the time needed when failures or delays occur. A LIMITED estimate needs more evidence. UNMEASURED uses the original policy estimates. No range here is a statistical confidence interval.

Observation compares elapsed time since queue creation with the selected range. MONITOR means work is ongoing. ESCALATE calls for follow-up on an overrun, stall or integration lease due for reconciliation. STOP records a failed, cancelled or unverified outcome. OWNER_REVIEW requires completed integration. An early or late finish remains visible alongside the original policy assessment. The observer cannot approve a result.

## Compare reviews of a common draft

```sh
aura review-match manifest.json rounds.json --max-bytes 2500 --max-ms 120000
```

Register two or more cohorts before creating solutions. Use a JSON list of objects with `case`, `cohort`, `brief_sha256`, `tests_sha256` and `methods` (distinct test IDs). Each entry in the ordered rounds list includes the same case and hashes plus three records named `first`, `solo` and `team`. Each record has `worker`, `source`, positive integer `elapsed_ms`, `passed`, `failed` and `parent`. The two method lists together must cover the entire registered set. The first parent is null. Both revisions use the SHA-256 of the first UTF-8 source. See [the tests](../tests/test_review_match.py) for a complete example.

The original author reviews their own work in the solo arm. A different worker reviews the same original in the team arm. Each arm pays for the first draft and its revision. No unused allowance transfers between stages. A blank, failing or over-budget submission earns zero full solves. The score includes regressions and losses. Identical source with inconsistent test outcomes invalidates the comparison.

The scorer consumes reported records without running submitted code. Independent execution, worker identity, time measurement and the original case freeze remain the operator's responsibility. Source bytes and elapsed time cannot establish equal inference tokens, cost or context. A tie on already correct submissions gives no evidence of a team advantage.
