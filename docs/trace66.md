# Compare PCM trace layouts

The pilot uses the two unmodified local helper submissions from the previous clipping assignment. The worker must identify a fault in a consumer that converts a hit within each period to an absolute recording position. It must also predict the correct first hit of the final period in a second recording. A deliberately short stride and a one-based offset supply two distinct faults. Both produce at least two incorrect rows.

## What changes between requests

The columns format groups measurements into parallel arrays. The rows format groups the same fields by period. The fields are the period number, start, local hit, observed index and required index. Each pair uses identical source, helper bodies, instructions, sample lists, answer schema and budgets. The second recording includes raw samples only. The answer schema limits the shape of the response and permits every cause and integer, including wrong ones.

Local Ollama 7B receives four independent chat requests in the order columns, rows, rows, columns. One process serves them serially with 4,096 context tokens, temperature zero, up to 512 output tokens and 300 seconds each. Cold loading, prefix caching and the different input lengths affect timing. This small experiment cannot measure general superiority or a speed advantage.

## Acceptance and replay

The collector fixes the public plan and checks the prior helper sources and independent answer commitments. It records an exclusive start, a raw reply and usage per call. Timeouts, unmetered replies, conflicting truncation flags and exhausted budgets do not qualify. Other independent work can continue. No retries or borrowed budgets. All four diagnosis requests must finish before any repair request.

A repair requires all five correct fields, including the unseen prediction. An eligible repair has one call under the same limits. It receives a format-neutral prompt with both helpers and its verified diagnosis. The local judge accepts only a reviewed source digest. It exercises the project evaluator and the per-period dependency gate. Independent verification must also preserve previous passes, check both recordings and pass the frozen consumer suite.

The optional explanations from aura/position_checks.py classify numerical inconsistencies after the run. They never replace model answers or independently permit repair. The two fault definitions and helper source pins are trusted inputs to this specific experiment. Do not substitute untrusted Python. This benchmark uses the existing validation gates with previously verified helpers. It does not run a new full workforce mission.

From a writable copy of the evidence bundle, run `bash replay.sh`. From the source tree alone, run `python3 -B -m unittest tests.test_trace66`. Neither requires model access. The bundled original collector is preserved for audit. The later fix rejects contradictory truncation flags on either the top-level response or the nested message. No such flags occurred during the trial.
