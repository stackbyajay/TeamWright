# Diagnose a failing public example before reimplementation

Use the same task contract and reviewed baseline for each engineer. Give the failing public call and public test file. Require a prediction for the old result, the required result, the faulty operation, the proposed replacement approach and the complete source. Keep hidden checks and other engineers' submissions separate. Treat a good diagnosis as a hypothesis until verified.

## Review public progress

1. Reject changed test inventories, incomplete executions and stale source associations. Supported automatic examples are simple `unittest` methods containing one direct `self.assertEqual` call with literal inputs and a literal expected value, on a single directly imported Python function. For other shapes supply an independently reviewed reproducer in a new assignment.
2. Reproduce an old failure on trusted code. Compare the predicted and expected values with the measured public example. Inspect the explanation independently. The prediction check cannot validate the quality of an explanation.
3. Require a public failing method to start passing to earn repair credit. An error becoming an assertion failure is still unresolved. A newly failing method takes priority over gains elsewhere.
4. Use the prior reviewed source and public failures to select a new approach. If a second submission has the same executable structure and fails again, escalate it, retain the evidence and release its capacity. Respect a lower attempt ceiling. A public pass still requires independent held-out verification and integration.

## Inspect the earlier trial

From the source directory, `python3 -B tools/trace_trial.py history` checks the four stored proposals against their controls. It does not execute the submitted modules. The old records stay unchanged.

## Separate paired experiment

Use `python3 -B tools/trace_trial.py preview` to regenerate the public examples with the already inspected original baseline. Restate the scope to the owner and collect an explicit yes, no or correction. Revisions require a new preview and confirmation. Record the actual reply and current proposal ID. No model is selected automatically after a rejection.

Only for a confirmed scope, use the following procedure. Check that the exact Ollama version, cloud-disabled loopback environment and approved model digests match the preview. Use a fresh working folder. Keep the order fixed and allow one request for each assignment. The terminal `UNAVAILABLE` state marks missing profiles as untested. Do not substitute a model.

```bash
python3 -B tools/trace_trial.py lock runs/paired --scope-id "$APPROVED_SCOPE_ID" --reply "$OWNER_REPLY"
python3 -B tools/trace_trial.py generate runs/paired 3b-counter
python3 -B tools/trace_trial.py generate runs/paired 3b-gaps
python3 -B tools/trace_trial.py generate runs/paired 7b-counter
python3 -B tools/trace_trial.py generate runs/paired 7b-gaps
python3 -B tools/trace_trial.py inspect runs/paired
```

Before execution, independently inspect the exact decoded code, including resource usage and side effects. Withhold model identities during separate scoring when possible. Reject unsafe code without executing it. Review the candidate handle and the correspondence between diagnoses and source. The test subprocess runs with local user permissions. Only execute inspected code in a trusted environment.

```bash
python3 -B tools/trace_trial.py measure runs/paired --handle "$REVIEWED_HANDLE" --reviewer quality --trusted-code
python3 -B tools/trace_trial.py replay runs/paired --trusted-code
```

Preserve all errors, missed predictions and untested cases. No earlier module may fill a missing submission. A correct trace plus 37 passing tests permits independent review. The command never publishes, deploys or self-approves a candidate.
