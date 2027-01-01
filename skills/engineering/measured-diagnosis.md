# Diagnose a measured failure and verify the repair

Use the PCM exercise when comparing a single combined request with a separate diagnosis and implementation. Run from the extracted project directory. The general worker API and queue do not start the experiment.

## Prepare the evidence

Read the PCM brief, the original implementation, the suites and the positive control before executing them. The preview reruns the original and reference in local Python processes. Its observation is bound to the original source and public suite. The independent verifier in `evidence/packetizer/independent` uses a different runner. These procedures assume trusted local files.

```bash
python3 -B tools/diagnosis_trial.py preview
python3 -B tools/check_pcm_oracle.py
python3 -B -m unittest -v tests.test_diagnosis_trial
```

The second command tests eight synthetic defects in memory. The third command uses simulated provider replies. Neither makes inference requests.

## Lead

Restate the outcome, exact acceptance conditions, time, model budget, roles and exclusions. Resolve open questions, record the operator's exact affirmative answer and the current proposal ID. A changed proposal requires a new decision. Set WORK to a fresh experiment directory. Its run, blind and qa folders are separate. Keep the model response and source mapping away from the reviewer until verdicts are recorded.

Only after confirmation, supply the approved values and use the following commands. The provider is pinned to a local, cloud-disabled Ollama 0.40.26 service on 127.0.0.1:11434 with Qwen2.5-Coder 7B installed. Use the model manifest in the proposal. Start each arm with an unloaded service, stopping only your own local service between arms if needed. Keep a single operator for the run. An interrupted reservation cannot be retried.

```bash
python3 -B tools/diagnosis_trial.py lock "$WORK/run" --scope-id "$APPROVED_SCOPE_ID" --reply "$OWNER_REPLY"
python3 -B tools/diagnosis_trial.py generate "$WORK/run" control
python3 -B tools/diagnosis_trial.py generate "$WORK/run" measured
python3 -B tools/diagnosis_score.py blind "$WORK"
```

Use the same time and generated-token limits in both arms. The current control sees the old code and failing test names, then predicts both outputs, explains and rewrites once. The other engineer sees the result measured by the runner. Its first call diagnoses the failure and supplies a brief strategy. A fresh second chat gets the strategy, contract, public checks and observation. It receives the remaining output-token allowance and shares the first call's deadline. No private feedback, previous assistant messages or model-generated tests enter the new conversation.

## Independent verifier

Work on the neutral birch and maple directories. Never open the key or model receipts. Inspect each module for unsafe operations, side effects, excessive resource consumption, hard-coded fixtures, unsupported dependencies, input mutation, asymptotic cost and full compliance with the brief. Stop on unsafe source. An empty folder means no testable answer. Do not supply a replacement.

Record a JSON inspection under `$WORK/qa/LABEL.review.json` following the format of the independent positive review, with the actual UTC review time, exact reviewed SHA-256 bytes and notes. The decision to execute does not imply the source is correct. Only execute trusted reviewed proposals. For each available reviewed label, run the following.

```bash
python3 -I -B evidence/packetizer/independent/independent.py --repo . --code "$WORK/blind/$LABEL" --review "$WORK/qa/$LABEL.review.json" --out "$WORK/qa/$LABEL.json"
```

After both source reviews are complete, the lead may release the two explanations under the same neutral names.

```bash
python3 -B tools/diagnosis_score.py diagnoses "$WORK"
```

Read only the explanations in the resulting blind/diagnoses.json. Check the actual and expected values, explanation of the faulty operation, general repair strategy, all test outcomes and the submitted source. Record separate booleans for contract compliance and correct diagnosis. A correct public output alone is insufficient. Save a verdict for each testable candidate under `$WORK/qa/LABEL.verdict.json` with the following fields.

| Field | Meaning |
|---|---|
| reviewer | independent-verifier |
| label | Neutral name |
| utc | Time of the verdict after disclosure, including offset |
| source_digest | The source digest in the independently executed report |
| diagnosis_digest | Apply aura.engineering.digest to the corresponding object in explanations |
| contract | True only for full contract compliance including complexity |
| diagnosis | True only for a correct causal explanation and a suitable strategy |
| reason | The independent findings |

## Lead review and closure

Inspect the exact proposed sources before replay. The scoring stage checks the candidate bytes, neutral handoff, review order, frozen inputs, diagnostic statements and all case outcomes. It executes reviewed code locally. A mismatch stops scoring. A complete pass permits owner review. Missing proposals remain untested.

```bash
python3 -B tools/diagnosis_trial.py inspect "$WORK/run"
python3 -B tools/diagnosis_score.py measure "$WORK" --trusted-code
python3 -B tools/diagnosis_score.py replay "$WORK" --trusted-code
```

Separate correctness, valid stream behaviour, errors, time, token usage and diagnostic accuracy in reporting. Report the change in prompt count. Comparing two workflows on the same task cannot attribute an effect to any one change or establish general capability.
