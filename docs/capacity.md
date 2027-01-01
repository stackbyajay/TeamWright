# Planning and supervising a capacity-checked run

TeamWright 0.4.8 · [Architecture and legends](../ARCHITECTURE.md) · [Lead checklist](../skills/orchestration/capacity.md) · [Results](review-0.4.8.md)

## Five-minute offline walkthrough

Run these commands from the extracted project directory. Python 3.11 or newer on POSIX is required. No provider or key is used.

```sh
python3 -B -m aura design docs/capacity/vibration.json
python3 -I -B tools/check_capacity48.py
python3 -B -m unittest tests.test_capacity48 tests.test_recovery48 tests.test_measure48
```

The first result is intentionally `NEEDS_REVISION`. Inspect `recommendation.capacity.tasks.a.comparisons.local_coder` to see the time calculation. The other three tasks appear under `b`, `c` and `d`. The simulator uses a separate PCM example. It creates a failed mission and a second, separately confirmed fixture mission, inspects exact proposals and replays the successful export. Its disposable work directory is removed at the end.

## Define the workload

Use the [example policy](capacity/vibration.json) as a structure. Add the optional top-level `capacity` object to a design with [routing](supervision.md). Old designs can still be replayed without timing observations. Their existing routing rules apply and no capacity forecast is implied.

| Input | Meaning |
|---|---|
| `max_parallel_calls` | Whole number 1–4. Upper bound on the active assignments of this mission, also limited by staffing and the owner's requested cap. |
| `reserve_ms` | Nonnegative whole milliseconds for transport, response handling or observed variability. The example uses 10,000 ms as a planning allowance. |
| `demand` | One entry for each module. Estimate prompt tokens including context, starter, contracts and public checks. Estimate output tokens for the entire structured response. Both counts must be positive integers. |
| `profiles` | Records keyed by names in `routing.profiles`. A missing record excludes that profile from a capacity-checked assignment. |

Each capacity record needs the profile fingerprint, source, startup time, two throughput rates and effective time and output limits. Use `aura route-profile --config FILE --profile NAME --trial-skill SKILL` to obtain a descriptor without exposing settings. Match the actual profile. An endpoint, timeout or model change requires a new descriptor and a new review. A profile digest cannot prove which physical host or model weights will serve a later request.

| Field | Example | Interpretation |
|---|---|---|
| `source` | `estimate` | Use this for assumptions. Use `observed` for imported timings and `fixture` for custom test adapters. Keep simulated and live plans separate. |
| `startup_ms` | 67130 | 67.13 s charged on every call in this scenario. |
| `prompt_milli_tps` | 5800 | 5.80 prompt tokens/s. |
| `output_milli_tps` | 270 | 0.27 generated tokens/s. |
| `timeout_seconds` | 600 | Whole seconds. Worker uses the tighter of this record and the mission limit. |
| `max_output_tokens` | 512 | Effective profile ceiling before applying the mission limit. |

Use positive integers for rates and ceilings, and a nonnegative integer for startup. Observations also carry the evidence digest and an `observation_id` covering the imported values. These detect accidental changes. The operator is responsible for the source and matching runtime. If copying an observation to explore a different speed, label it `estimate` and remove the evidence and observation ID. An estimated speed never grants a skill.

To reproduce the supplied observation, use the private archive, with its original 0.4.7 evidence included. From the internal source directory run the following command.

```sh
python3 -I -B tools/measure_capacity48.py ../Evidence/v047 --profile local_coder
```

This importer recognises the archived 0.4.7 Ollama study only. It uses the highest recorded launch time and slowest request-wide rates from the archived study files. The original server excerpts are retained. The full daemon logs are unavailable. For another host, supply a conservative estimate based on that host's measurements. Never paste API keys into a design.

## Understand the decision

For each eligible profile, divide each estimated token count by its corresponding tokens per second and round each duration up to a whole millisecond. Add startup and reserve. A result equal to or beyond the deadline is blocked. A demand above the output cap is also blocked. The planner exposes feasible output under those assumptions. It does not shorten the requested work automatically.

The lead requires one profile that covers all skills or explicitly permitted trial gaps. Candidates in the same provider class are ordered by fewer trial skills, observed over estimated speed, shorter forecast and then name. Reserve the cheapest effective output cap for each job. Use spare capacity in mission order for higher-ranked choices. A candidate substitution must fit the total with the other assignments unchanged. This is a deterministic preference order. It does not optimise expected correctness or total elapsed time across all possible assignments.

The staffing comparison raises each fitted task's minimum planning time to cover the forecast. A blocked design may still show provisional staffing. Only a complete feasible offer can be accepted. A timing forecast cannot establish that generated code will pass tests.

## Operate and recover

Use `aura` after offline installation, or `python3 -B -m aura` from source. Capitalised arguments are placeholders. A runnable project needs public instructions, stubs and independent component and integration checks in addition to its design.

1. Use `aura new RUN PROJECT`. Present the goal, open decisions, owner roles, expected timeline, limits, trial skills and alternatives. Resolve missing inputs. Record `aura reply RUN yes` only after the owner explicitly confirms the current complete offer. A correction or withdrawn offer requires a new presentation.
2. Use `aura supervise RUN --config FILE` to run one eligible wave. A provider call may incur charges. An unapproved fallback never starts. A missing or tighter-than-approved profile produces a hold before pickup. Restore the original settings while the ticket remains valid.
3. Inspect each proposal and follow the [independent review commands](supervision.md). Use `aura status RUN` for a read-only follow-up. Read `supervision.recovery.cases`, `retained` and `integration_gate`. A configuration hold appears in the `supervise` response, since status does not read provider settings.
4. A timeout prompts a capacity review. A candidate check failure calls for contract review. Missing evidence requires restoring the original record first. Follow the named owner and blocked descendants. Allow independent branches to finish. No file from a previously approved run is edited to pass a new gate.
5. For a blocked, reconciled run, prepare a separate revised project with the chosen profile changes. Use `aura replan RUN NEW_RUN --project REVISED_PROJECT`. The command creates a fresh offer. It grants no attempt or approval. Inspect it and obtain a fresh owner decision. A new mission rechecks all assignments. The old work remains available as evidence only.
6. `READY` permits the independent integration check. `COMPLETE` requires successful integration. `UNVERIFIED` means evidence needs attention. Export only after integration. Replaying a trusted export can produce skill records, and a fixture can produce only fixture records.

The queue holds a slot through inspection and review. With a cap of one, a ticket awaiting configuration also delays its siblings until restoration or expiry. The cap is local to one mission on a trusted host. Parallel runs on the same machine require external coordination. The operator still handles approvals, code trust and profile configuration. There is no automatic model switch, retry, deployment or publication.
