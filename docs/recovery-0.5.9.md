# Recover the archived sensor project

The original local workforce job stopped with two failed modules. Both owners exhausted their allowances. One function extends a wrapping sample counter and the other computes missing ranges. Those exact final submissions are the starting point for a separately authorized local recovery. The task is an existing engineering exercise with real model failures. No production workload or hardware is involved.

## What is frozen

The incident importer currently supports just queue `50dd7fab21bced01a975ec3a` from engineering commit `4cfbe8d24017dad8bf3efd7c19c25f84b8a0d359`. It binds the snapshot, two final submissions, two raw receipts, two reviews, original suite results and scoring record to one nine-file digest. It checks the complete eleven-file sensor project, plan, tickets, candidate hashes, model identity, test source and method inventories. The combined starting digest is `0cab62d7858d38e647be9e954b750bf38ce85ae38b39b16f74fbf0815f63c370`. The historical queue and the archived run are read-only inputs.

The verifier reruns the 37 original methods and checks all outcomes against the archive before preparing a public job. Each worker receives its original public brief, signature, examples and their pass, fail or error statuses. To avoid repeating the same failed draft, each request asks for a new whole function without showing the old source. It is a replacement strategy. The model does not explain or edit its prior code. This pilot measures recovery under these constraints.

## Limits and decision rule

The new job runs locally on the pinned Qwen2.5-Coder 3B configuration in Ollama. One coordinator handles two owners in serial order on the same model. Each gets one generation and at most one correction following a public failure. A malformed reply stops that owner. A transport error or an accounting failure stops the run. There are no transport retries, alternate models, paid routes or manual edits.

Each call reserves up to 3,072 input tokens using a conservative byte allowance, up to 768 generated tokens and 300 seconds of provider time. Four calls are the maximum. The application writes each request before dispatch, then records the raw response. It checks the source, approved plan and retained records before continuing. A reservation in a started directory cannot be resumed. Keep the entire directory if interrupted. An unfinished request can still consume local compute.

The two public contracts require exact integers and ValueError on bad input. Recovery derives 20 additional public diagnostics from positive public examples by replacing one integer at a time with an equal integer subclass. These are checks on explicit requirements. They neither reveal private cases nor increase the original score. A rejected replacement stays in the evidence, and the unchanged file remains in the selected project. Replacing one module cannot replace the other owner's file.

After closure, the verifier reconstructs the prompts, limits, counters, selected sources and public decisions from the manifest and replies. It matches the external digest before opening the archived acceptance records. The original and selected pairs both run all five suites. The report lists method-level gains, losses and unresolved cases. RECOVERED requires both public acceptances, at least one new pass, all original methods passing and zero regressions. An unchanged 14/37, an incomplete run and a 36/37 score cannot qualify. A successful verification gives the owner a candidate to review. It grants no authority to merge, deploy or change the old queue.

## Replay from the private evidence package

Use a trusted Linux host with Python 3.11 or later and libseccomp. From the TeamWright checkout under dev59, the following commands use saved responses only. Verify the supplied file inventory and retained closure digest first.

```sh
set -eu
job=../evidence/recovery
ref=$(cat ../logs/receipt.txt)
python3 -B -m aura.recovery59 verify "$job" --closure "$ref" | cmp - ../logs/replay.json
python3 -B -m aura.recovery59 grade "$job" --archive ../evidence/original --project examples/sensor --closure "$ref" | cmp - ../evidence/grade.json
python3 -B -m unittest -v tests.test_project59 tests.test_recovery59
```

Use `python3 -B -m unittest discover -v` for the full offline regression suite. The CLI's prepare and collect commands are for a new, separately approved job. Never rerun them on the closed evidence.

## Limits of the evidence

Candidate compilation, public checks and the five original suites use individual restricted Linux processes. The supported subset consists of one unannotated Python function with the original signature per file. Project test code is trusted. The runner does not support arbitrary code repositories, arbitrary method inventories or untrusted test programs. Local digests detect changes relative to trusted references. They do not authenticate operators, attest host integrity or prove that no other requests occurred. The comparison between hosted and local inference is a distinct frozen v0.5.7 study.
