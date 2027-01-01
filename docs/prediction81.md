# PCM16 prediction before repair

The experimental WAV path accepts one claim and one submitted proposal per engineering task. A worker may produce one new draft after a measured public contradiction. A timeout, invalid transport or independent failure terminates the task. Other available work can continue.

## Evidence

The worker receives the original faulty function and the independently accepted helper sources. Channel 0 reports [2] instead of [1]. Channel 1's observed positions are withheld. The worker must predict the two complete faulty rows, identify the mechanism and first mismatch, and compute the correct frame on a separate probe. The comparison evaluates both the proposed cause and the predicted positions.

For a channel swap, channel 0 would report 0 at its first event. The scanner actually reports 2. This is the counterexample a corrective draft receives. The earlier WAV example was public in v0.8.0. This test checks consistency and recovery on a known project. It cannot establish generalization to new assignments.

The original five fields remain the sole contents of diagnosis.py. The complete prediction stays in the reviewed JSON sidecar. The separate verifier checks that sidecar, the original commitment, and the proposed files. The queue checks both the accepted files and the independent evidence again at pickup and audit.

## Reproduction

The full evidence package includes a runner and an independent verification program. In the extracted package use Bash and Python 3.12 on a trusted Linux system.

```bash
bash replay.sh
python3 -IBS work/run.py --test
```

From a source-only checkout the core unit tests are also available.

```bash
python3 -B -m unittest tests.test_predict81 tests.test_pcm_trace80
```

The rehearsal uses a custom offline fixture with known answers and two deliberate first-draft mistakes. It rejects HTTP. The optional live path uses a separate approved local model profile. The planner reserves eight engineering requests and 4,096 generated tokens plus one onboarding request outside the task graph. Each engineering request allows 300 seconds and 512 output tokens. The onboarding cap is 120 seconds. Receipts retain every turn. The legacy usage fields describe the final response alone.

The public Python evaluator runs restricted examples before independent inspection. Other trusted tests follow source inspection. Use trusted inputs and an isolated host. These checks do not provide a general sandbox. The numeric diagnosis schema does not express a missing event. The experiment covers the existing PCM16 fault only.
