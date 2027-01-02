# Recover a repair and deliver the application

This exercise uses a trusted Linux x86-64 checkout, Python 3.12, bubblewrap, util-linux, libseccomp and unprivileged user, mount, PID and network namespaces. Run it under a dedicated unprivileged account without secrets. Python probes, unit tests and the delivered checker execute reviewed code directly on the host. The network namespace in the host validation command does not isolate the host filesystem.

## What the exercise measures

The coordinator prepares three drafts from the published [period report](application-delivery.md). One rejects sequence zero, one counts the exact half-range as a forward step and one rejects a valid pair of command arguments. These are deliberate changes to known code. No model, provider, credentials or network calls are involved in the repair.

Each worker gets a ticket, one faulty module and named diagnostic tests. It enumerates at most 16 single edits to comparisons and binary addition or subtraction. It runs the draft and each variant twice and requires a single passing variant with every previously passing test intact. The search stops on inconsistent results, missing cases, errors, skips, ambiguity or an insufficient search budget. The report records line, column, old and new operators, case outcomes and source hashes. The worker has no general-purpose reasoning or multi-edit strategy.

The coordinator independently repeats that search before accepting a reply. The regular queue verifies a proposal against the original project starter and separate public examples. The integration reviewer tests all three modules together. The fixture uses a recorded agreement. The project owner retains the release decision.

## Run the interrupted comparison

From the source root, supply a fresh output path.

```sh
python3 -BS -m tools.qualify830 --trusted-code ../period-trial
python3 -IBS tools/check_period_delivery.py --trusted-code ../period-trial/periods.zip
```

One uninterrupted control and one interrupted run must yield the same diagnoses and identical ZIP bytes. The supervisor kills only its own disposable child coordinator. It restarts it three times in the same run directory.

| Interruption | Evidence required after restart |
| --- | --- |
| The parser worker observes a failed public test and its owner has a heartbeat | The original owner finishes with the same process, start time and call key |
| The reducer is submitted before review | The same proposal enters verification exactly once |
| The ZIP exists before the completion receipt | A fresh build matches every byte and the existing file stays in place |

The run requires three unique worker calls, one submission and check per component, and one integration. Replaying public probes and acceptance checks is intentional. The diagnostic record and the original queue must agree. Lost calls, a pickup without a journal, an interrupted verifier or an interrupted integration require review. This does not demonstrate recovery from host power loss, a lost worker, cancellation of external computation or billing uncertainty.

The top-level `evidence.json` and `periods.zip` are the portable results. The standalone recipient check verifies the nine members, compares the bundled checker and examples with the reviewed checkout, runs the included acceptance tests, checks 4,100 interleaved records across four streams and tries six invalid inputs or path combinations. Keep the full run directory private.

## Validate a particular checkout

Obtain the expected commit and tree from a trusted source. Review that exact revision. Keep the checkout clean, including ignored files. Set the two variables below to the supplied full Git IDs and use a new directory outside the checkout.

```sh
python3 -IBS tools/validate_host.py --trusted-code \
  --commit "$EXPECTED_COMMIT" --tree "$EXPECTED_TREE" --output ../host-result
```

The runner verifies the source inventory, runs all discovered test modules across four clean copies, and qualifies delivery in another fresh copy. Test processes use private Linux PID and network namespaces with loopback for local test servers. A missing prerequisite is a blocker. Do not loosen host restrictions to make a test pass.

A successful run creates `report.json` with the Git IDs, runtime, passing test count and SHA-256 digests of `tests.txt`, `evidence.json` and `periods.zip`. Compare each digest to an independent reproduction and reconcile the returned files before accepting the result. The report alone cannot identify a host. Obtain separate confirmation of the target environment and execution time from the operator. Keep raw logs local.
