# Model capability registry

A lead can consult the registry during scoping to see what a specific model configuration has actually demonstrated. A result never authorises an assignment. The workforce, current exam, reviewed skill evidence and scope agreement still control dispatch.

## Build a local history

Start in the project root on Linux with Python 3.11+ and libseccomp. Set the first path to the extracted 0.5.1 **benchmark** archive and use a dedicated database outside the source tree. The coding command reruns the existing restricted grader against the supplied answers. Only use inspected archives on a trusted host. All three commands run offline.

```sh
archive=/path/to/extracted-benchmark
registry="$HOME/teamwright-capabilities.sqlite"
python3 -B -m aura.registry coding "$registry" "$archive/evidence/coding" --dataset vendor
python3 -B -m aura.registry transfer "$registry" "$archive/evidence/lark"
python3 -B -m aura.registry show "$registry"
```

Each import verifies the original locked run before beginning a short SQLite write transaction. The registry reports ADDED once. A repeat, including another copy of the same records, returns UNCHANGED. An inconsistent saved score, a conflicting replay of an existing record or a missing original receipt blocks the import. Keep the full evidence archive for independent grading. The database contains compact observations without prompts, responses, provider endpoints or key names.

## Reading the results

| Field | Interpretation |
|---|---|
| configuration | Exact provider profile and model metadata fingerprint. The model name, model digest, quantisation, Ollama version and thread count remain visible. |
| lock and record | Plan identity and observed calls or rows. Different samples and configurations stay separate. The registry reports runs in insertion order, which may differ from execution order. |
| completion_rate | Returned coding responses divided by attempted tasks. Blocked tasks stay separate. A returned answer can still fail. |
| verified_share | Passing programs divided by all planned tasks. If nothing was graded the value is unknown. Check graded, failed, ungraded and blocked before interpreting it. |
| median_response_seconds | Median latency of returned coding answers. The transfer trial reports individual step durations. |
| tokens_per_second | Output tokens divided by generation time where available. The induction receipt has no generation counter. |
| solved_per_minute | Verified programs per minute of the recorded task window. The full coding window excludes induction and offline grading. Subsets use summed task durations. |
| cost | The local experiments allowed no paid calls. Billing and host cost are unknown and stay null. |
| guidance | At most a supervised trial at the demonstrated scope. HOLD means withhold the corresponding recommendation. No test here establishes readiness for complex modules or unsupervised work. |

The coding sample covers isolated Python functions. Even one solved function supports considering another supervised function trial with independent tests. This is a ceiling on scope, not a minimum reliability threshold. Read each suite separately. The five MBPP items are calibration questions. The combined 22 verified programs from 25 attempts include two ungraded tasks in the denominator.

The source and recipient of a handoff get separate observations. A recipient must recognise missing context before the handoff, recall the facts afterwards and apply them correctly. In the original trial the recipient failed the control and the worked example. Its successful recall does not qualify it. A correct numerical guess in the control still fails the required abstention test.

## Limits

This version consumes only the local 0.5.1 coding and transfer protocols. It cannot authenticate the original operator, detect an entirely rewritten history or identify a physical machine from a loopback endpoint. Keep records from distinct hosts or simulations in separate databases. The receipt checks detect inconsistent inputs on a cooperating host. For a coding trend, use the [existing comparison command](benchmark-0.5.1.md) on two distinct, fully graded records with the same plan. The current incomplete sample cannot support a trend claim.

## Local diagnostic results

A v0.8.11 qualification replay can record diagnostic observations with `aura.qualification.record_panel`. Use this only after independently checking the source receipts, answers, deadlines and case grades. Keep each model, quantization, thread count, thinking mode and token budget in its own profile. The registry separates completed calls from correct diagnoses. Timeouts remain in the attempted count. The observations stay advisory with HOLD guidance. Replaying the same sealed panel adds no duplicate record. Keep the evidence bundle for grade reconstruction and do not aggregate overlapping panels as distinct trials.
