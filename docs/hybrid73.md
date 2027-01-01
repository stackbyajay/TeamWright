# Three ways to repair a predicate

Each of four broken functions comes with a contract, seed expression, six labeled inputs, one diagnosis probe and a finite verification domain. The driver uses a new single-attempt SQLite mission for each approach and assignment. All prompts, edits and source expressions are data. Only expressions passing the closed grammar can enter evaluation. Use the release archive on a trusted local workstation.

## How the three methods work

1. A single Qwen2.5-Coder 7B call chooses one of four defect statements and predicts a required result on an unlabeled input. The preselected defect and independently calculated result must both match. Failure closes the two model arms for this assignment. Other assignments and the independent search continue.
2. AI-only writes a replacement expression without the candidate list. Deterministic-only ranks public edits without model output. Hybrid asks the same model to pick one of the five best public edits, displayed in hash order. Its prompt shows the public scores and the confirmed defect. The model cannot edit the selection.
3. The driver stages submissions before grading that assignment. The independent verifier checks each input, including seven exposed ones per task. The held-out counts exclude all seven. Even one lost case blocks the edit. Only complete repairs go to separate queue verification, integration and then owner review. No deployment occurs.

All approaches get one submission per task and identical grading. Each diagnosis counts once in each model arm. The model budget allows two calls, 512 generated tokens and 300 seconds per call, with 4,096 context tokens. Each method using search is charged the entire common search, up to 2,048 distinct proposals per assignment. Unused capacity stays unused. A timeout, invalid answer or failed diagnosis earns no solve. Model inference and enumeration have different costs.

The editor tries variable swaps, repeated comparator replacement, integer rounding variants and local arithmetic or operator changes. It then tries a second local change. Ranking maximizes public matches, then minimizes public losses, edit depth, node count and source length, with text order breaking ties. This controlled benchmark was constructed with the four fault families known. It measures one run on short functions. Diagnosis measures recognition and one prediction. A verified cause does not establish that a model can independently explain a new project.

## Offline use

Run these commands from the source directory in the evidence archive. The trial command replays stored responses and builds temporary queues. The catalog command also checks original accepted queue records. Run the archive's full replay script for the independent checks of original receipts, held queues and clocks.

```sh
python3 -B -m unittest tests.test_hybrid73
python3 -B -m tools.trial73 ../evidence
python3 -B -m tools.catalog73 ../evidence
python3 -B -m tools.lookup73 ../reuse/catalog.json raster 11 15 16 191
python3 -B -m tools.lookup73 ../reuse/catalog.json sequence 63 1 64
```

The lookup command checks the pinned catalog and the previous catalog before evaluating a bounded rule. Multiple approvals for the same interface must agree. Missing tools return HOLD. Previously sampled count rules have a separate exact check on each input. A source checkout alone lacks the private run records and cannot reproduce the live run. No model or external services are needed for offline commands.
