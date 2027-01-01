# Route a mission using reviewed results

The lead can prepare an allocation from a real workforce database and an optional benchmark registry. The planner proposes exactly one employee for each module. It records why other employees were held, what evidence was relevant, and whether a token limit changed the choice. A supervisor can release the approved work after the owner confirms the plan.

## Try the complete example offline

From the project root run these commands. The first uses the existing teaching assignment, two deterministic local adapters and a fresh temporary workforce. It cannot make live provider requests. The second needs the registry supplied in the release archive.

```sh
python3 -B -m tools.delegation_study54
python3 -B -m aura.route_history ../Evidence/observations/capabilities.sqlite
```

The first assignment counts passing builds, checks a target and produces a combined verdict. The fixture intentionally returns one wrong counting function. The independent target check succeeds, and the report stays blocked. The evaluator records the closed mission in the accountability journal, prepares a revised allocation and uses the existing replan path. Only the new simulated confirmation opens another queue. The original result and the original attempts remain intact.

| Module | First mission | Fresh mission |
|---|---|---|
| Count successful builds | Primary fails component verification | Second takes over and passes |
| Validate the target | Second passes independently | Second passes again under the new agreement |
| Produce the combined report | Blocked by the counting defect | Primary passes after both inputs are verified |
| Integration | Withheld | Independent check passes and returns the result for human review |

The earlier count failure only applies to the matching assignment. The primary engineer remains eligible for unrelated work. This exercises reassignment, inspection, component verification, handoff and integration. It measures no live model's engineering ability. The example rechecks every module in the fresh mission. Reusing approved binaries across missions is outside this release.

## Prepare an operator plan

Use a trusted [workforce](workforce.md) with enrolled engineers and current induction proofs. Set `AURA_WORKFORCE` to its private database and prepare a contract file with `routing.needs` listing each module's skills. The command replaces the descriptor and skill evidence lists using the current employees. Keep the original contract and the new design in separate locations.

The following settings illustrate two registered employees. Use the exact employee and module labels from your project. All four fields are optional. Every supplied cost must be a nonnegative integer estimate in millionths of a US dollar per assigned module. Supply comparable figures for all profiles or omit the field. An omitted cost remains unknown.

```json
{
  "unavailable": [],
  "isolated_functions": ["count_items"],
  "configuration": {},
  "estimated_micro_usd": {"local_a": 12, "local_b": 5}
}
```

Use the full configuration digest from [route history](route-history.md) for a known employee only after checking the local model binary and settings. For example, populate the configuration object with the employee name as the key and the verified 64-character digest as its value. The planner compares the recorded provider, name and full profile fingerprint. It never queries an Ollama server. If identity is uncertain, omit the pin. Unpinned positive observations carry no weight. A matching hold still applies conservatively.

```sh
export AURA_WORKFORCE="$HOME/teamwright/workforce.sqlite"
project_id=builds
stage=$(mktemp -d)
python3 -B -m aura.allocate "$AURA_WORKFORCE" "$project_id" original.json \
  --settings settings.json --registry ../Evidence/observations/capabilities.sqlite \
  > "$stage/design.json" &&
python3 -B -m aura design "$stage/design.json"
```

Review the requirements, team, evidence, estimate, ceilings, roles, questions and alternatives. An unresolved shortage yields `NEEDS_REVISION`. A successful preview leaves the queue unopened. For an actual assignment put the reviewed design in a separate project with the intended base modules, briefs and independent tests. Start the discussion with `python3 -B -m aura new "$run" "$project"`. Answer questions and accept only the latest complete scope.

## How the decision works

1. Derive the dependency graph and effort from the contracts. Treat elevated risk, multiple contracts, prior handoffs, a novel module or declared uncertainty as complex work. A lead must explicitly identify a self-contained Python function. A multi-input integration module cannot borrow a score for isolated coding exercises.
2. Remove unavailable employees, missing induction, missing skills without trial permission, hosted provider kinds, specialists without a brief and applicable benchmark holds. Keep each rejection in the plan. An employee must cover the whole assignment. A fresh onboarding result and historical qualification remain separate.
3. Consider modules with the fewest eligible engineers first. Prefer fewer unverified skills. For complex work sort by the matching project review record and then benchmark results before workload and capacity warnings. For ordinary work consider workload and capacity warnings before prior outcomes. Break remaining ties by core membership, lower estimated cost, lower output reservation, available timing forecast, faster forecast and finally employee label.
4. The project review fraction is `(passes + 1) / (passes + failures + 2)`. This gives a new binding a neutral starting value. It uses the same project, employee epoch, profile fingerprint, module and skill set. Only recorded PASS and FAIL reviews count. A blocked downstream task, timeout without a review or missing outcome gives neither a pass nor a failure. The benchmark fraction uses solved divided by all planned items. Use these values for ordering only. They cannot predict success probabilities.
5. Reserve enough output tokens for remaining tasks and report the final choice and feasible alternatives. The existing capacity planner can adjust a preferred choice. If the mission ceiling cannot cover every assignment, confirmation stays blocked. The algorithm uses deterministic priorities. It may miss a globally optimal schedule. Forecasts are advisory. Explicit token, lease and request limits remain binding.
6. Check the frozen workforce and recorded reviews before confirmation. The queue checks current employment, skills and reviewed knowledge again at admission and pickup. The worker checks actual configuration and route identity before consuming its ticket. Only unkeyed loopback Ollama chat endpoints or trusted offline custom fixtures are accepted on this route. Keep fixture and Ollama workforces separate. Operator code and the local daemon are trusted. The program cannot inspect an adapter's implementation, verify the loaded model binary or rule out downstream forwarding by a local service.

The optional cost estimates are tie-breakers. They are neither billing measurements nor a spending authorisation. Hosted providers remain outside this allocation path. The existing manual workflows are unchanged.

## Delegate and learn

Use [one delegation cycle](delegate.md) after confirmation or a change to the queue. Each eligible manager issues work to the named employee. Engineers use the existing worker path. Reviewers inspect proposals before submission, then a separate verifier checks each result and integration. No daemon is installed.

After a closed run use `python3 -B -m aura accountability capture "$AURA_WORKFORCE" "$run"` to record the result. Prepare a new design from the original source with `aura.allocate`, keeping the old project and its evidence unchanged. For a blocked run, use `python3 -B -m aura replan "$run" "$fresh_run" --project "$fresh_project"` to link the replacement discussion to the previous plan. A different engineer, cost basis or task split requires a new confirmation. No earlier permission is carried over.
