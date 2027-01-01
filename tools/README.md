# Experiment tools

Use the [project guide](../README.md) for normal work. The scripts in this directory are experiment drivers and checks. Some require model installations or locally recorded experiment state.

## Offline checks

Run these commands from the repository root after reviewing the teaching code.

```sh
python3 -I -B tools/check_delegation42.py
python3 -I -B tools/check_parallel.py
python3 -B tools/team_view.py /tmp/team-plan.html
python3 -I -B evidence/recovery-study/qa/verify.py
python3 -B tools/recovery_view.py evidence/recovery-study/trial /tmp/recovery.html
python3 -B -m unittest discover -v
```

The scheduling view uses only the public design. The recovery verifier checks the positive and negative offline scenarios. The test suite executes trusted examples and uses simulated provider transports. The lab and capture revalidation examples have simulated confirmations. No example authorizes a live run.

## Reproduction limits

The packetizer starter in `evidence/packetizer/trial/blind/maple` is intentionally incorrect. The independent verifiers pin its exact source as a negative control. The portable tests regenerate public traces and mock review decisions in temporary directories.

Several older tools expect local data from a particular study. These include the sensor comparison, sensor repair and trace comparison drivers, later patch trials, and report generation from those studies. The public tree omits their operator agreements, live model responses and run histories. Preserve the checks on the input data. To conduct a new experiment, create a fresh scope, present it for approval and record separate evidence.
