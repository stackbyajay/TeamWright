# Compare an engineer with and without guidance

Use this study to ask whether guidance helps on a specific contract under a fixed budget. Results from one assignment cannot establish a general model ranking. The DMA fixture becomes a regression case after its first use. Choose a fresh contract for a new unseen evaluation.

## Inputs

The public brief describes an ordered scatter-gather DMA planner. Its inputs are byte spans, a maximum descriptor length, ring capacity and the starting slot. Valid output must preserve byte order, coalesce adjacent spans, obey 4 KiB pages and transfer limits, wrap ring slots and identify the last chunk. The planner must reject invalid inputs before capacity checks. No physical board or device access is involved.

The tree under `tests/fixtures/dma44` contains a one-module mission, a starter, the public brief and examples, plus separate component and integration tests. The manager and engineers receive only the same public task. Only the guided engineer receives the manager’s response. The files under `private` are held out of prompts. Anyone with this checkout can read them.

## Equal budgets

| Resource | Solo engineer | Guided manager | Guided engineer |
|---|---:|---:|---:|
| Maximum generated tokens | 768 | 160 | 608 |
| Maximum request time | 600 s | 180 s | 420 s |
| Attempts | 1 | 1 | 1 |

Each arm has an additional 3,072-token ceiling covering **all prompts and completions**. Unspent output and time never move between roles. Prompt tokens are charged again when advice enters the guided engineer’s input. Before a call, the client uses the pinned Qwen chat template and a conservative byte bound, plus the full next output allocation. On return it checks the reported counts, model, response completeness and empty cache. Remaining budget can be unused. A timeout with no token receipt gives unknown usage.

A local Ollama server must run on loopback port 11434 with the pinned model installed and no resident models. The runner checks the version and manifest in `aura/paired_model.py`, sets a 4,096-token context, four threads, seed 44, temperature zero and unloads after each request. Server metadata reads do not generate text. Use the existing provider profiles for ordinary assignments. This controlled experiment deliberately pins one local model.

## Offline checks

From a trusted checkout on POSIX with Python 3.11 or later, use the following commands. Preview reads the contract. The automated tests simulate requests on isolated examples. They never use the model service.

```sh
python3 -I -B tools/compare44.py preview
python3 -B -m unittest tests.test_paired_budget tests.test_paired_model tests.test_comparison44
```

## Authorised live study

Use a new directory for RUN. Use the default project for a regression exercise or put `--project PROJECT` before each subcommand for a new one-module exercise with task ID `a`. The host and fixtures must be trusted. The study records one attempt per role. It never executes a generated response during generation.

1. Review the complete `preview` output with the owner. Resolve any correction, preview again and request a new explicit yes. A decision to pause issues no tickets. Check that the starter and test sources are safe before locking because the lock runs baseline tests.
2. Only after confirmation, use `python3 -I -B tools/compare44.py lock RUN --scope-id SCOPE_ID --reply yes --trusted-fixture`. The stored record binds the public and grading inputs. Keep the original approval, lock and all reservations.
3. Use `python3 -I -B tools/compare44.py generate RUN solo --live-local` once. After it closes, use `python3 -I -B tools/compare44.py generate RUN guided --live-local` once. Never retry a missing response. A closed failure is a result. An interrupted reservation without a sealed outcome requires investigation.
4. After both attempts close, use `python3 -I -B tools/compare44.py inspect RUN`. Give the independent verifier only the public task and the anonymised JSON files under `RUN/inspection`. Keep raw calls, labels and timing away from that review. Record the verifier’s decision for each file using `python3 -I -B tools/compare44.py review RUN LABEL SUBJECT allow --rationale "reviewer's assessment"`. Use `refuse` for unsuitable code. SUBJECT is the exact digest printed by inspection.
5. Once the verifier has inspected every available submission and the host operator approves executing allowed code, run `python3 -I -B tools/compare44.py grade RUN --trusted-code`. This runs the exact reviewed files. It also works as a local replay against a complete retained record. Replaying does not contact a model.

## Reading the result

Every inventoried test must pass. After inspection, all three suites are measured even when an earlier assertion fails. This gives useful diagnostic evidence without granting partial credit toward acceptance. An ungraded submission, unverified costs, missing tests or a refusal produces `INCONCLUSIVE`. Two correct implementations produce `BOTH_PASS`. Two complete failures produce `NEITHER_PASS`. A single complete pass wins only if the other attempt was also fully graded.

A local file digest detects accidental changes when other evidence is intact. It cannot authenticate a reviewer or a hostile host. The isolated Python runner uses temporary directories, a restricted environment and timeouts. It is suitable only for code already reviewed for execution. No stage authorises a merge, publication or deployment.
