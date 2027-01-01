# Diagnosis before repair

This pilot asks whether a model can explain a specific failure accurately enough to earn a repair attempt. Count complete recoveries out of all three projects. Also record diagnoses, repair attempts, regressions and which individual checks changed. When no repairs were attempted, the conditional success rate is undefined.

## Design

* The contracts cover PCM buffering, a cooling relay and a rotary position meter. Each project is one Python function with state. Each has six public examples and eighteen private checks. The three original functions were generated once by local Qwen2.5-Coder 3B and failed without edits. Draft generation is a shared setup cost.
* The verifier executes each draft on the first public input. It confirms the first unequal pair and its index. Independently reviewed cause options and line numbers complete the answer key. All three first discrepancies happen at index zero. One source line is allowed for the FIFO and two alternatives each for relay and meter.
* The public exchange packet contains the specification, source, probe input, four possible causes and commitments to accepted diagnoses. The model sees the question only. Keep the packet within the trusted operator group. Commitments to short answers do not conceal them from a determined reader. Keep private tests, judge code and all competing answers off the execution host.
* A diagnosis must supply five exact fields in JSON. A wrong answer or a length cutoff consumes the attempt and keeps the original function. Only a matching answer permits one whole-function correction. The request links to the stored gate. An operational error stops collection. Never reuse a stopped collection or substitute a different endpoint.
* The private judge rejects a candidate that loses a passing check, has an invalid shape or misses even one check. Only a complete 24/24 result can replace a failing source in the study. The independent replay also checks supplemental cases outside the official denominator.

## Equal allowances

| Stage per project | Input ceiling | Output ceiling | Request deadline |
| --- | ---: | ---: | ---: |
| Diagnosis | 3,072 | 256 | 300 s |
| One conditional repair | 3,072 | 512 | 600 s |

The maxima across all three projects per model are six calls, 18,432 input and 2,304 generated tokens, and 45 minutes of request time. There are no retries or transfers between stages. Actual usage depends on tokenization and acceptance. The total excludes setup, inter-request pauses, offline verification and review. Ollama uses the two pinned Q4_K_M models locally at temperature zero and seed 61. The the operator plan uses Gemini 3.5 Flash Lite Standard, minimal thinking and at least 11 seconds between starts. Thought tokens count against output. Different tokenizers and generation settings limit exact provider equivalence.

## Offline verification

Use the private evidence archive on Linux with CPython 3.11+ and libseccomp. From the extracted root, run `bash verify-local.sh`. It replays recorded requests and checks grading without contacting providers. Run `python3 -B -m unittest discover` in the TeamWright source directory to exercise regression tests. The restricted Python runner is intended for controlled exercises on a disposable host.

The private evidence, external receipt digests and separate reports are part of the experiment record. Local digests check consistency given trusted records. They cannot establish independent proof of provider identity or billing. Every new study requires a separate frozen packet and new evaluation data. An offline plan grants no authority to spend. Only the operator may execute the paid part after the owner approves the amount and the operator confirms the destination, current rates and remaining quota. Never send credentials with the evidence.

## Interpretation

Both local models selected the right cause twice. Neither supplied the first wrong index with both correct values on any project. Neither made a repair request. These outcomes test the diagnosis gate. They provide no estimate of the models’ ability to implement a fix after a correct diagnosis. The small sample, shared draft author and concentration at index zero also limit generalization. Keep earlier paid results separate.
