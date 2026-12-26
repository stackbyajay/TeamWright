# Verify the diagnosis before writing a repair

This is the 0.3.6 local laboratory procedure. Use one engineering lead, one local model and a separate verifier. Trusted local code only. A fresh process and isolated imports do not contain arbitrary untrusted code.

## Reproduce the closed trial

Inspect the PCM starting submission in evidence/packetizer/trial/blind/maple, the new framing starter, the positive controls and the public and private tests. Run from the extracted source tree.

```bash
python3 -B tools/verified_repair.py preview
python3 -B tools/verified_repair.py replay evidence/verified-repair/trial pcm 2
python3 -B tools/verified_repair.py replay evidence/verified-repair/trial framing 2
python3 -B tools/public_execution.py pcm --check
python3 -B tools/public_execution.py framing --check
```

These commands use the inspected starting modules. Each replay of attempt two reconstructs the first decision. A run that reached source verification would also need explicit trusted execution after inspection. The trace checker compares exact Python line events. Python versions may differ in repeated events. The evidence regression test separately checks the sequence of changed local values.

## Lead

1. Confirm the goal, staffing, dependencies, time, budget, constraints, acceptance criteria and unresolved questions. Request yes, no or corrections. Reiterate corrections until the owner explicitly agrees. Never reuse an earlier approval for another run.
2. Validate the negative and positive controls with both runners. Freeze the public observation and verify it still fails on the approved input. Use the preview digest to lock the new folder. Preserve the exact reply. The experiment reuses the intake checks, pstack TDD guidance and decision log, and the existing Ollama transport.
3. Allow two attempts per task at most. Each reserves up to 1,024 total output tokens, with 256 for diagnosis, and a 900-second ceiling starting at diagnosis. The deadline includes the gap for independent review before writing. The model-call measurements include the request time only. Use a local, cloud-disabled Ollama service with the pinned model and runtime. Never fall back to a mock or another provider.
4. Treat a reservation without a receipt or a mismatch in evidence as a blocker. Preserve it and investigate before further work. Do not delete flags to gain more calls.

## Engineer and independent verifier

1. The engineer receives only the contract, inspected starting code, public examples and an observed failure. During a retry it may also see its own prior submission. State actual and required behavior and explain the specific operation causing the difference.
2. The independent verifier checks actual control flow, language semantics and the effect on this input. Repeating a symptom or matching a visible answer does not explain a defect. Record cause.review.json with reviewer independent-verifier, the diagnosis receipt as subject, a timezone-aware at timestamp, a Boolean cause_verified and a written rationale.
3. If values and cause both pass, request a fresh implementation with only public context and a short prose strategy. The engineer owns every returned byte. No coordinator may correct a candidate. Reject a late, incomplete or unsupported response.
4. Before any execution, inspect the source for effects, validation, boundary behavior, ownership, complexity and suitability for the trusted test host. Record source.review.json with the same reviewer fields, the actual file SHA-256 as subject, and explicit safe_to_run, linear and correct decisions. Repeated copying of a growing prefix or shrinking suffix is a reason to reject a purported linear solution.
5. Only for approved code, run evidence/verified-repair/qa/independent.py with the task, candidate file, reviewed SHA-256 and a new independent.json path. The lead checks results against the AURA runner. Both must agree on all case IDs and statuses, restorations and regressions. Reject incomplete execution. A reviewer name in a local file is a process convention, not identity authentication.
6. Record the decision with finish. A failed diagnosis consumes an attempt without a write. Escalate after the second failure. A qualified candidate goes to the owner for review. No automatic publication.

## Command reference

Use the source tool with --help for parameters. The last experiment is closed. The following forms describe a separate newly approved run. Do not direct a generation command at archived evidence.

```text
python3 -B tools/verified_repair.py lock FOLDER --scope-id SCOPE_ID --reply REPLY
python3 -B tools/verified_repair.py diagnose FOLDER TASK ATTEMPT
python3 -B tools/verified_repair.py write FOLDER TASK ATTEMPT
python3 -B tools/verified_repair.py finish FOLDER TASK ATTEMPT
```

Run each action separately. Supply the appropriate review record before the next step. Omit write after a rejected diagnosis. Add --trusted-code only when reproducing an inspected source, including a retry that replays an earlier candidate. The separate running service, its pinned weights and reviewer decisions are external prerequisites. This pilot has no remote worker, automatic approval or paid fallback.
