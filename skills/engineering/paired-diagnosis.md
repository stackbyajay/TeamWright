# Compare ordinary and trace-assisted debugging

The local 0.3.7 study uses one lead, one Qwen2.5-Coder 7B engineer and a separate verifier. Two adversarial reviews examine the experiment driver. This is a trusted offline benchmark, with a separate live inference path. Keep the owner’s approval tied to one campaign. The prior reply never authorizes extra model calls.

## Lead

- Reiterate the requested outcome, budget, estimated time, staffing, dependencies and exclusions. Resolve open questions and record explicit confirmation before running the model.
- Freeze both repair tasks and a separate transfer assignment before the first model request. Validate every starter and approved reference with both test runners. Check identities, counts, observed failure and exact input hashes.
- Offer two attempts per arm and assignment. Each attempt has a single 1,024-output-token allowance and one 900-second deadline, including the review interval before writing. Diagnosis may consume up to 256 tokens. Never transfer unused time or tokens. Stop an arm on its first qualified implementation.
- Compare ordinary then traced on PCM and reverse that order on framing. Seal their decisions before processing the held-out assignment. Use the same frozen settings for both arms of the held-out task. Do not adapt the instructions or reveal the answers between tasks.
- Track qualified assignments as the primary outcome. Count matching values, accepted diagnoses, candidate checks and tokens separately. Warm weights and shared prefix caching affect timings. Record actual input and output tokens and the number of requests. Do not infer a speed advantage from the total alone.

## Engineer

- Every diagnosis starts with the contract, public tests, line-numbered inspected starter and one measured failure. The trace-assisted variant also receives line transitions and local values that changed on that execution. A changed value is attributed to the preceding line.
- Identify the exact operation responsible for the first wrong state. Explain its effect on this input and describe the corrected transition. Copying the supplied output only establishes accurate transcription.
- On a second attempt, reconsider the public example. A prior code proposal from that arm may be visible to the diagnosis stage. Do not ask for private tests, verifier explanations or the other arm's answers.
- Only a matching observation and independently approved cause permit writing. The separate implementation request receives public information and the engineer's short strategy. Account for invalid inputs, boundary cases, preserved data and total algorithmic cost.

## Independent verifier

Read only the neutrally named packet in the assigned review folder. The reviewer sees no arm identifier or treatment prompt. The model might quote trace details, so treat this as label masking, not a guarantee that the reviewer cannot guess the variant.

1. Independently check mechanism, effect and correction. A mechanism identifies the faulty operation unambiguously. Effect explains why it causes the observed failure on this input. Correction states the intended transition at that point. Each gets a Boolean. Require all three for cause_verified. Match the supplied subject, use an aware timestamp and record the rationale in cause.review.json. Mark the packet ready only once the record is complete.
2. For a proposed module confirm its byte hash. Inspect the full source before execution. Score correctness, safety to run and the contract-specific complexity requirement in source.review.json. Never edit the response. Only for inspected, trusted code run the independent harness against those exact bytes and save independent.json. Mark ready last.
3. Compare each method across the independent and standard harnesses. Inventory, timing or provenance discrepancies block evaluation. Distinguish an absent submission from zero tests passed. Never approve publication on the model's behalf.

## Reproduce the closed study

From the source tree, inspect the archived controls and candidate sources first. Procedures assume a trusted local checkout. No model service is required for replay.

```bash
python3 -B tools/trace_study.py replay evidence/trace-study/trial --trusted-code
python3 -B tools/trace_results.py evidence/trace-study/trial --trusted-code > /tmp/aura-trace-results.json
python3 -B -m unittest -v tests.test_trace_study tests.test_trace_adversarial
```

The public trace stores Python line events. Exact event order may depend on Python version. Reproduce with the recorded interpreter when possible. If an archived receipt is missing or the trace changes, investigate before resuming. Do not recreate a reservation or infer a passing result.
