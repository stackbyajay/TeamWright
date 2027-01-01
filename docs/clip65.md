# Locate the first clipped sample in each audio period

This local development exercise starts with a deliberately faulty consumer. Its output uses the period number as a recording offset. Separate tasks supply a splitter and a threshold detector. A third task diagnoses the first bad recording index and predicts the result for a second recording. The queue can then release a repair task if both helpers and the diagnosis passed independent checks.

Run `python3 -B -m tools.clip65` from the repository root. This command uses prewritten fixture responses, an isolated temporary directory and no network. It never starts Ollama. The exercise is a controlled test with a single worker profile. It cannot establish a collaboration advantage or production readiness.

## Acceptance

For integer samples, positive width and positive limit, retain every period including the short final one. Negative and positive samples at the threshold count. Return one absolute position per period and preserve the sentinel −1 for clean periods. An empty recording has no periods. Inputs must stay unchanged.

The public example should yield `[1, 5, -1, 9]`. The starting consumer with correct helpers yields `[1, 3, -1, 3]`. The private component grade uses five checks per function. The diagnosis is a prerequisite and earns no extra point. The integration checker varies the output of each helper independently on each period. Missing helper calls, discarded results or changes to inputs block the join, even if all fifteen answers appear correct. Replaying saved evidence requires the dependency verdict. A full rerun recomputes it.

## Operator boundary

Only use the Python API in a single dedicated process with a trusted checkout, trusted test files and a new local directory. The operator obtains explicit assignment approval first. The scope fingerprint from `permit(home)` binds the directory and exercise, and cannot establish who approved a run. Keep one directory for the whole assignment. No approval carries over to another assignment. The offline command never changes to live mode.

The optional local route is Qwen2.5-Coder 7B at loopback port 11555 using the Ollama chat endpoint. Verify the local server, model and disabled cloud forwarding separately. One onboarding request has 120 seconds and four work requests get up to 300 seconds each. Each request allows 512 output tokens. There are no retries, substitutions or paid routes. Each attempt is recorded before transmission. Metering records a complete answer exactly at the cap and rejects truncation, overshoot, missing counts or an unexpected provider. Stop dependent tasks after failures and continue safe independent checks. Never automatically resubmit a timed-out request.

After approval, `begin` prepares the mission. For each released task, `propose` writes a single proposal. Inspect its complete text for safety first. Only then pass the inspected file map's canonical digest to `inspect_step`. Do not execute untrusted source. `finish` joins fully verified tasks and reruns the audit. This pilot is for trusted Python exercises. The restricted checker does not provide general-purpose isolation for untrusted programs. Keep raw requests and replies private. Reports from mock transports must be labelled as simulations.
