# Dynamic selection of PCM diagnostic tools

The offline selector takes a recording's period width, the first clipping offset within each period and the program's measured outputs. It has no access to the required output, the original faulty source or a cause label. The existing first-clip and period helpers were independently tested before this experiment.

## Try a diagnosis

Create a file named trace.json with these measurements.

```json
{"width":4,"hits":[-1,0,2,0],"actual":[-1,8,18,24]}
```

Run the following from the source directory.

```sh
python3 -B -m tools.diagnose69 trace.json
```

The observed output on the second period is 8. Its starting position is 4 and the local hit is 0. Only a doubled period start explains the complete trace within the supported family.

Use `--more second.json` to make an additional measurement available. The selector reads it only if the first recording is inconclusive. The optional `--budget` bounds the number of comparison, measurement and synthesis operations to a maximum of four. A comparison considers the existing catalog and checks whether another permitted arithmetic program could fit the same observations. This matters when several explanations coincide on a short input.

## What TeamWright can create

A tool is a typed arithmetic rule predicting a faulty position from the period start, local hit and a constant. The three integer weights each range from −3 to 3. The clean-period marker is always −1. The search considers 343 possible programs. The tool builder runs locally without a model or arbitrary generated Python. This family does not cover conditional bugs, time-dependent behavior or failures in the helpers themselves.

| Result | What the caller should do |
|---|---|
| MATCH | Check the selected rule on separate evidence before permitting a repair. |
| NO_FAILURE | Obtain an input that actually fails. |
| AMBIGUOUS | Request a measurement that distinguishes competing explanations. |
| UNKNOWN | Review the assumptions or expand the supported diagnostic family. |
| LIMIT | Report the consumed steps and leave the case unresolved. |
| PROPOSED | Send the proposal for independent review. It cannot enter the catalog by itself. |

The independent reviewer supplies measurements from another width with a clean period, a valid hit at zero and sufficient information to identify all three weights. A separate implementation derives the unique weights algebraically, then verifies each measured output. Training and challenge observations accompany every receipt. The reviewer also checks further withheld recordings. Only a catalog pinned by a separate approval can be loaded. A name or a digest supplied by the proposing worker cannot establish independent review. The caller must protect the approval source.

Use `--library path/to/approved.json --trusted DIGEST` with a separately approved catalog. For the published experiment, the approval is embedded in aura/catalog69.py. Replay the six training cases, load the reviewed library and check it against six distinct recordings with this command.

```sh
python3 -B -m tools.diagnose69 --replay ../evidence
```

## Paired repair experiment

Two different failures use the prior arithmetic fault family. Each diagnosis must match both recordings and an independent certificate before dispatch. The four repair requests use local Ollama Qwen2.5-Coder 7B. On the first assignment the constrained edit runs first. On the second, the complete rewrite runs first. The visible facts and supplied correction are shared. The output scopes differ. Only a matching expression can enter the deterministic patch slot. Rewriting produces an entire new function for separate inspection. These two exercises reuse an established interface, so neither tests a new domain.

The collector has no automatic launch. The documented commands run offline.

```sh
python3 -B -m unittest tests.test_diagnostics69
python3 -B -m tools.judge69 ../evidence
```

A project gate pass still requires confirmation by the independent verifier and reviewers before an experiment can credit the repair. Local evidence and approval hashes establish consistency with the inspected run. They are not proof of identity or general reliability.
