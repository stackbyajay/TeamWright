# v0.8.3 · Verified hybrid WAV repair

The local PCM16 task graph contains two model helpers, one deterministic investigation and one model repair. The user approves the known project separately from delivery. Routing retains the original single local employee for ownership, resource admission and permission. Diagnosis runs locally with no provider request. Its receipt uses provider tool, no model, no turns and zero tokens. Retrospective reports distinguish tool work from provider work and the mixed mission earns no unaided AI diagnosis credit.

The planner reserves at most two requests each for channel extraction, signed endpoint detection and scanner repair. Onboarding consumes one more call. The effective limit is seven, within the nine-call authorization. A correction requires a public failure. No retry follows a failed independent check.

## Investigation

The local tool compares exact ordered rows under seven hypotheses. They cover frame indices, sample offsets, a fixed stereo stride, byte offsets, reversing the channel order, and two interpretations of skipping the first frame. If the original output matches the required frame indices there is no failure. Unknown or ambiguous results cannot pass.

For each alternative input shape, group the remaining hypotheses by identical predicted output. Choose the width whose largest group is smallest. Break ties by smaller width. Require a strict improvement. The known stereo task allows one extra measurement on the same six PCM words. Width six is evaluated before width three so the first permitted option need not win. Only the selected experiment is executed during investigation.

Both traces must match the frozen scanner and the exact approved helper bytes. A separate verifier reconstructs the choice, reruns both measurements and checks a held-out five-channel case. It repeats the proof before allowing the diagnostic submission. A checked explanation and all three submitted files pass to the repair worker. No hidden input, reference implementation or coordinator solution is supplied.

Only the sample-offset diagnosis has a repair contract for this known assignment. Other outcomes stop the task. Distinguishing among the declared hypotheses does not establish correctness for arbitrary defects. The worker has a prepared graph and existing WAV reader. Independent checks exercise functional behavior, regression preservation and the influence of each helper. They cannot prove whether the model relied on the explanation internally.

## Reproduction

Use a trusted Linux workspace. The evidence archive contains the independent verification and two separate reviews. The offline release replay does not make model calls. Keep the trace inputs, generated source and credentials separate. The isolated measurement child is for inspected Python only.

Run the source tests with Python 3.12.

```sh
python3 -B -m unittest tests.test_investigate83 tests.test_trace82 tests.test_predict81
```
