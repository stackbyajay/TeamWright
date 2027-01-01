# Use measured results during routing

Build a [capability registry](model-registry.md) by replaying inspected local evidence. From the project root, export its task observations with this command.

    python3 -B -m aura.route_history ../Evidence/observations/capabilities.sqlite

The command reads one registry snapshot and prints a JSON array. It does not run a model, test code or grant permission to dispatch. A missing or invalid database produces a nonzero exit. Check that exit before using the output. Keep the original registry and benchmark archive with the agreed plan.

## Match the right work

| Field | Meaning |
|---|---|
| `configuration` | Fingerprint of the archived profile plus model identity, including the installed model digest, quantisation and Ollama version |
| `profile` | Fingerprint of provider settings, including host, model tag, thread count and limits |
| `provider`, `model` | Recorded provider and model name for checking the match |
| `task` | Exact archived class, one of `python-functions`, `handoff-source`, `handoff-recipient` |
| `record` | Reference to the original run in the registry |
| `verdict` | Per-observation ceiling of `SUPERVISED_TRIAL_ONLY` or `HOLD` |
| `solved`, `planned` | Verified Python solutions out of all 25 planned or a binary outcome for a single handoff role |

Read the rows together with the [model advice rules](model-advice.md). A matching hold remains relevant even when another run supports a trial. The rows are sorted by configuration, task and record for reproducibility. This ordering gives no priority to any run. A handoff can contribute one observation per role to the same record. Success as a source gives no credit as a recipient.

In the archived sample the 3B configuration solved 22 of 25 Python functions and passed one source handoff. The 7B recipient was held after an inconclusive transfer with an incorrect application. These trials do not measure a hosted model or a complex subsystem. Reusing a model name after replacing its binary cannot establish a match.

## Trust and limitations

The exporter uses the existing registry checks and task-specific assessment rules. It rejects duplicate role observations and contradictory identities or counts. A compact array can be checked for structural consistency but cannot prove its own origin, completeness or which binary is currently installed. Use a trusted local registry and compare the full configuration with the intended deployment before giving evidence any weight. A history entry alone cannot supply an onboarded worker, a skill, a budget or the owner's confirmation.
