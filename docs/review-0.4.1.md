# Parallel orchestration review · 0.4.1

27 December 2026 · Local, offline qualification · By Ajay Kumar Nandam (@stackbyajay), assisted by OpenAI.

**Decision.** The reviewed build is ready for local use with trusted offline workers. Publication, deployment and live model qualification are separate decisions.

## What was tested

The [build summary](../tests/fixtures/summary/design.json) requires an engineer to count successful build records, another to validate a target, and a final job to combine the results. Delaying the first two workers at a barrier gave a direct test of actual overlap. An independent evaluator used fresh CLI processes, read the event history, checked the exact reviewed fixture and compared each submitted source against a fixed reference. Two reviewers separately challenged the implementation and rechecked their findings.

| Evidence | Result |
|---|---|
| Full TeamWright regression from clean sources | 360 passed, including 17 pool and 12 progress tests |
| Independent offline CLI exercise | Two worker processes overlapped. Three distinct pickups and one integration led to owner review. All eight replay tests passed. |
| SIGKILL during both calls | Re-entry found two pickups. Neither repeated. C had zero attempts at recovery. Both recovered proposals passed inspection and verification. C then ran once. One integration and eight replay tests passed. |
| Cancellation during both calls | Two adapter starts. Late submission rejected. Export refused. |
| Three racing coordinators | Three additional trials, two failed requests and one malformed proposal. In each trial one coordinator reported the failure, the other task remained inspectable and restart spent no additional request. |
| Offline demo and existing assignments | The fresh 17-check PCM demo passed. Five saved assignments replayed with 17, 36, 34, 34 and 18 test methods. Heat flow and native PCM checks passed. |
| Distribution | Offline wheel installed in a clean virtual environment. PCM demo and trusted replay passed. The parallel proof passed from the installed wheel outside the source checkout. |

The [qualification record](qualification/0.4.1/checks.json) identifies the tested source files and suite results. The [recorded CLI result](qualification/0.4.1/parallel.json) includes process IDs and start and finish times relative to the first worker, in nanoseconds. Process IDs, elapsed intervals and pickup order vary. The deciding checks are event order, positive overlap, distinct worker identities, the exact call count, independent acceptance and rejection of stale results.

## Findings and corrections

Each case below was reproduced before the corresponding fix. Tests run in [the worker suite](../tests/test_pool.py) and [the follow-up suite](../tests/test_progress.py). The timeout classification defect was found during implementation.

| Review | Reproduction and risk | Change and regression |
|---|---|---|
| Engineering | A slow custom adapter raised a generic request error. Operators could misdiagnose a timeout. | Preserve timeout classification through the adapter boundary. Check receipt status, one pickup and no late proposal. |
| 1 | An adapter caught its alarm and returned late. The local worker accepted the result. | Apply a monotonic elapsed-time check before publication. The late-return test requires a timeout and a spent attempt. |
| 1 | Adapter writes through native output descriptors polluted CLI JSON. | Redirect both descriptors in disposable children. The noisy adapter test parses the CLI result and checks both streams. |
| 1 | A rival pickup appeared interrupted. A proposal submitted before its sibling finished appeared stale. | Use the queue and committed pickup, preserve accepted transitions and test simultaneous consumers and early submission. |
| 1 | A conflicting packet could hide a healthy sibling. A missing packet and an impossible dependency were ambiguous. | Show task-specific issues, restore an absent packet under the original ticket and propagate a failed predecessor without starting its descendant. |
| 2 | The first consumer failed before a late rival arrived. Multiple invocations claimed the same provider failure in their reports. | Record successful pickup inside each child and check the durable pickup history. A deterministic test pauses launch until the competing request has failed. |
| 2 | A reviewer requested changes while the other worker ran. The first handoff appeared stale. | Reconcile the original ticket with its recorded review. Report the blocked task. |
| 2 | Reformatting an outbox packet produced contradictory inspection and submission decisions. | Compare the original packet bytes at pickup, inspection and submission. The altered packet test rejects the handoff. |
| 2 | A manual worker could take another task's provider label, occupying that task's identity. | Reserve all assigned provider labels case-insensitively. Retain the exact label for each generated worker. |

## Repeat the checks

From the trusted checkout with Python 3.11 or later, Make and a C17 toolchain, run the following commands. The proof uses the Python standard library. The native checks use GCC and sanitizers.

```sh
python3 -B -m unittest discover -v
python3 -I -B tools/check_parallel.py
make audit capture lab native
```

## Qualification limits

The samples use simulated approval and inspected local fixtures. No inference, model quality comparison, provider throughput measurement, paid call, VPS test, deployment or merge was performed. A worker killed after pickup cannot safely be assumed to have made zero requests. Its attempt stays reserved until expiry. A lost coordinator can recover surviving workers' results with the same intact local storage. Host or database loss and cross-host recovery are outside this result. An accepted submission requires an independent reviewer label, which is a local role check. Never run untrusted input based solely on that label.

See the [operator guide](parallel.md) for decisions at each stop and the [architecture](../ARCHITECTURE.md) for the diagram and legend.
