# TeamWright v0.5.7 · Verified handoffs and offline evaluation

## Engineering workflow

This pilot uses a trusted Linux host with Python 3.11+ and libseccomp. Inspect ordinary workforce proposals before executing them. Their ordinary project tests execute trusted Python. The numerical component evaluator runs its restricted language separately in isolated child processes.

Prepare a project with the workforce allocator as in the existing delegation workflow. After `allocate.prepare` set `spec['management']['verified_source'] = True` before presenting the design. The agreed scope must include local delegation. Exclude hosted routes. The setting is opt-in. The existing approval and first-claim rules still apply. See `tests/test_live_worker57.py` for a runnable, offline example.

On pickup the worker reads only verified direct predecessors under the active claim. The worker checks their submissions and receipts again, adds their sources as read-only context and records the original packet digest, the delivery ID and the augmented digest. The original outbox and permitted files stay unchanged. Removing the proof stops approval or export, while a cancelled or expired job can still settle. Supervision exposes the reference without the added source.

For the three-function exercise format, put a single-line comment at the start of the frozen private integration test. A project author can construct the line with the following trusted Python code.

```python
import json
from aura import cases56, mission57
case = cases56.CASES['mix']
line = mission57.MARKER + json.dumps(case, separators=(',', ':')) + '\n'
```

Append the normal integration tests. Each module must be named for its single function. The case lists two independent helpers and a consumer, one public example and five private rows per function. The consumer uses helper globals supplied by the test harness. Keep the oracle in the private project files. Ordinary unmarked tests keep their original behavior.

The join requires all ordinary suites, all public examples, the private component checks and a witness that both helper results affect a correct nonempty answer. An incomplete result blocks delivery. Supervision and export reconcile the saved grade with the frozen contract and candidate. Audit recomputes the independent grade. Use the existing trusted rerun option for the original test suites as well. One witness establishes behavior on the checked input only.

## Public correction and comparison

Self-repair runs in the bounded exercise session. A normal workforce ticket still has one proposal. No operator permission, untrusted test execution or extra queue retry is inferred from the comparison policy.

The collector runs the same six cases in four modes per provider. Solo answers all three contracts at once. Fixed uses three positional roles. Dynamic uses the allocator's declared skill mapping. Handoff uses the identical mapping with read-only, public-example-qualified sources supplied to the consumer. The last three modes require both helpers to pass their public checks before releasing the consumer. These roles share a model. There is no claim of distinct employees or independently certified skills. The role mapping is computed locally even when the selected inference provider is Gemini.

The first failed public stage may receive one correction. Feedback contains public examples, diagnostics and textual hints. Hidden rows are unavailable. A correction must increase the set of passing public checks without losing any. The original draft and raw reply remain intact. A consumer released only after correction gets no first-pass credit. A helper may pass a public example yet fail the hidden grading. The normal workforce has a stricter verified-source gate.

Each provider gets 24 serial trials. Within each difficulty pair the second case reverses order, balancing each pair of approaches three ways in each direction. Each trial gets the following limits.

| Resource | Ceiling |
| --- | --- |
| Input | 6,144 tokens, all requests combined |
| Generated | 2,048 tokens including thoughts. First pass 1,536 solo or 3 × 512 team. One 512-token correction |
| Requests | Four total. The solo workflow uses at most two. No clarifications or transport retries |
| Context | 4,096 tokens per request. UTF-8 byte estimate plus 128 framing tokens, reconciled on every reply |
| Time | 900 seconds including pacing and the public checks |
| Full provider leg | 84 calls at most. Stop all remaining trials on the first provider, meter, model or evaluator error |

A local context or allocation hold records a missed opportunity and consumes no call. A provider truncation is a metered nonanswer. Preserve blocked or unsupported work in the denominator. Grade first and final separately. A solve needs every public example and 15/15 private checks, with both dependencies used. The private pass count is a diagnostic. Consumer eligibility also requires the public prerequisites. Record calls, input, output, thinking, latency and cost separately. One small sample cannot establish general superiority. The solo correction must fit three functions in the same 512 tokens available for a specialist's one function.

## Prepare without inference

Run the protocol tests on a trusted Linux checkout. They exercise the worker, session and transport with local fixtures.

```sh
python3 -B -m unittest tests.test_live_worker57 tests.test_session57 tests.test_transport57 -v
```

A repeatable comparison needs a manifest that binds the module hashes, public and withheld case packs, execution order, model identities and resource limits. The verifier retains the withheld cases and expected results. Keep one preserved directory per trial. Prevent duplicate execution by recording the reservation before any request and checking it again during recovery.

## Interpreting the results

Include model loading, evaluation and pacing when reporting end-to-end time. Report those intervals separately when comparing model speed. Count cached prompt input and any reported thinking tokens. Estimate resource requirements before each trial and flag a mismatch in availability, pricing or provider identity. A planning estimate cannot certify the final charge.

A live study requires separate approval for its exact inputs, model, limits and destination. Keep credentials, activation records and raw replies outside the repository. An interrupted request may already have incurred a charge. Preserve the partial record and reconcile its status before allowing further work.

The verifier should compare the recorded manifest, start records, replies, resource totals and final checks against the original scope. Keep each provider's results separate until both trials close. A matching digest checks consistency within the supplied records. Confirm provider identity and billing independently.
