# v0.7.2 · Compare feedback and preserve verified tools

A local worker receives one failed expression and six labeled observations. Both variants share the first three failures. One sees three more failures, the other three behaviors to preserve. Balanced refers to prior correctness, not equal numbers of true and false labels. A frozen, independent evaluator produces both teaching sets. The worker sees no private grading examples or reference formula.

The three fresh problems use bounded integer arithmetic. They concern aligned memory bursts, ties-to-even rounding and signed saturation. The historical problem uses the exact rejected coverage answer from v0.7.1. Each pair uses separate fresh conversations, one 512-token response per worker, a context of 4,096 tokens and 300 seconds per request. The order alternates. The native SQLite queue isolates unrelated failures and allows no retries.

## Accepting a correction

The evaluator measures every case before and after a proposed change. It records new passes, lost passes, retained passes and remaining errors. A single lost pass blocks admission even if the new score is higher. Incomplete or invalid outputs also stay out. A candidate must pass both the independent checks and the queue's suites and integration. Prompts and answers stay in separate records. Only restricted expressions can enter the trusted local test harness.

## Persistent diagnostic tools

The catalog attaches domain, parameter names, source, version, contract and verification identity to each successful tool. Loading replays the independent checks, binds live proposals to their worker tickets and compares the reconstructed catalog with the saved one. Missing tools and disagreement cause a hold. The count contract is sampled, so that domain also requires an exact per-use invariant. The catalog is designed for a trusted local evidence bundle.

From the TeamWright folder of the complete bundle, use these offline commands.

```bash
python3 -B -m tools.catalog72 ../evidence
python3 -B -m tools.catalog72 ../evidence --lookup clock 21 7 1 24
python3 -B -m tools.editor72 ../evidence ../supplement --lookup burst 31 2 8
```

The last command revalidates the extended catalog. It includes separately labeled deterministic repairs from a follow-up experiment. That experiment uses all nine public rows for a task to select at most one local expression edit before independent evaluation. It never asks the model to retry and contributes no points to the matched trial. The search cannot represent arbitrary repairs.

## Replay and tests

Run `python3 -B -m unittest tests.test_repair72` in a trusted source checkout for self-contained controls. Run `bash replay.sh` at the top of the complete evidence bundle for the recorded trial, two reviews, diagnostic reload and supplementary checks. Model weights and online services are unnecessary for replay.
