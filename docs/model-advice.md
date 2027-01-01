# Choose a model for a supervised trial

A lead can check which local configurations have demonstrated the narrow task under discussion before proposing a team. The command reads an existing [capability registry](model-registry.md) with `registry.report`. It does not run the grader again, open a workforce database, contact a provider, create skill credits or dispatch work.

## Run the offline check

From the project root, point `registry` at the extracted 0.5.2 evidence or a dedicated registry built with the same protocols.

```sh
registry=/path/to/Evidence/observations/capabilities.sqlite
python3 -B -m aura.model_advice "$registry" python-functions
python3 -B -m aura.model_advice "$registry" handoff-source
python3 -B -m aura.model_advice "$registry" handoff-recipient
python3 -B -m aura.model_advice "$registry" complex-engineering
```

Use the exact task class that describes the full work. The lead classifies the task. The command cannot infer complexity from a brief. A module with dependencies, an entire application or a management assignment needs its own assessment.

## Read the decision

| Task class | Result from the two archived runs | Why |
|---|---|---|
| `python-functions` | 3B · SUPERVISED_TRIAL_ONLY | 22 of 25 isolated Python functions passed. One failed and two were ungraded. |
| `handoff-source` | 3B · SUPERVISED_TRIAL_ONLY | The original employee passed induction and recorded the requested facts correctly. |
| `handoff-recipient` | 7B · HOLD | The recipient recalled the facts, failed to flag missing context in the control and applied the facts incorrectly. The transfer was inconclusive. |
| `complex-engineering` or another unmeasured class | NEEDS_EVIDENCE | No observation supports this scope. Collect and independently validate a representative task before considering a recommendation. |

The labels 3B and 7B refer to the recorded Qwen2.5-Coder configurations on Ollama. The trials measured different work. They do not compare the two models on the same task or measure a hosted model.

Each candidate or held entry carries the exact configuration fingerprint, model identity, profile fingerprint, thread count and evidence references. Compare these with the intended setup. A matching model name alone is insufficient. The output lists candidates by fingerprint for reproducibility. It assigns no performance rank.

* A coding run needs a verified solution and positive registry guidance to support even a single supervised function trial. Failed and ungraded tasks give no credit. Blocked tasks are included in the ungraded count. A run with zero verified solutions stays on hold.
* A handoff requires every check for the specified role. The recipient must recognise missing context, recall the reviewed facts and apply them correctly. Missing, unverified or failed steps withhold the recommendation. A successful source cannot qualify a recipient.
* One held run keeps that configuration on hold for the same class, even if another run supports it. Import order cannot establish which result came later. Review the individual record and lock identifiers before planning a fresh assessment. No scores are averaged across runs.

`authority` remains `ADVISORY_ONLY` for every decision. Even a supervised trial still needs current [employee eligibility](practical-qualification.md), the applicable skill or trial checks, owner confirmation of the specific plan and independent verification. The command cannot check host identity, model availability or whether the binding is still current. Keep simulated and live histories in separate databases. A missing or inconsistent registry makes the command fail. A valid registry without an exact observation returns `NEEDS_EVIDENCE`.
