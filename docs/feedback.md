# Run one bounded engineering repair

## What the engineer sees

The engineer receives a single Python contract, the starter and four public assertions. The task is to reconstruct high pulses on four digital channels from time-ordered edges with a wrapping 8-bit clock. All input channels share one clock. The [contract](../tests/fixtures/pulse45/brief_pulses.md) defines valid data and output ordering.

One lead coordinates one engineer, one independent verifier and two adversarial reviews. The engineer and the verifier have separate roles. The engineer uses a host-managed test tool. A human or independent agent inspects each source before the host runs it. The model never receives shell access, private cases, verifier rationale or the trusted solution.

| Request | Maximum generated tokens | Maximum request time | When allowed |
|---|---:|---:|---|
| Draft | 352 | 280 seconds | Explicit owner confirmation, frozen inputs and an empty reservation |
| Diagnosis and corrected code | 416 | 320 seconds | Reviewed draft, repeatable public failure and room for a second prompt |
| Total | 768 | 600 seconds | 3,072 tokens including every prompt and reply |

One approved run uses the local Ollama 0.40.26 Qwen2.5-Coder 7B manifest, seed 44, temperature zero and four CPU threads. Time includes model loading. Separate test and review time is recorded outside this ceiling. Unused output and time do not transfer between calls. The tool bounds the next prompt by UTF-8 bytes. To fit, it may supply a shorter list of failing examples and lower the repair output cap. It retains the whole draft and at least one failure or stops. Exact counts come from completed cold requests. If a receipt is missing, complete cost is unknown.

## Validate without inference

Use Python 3.11 or newer on POSIX from the source directory. Run these offline commands only on a trusted checkout.

```sh
python3 -I -B tools/feedback45.py preview
python3 -B -m unittest tests.test_feedback45
python3 -I -B tools/check_pulse45.py
```

The tests use a toy counter with simulated responses. The control script evaluates an independently written reference and twelve intentional defects. Neither command runs a coding model. The examples assume simple, self-contained unittest methods. A new task must use one independent Python module with task ID a, one public suite, one hidden suite and one integration suite. Supply `--project PATH` before each subcommand for a different project.

## Supervised live procedure

The operator uses a new run directory and keeps all receipts private. Resolve corrections and obtain a new explicit agreement whenever the proposed requirements change. A preview alone authorises nothing. Only the lock command runs the trusted starter to establish test inventories. The model never sees those private inventories. The following examples use RUN, SCOPE and SUBJECT as placeholders.

1. Review the complete plan and trusted fixtures. After the owner explicitly confirms the latest plan, run `python3 -I -B tools/feedback45.py lock RUN --scope-id SCOPE --reply yes --trusted-fixture`.
2. On a host with the pinned local service, run `python3 -I -B tools/feedback45.py generate RUN draft --live-local` once. A missing receipt after reservation means investigation is required. Never resend a consumed attempt.
3. Hand the independent verifier only the public task and output of `python3 -I -B tools/feedback45.py inspect RUN`. Record the verdict on the exact digest using `python3 -I -B tools/feedback45.py review RUN draft SUBJECT allow --rationale "inspection finding"`. Use `refuse` if unsuitable. A refusal blocks execution.
4. For approved code run `python3 -I -B tools/feedback45.py public RUN draft --trusted-code`. The workflow runs the actual public suite. A candidate exception with a complete test inventory can supply feedback. A missing inventory or broken runner cannot.
5. Only on a returned GENERATE action for repair repeat steps 2 through 4 with the stage `repair` in place of `draft`. The prompt uses the observed assertion or exception, without manual intervention. A changed public observation, altered scope or different request stops dispatch. No second repair is possible.
6. At CLOSE run `python3 -I -B tools/feedback45.py close RUN`. The independent verifier uses `python3 -I -B tools/feedback45.py grade RUN --trusted-code`. The command returns zero for a full pass, one for a recorded failure or inconclusive outcome and two for a blocked operation. A retained record can be regraded offline with the same command after inspection.

## Reading a result

A correct draft needs no repair. A passing public rerun alone cannot establish acceptance. Only a fully measured, independently tested final candidate can pass. The sealed history preserves failures even if a later version passes. Missing or unusable output is inconclusive. The explanation is recorded separately and needs independent assessment. A weak explanation does not suppress testing of a valid change. Tests count once per method, including all contained cases. Compare restored methods against regressions rather than treating the total alone as proof.

Keep the prior DMA result intact. A different fresh task cannot establish a causal improvement over that benchmark. No result authorises publishing, merging or deployment.
