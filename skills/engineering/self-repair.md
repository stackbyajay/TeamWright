# Running the sensor repair experiment

Use the source checkout with Python 3.11+, Bash and the pinned vendor files. This is a bounded repeat of one approved scenario. A new workload or budget needs its own goal agreement and frozen baseline. Keep the earlier paired comparison unchanged. Never put private test cases, reference implementations or review notes into requests.

## Read the existing run

The offline report and saved receipt JSON require no model. The exact decoded files and the diagnosis are available in each submitted JSON. Check the source before replay. The subprocess runner uses temporary files, runs with the current user's privileges and provides no isolation against hostile code.

```bash
python3 -B tools/verify_repairs.py replay evidence/repair/run --trusted-code
python3 -B tools/repair_report.py evidence/repair/run results-copy.html
```

## Conduct an approved local replication

1. Restate the assignment, staffing, time, limits and acceptance criteria. Resolve corrections and record an explicit yes. The scripts reproduce the fixed experiment only. Start a fresh folder. The original solo modules have already been reviewed.
2. Verify the local Ollama version and loaded model digest match the preflight. Use cloud-disabled loopback and one model request at a time. Each attempt starts a fresh request, carrying prior source and public observations explicitly. No hosted fallback is available in this experiment.
3. Run the commands below for the initial task. A proposal alone authorises no execution.

```bash
python3 -B tools/repair_sensor.py start runs/repeat --confirmation Yes
python3 -B tools/repair_sensor.py propose runs/repeat counter 1
```

4. Have an independent reviewer read the source in the submitted JSON and confirm its handle. If unsafe, stop. Preserve the rejection and never run it. After trusted inspection, use the exact handle displayed for the inspected response.

```bash
python3 -B tools/verify_repairs.py verify runs/repeat --task counter --attempt 1 --handle "$REVIEWED_HANDLE" --reviewer quality --trusted-code
```

5. Follow the next BUILDING task and its assigned attempt number. Repeat proposal and inspection separately. Do not work around the budget or add an extra attempt. On a transport failure, inspect the recorded event and the next assignment. A missing or unexecuted response precludes a complete three-stage score.
6. Finish when there is no pending assignment. Run the diagnostic replay only after independently inspecting all recorded modules. It scores the original, first and latest available code for both modules together. Compare exact case IDs with an independent execution. Retain failures, errors, unchanged submissions and regressions.

```bash
python3 -B tools/verify_repairs.py finish runs/repeat --reviewer quality --trusted-code
python3 -B tools/verify_repairs.py replay runs/repeat --save --trusted-code
```

The diagnostic score never changes the queue. Export requires both module approvals and a passing integration decision. A failed run stays blocked.
