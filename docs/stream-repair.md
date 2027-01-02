# Stateful repair from final outputs

**v0.8.19-dev · 2 January 2027**. Use reviewed Python sources on a disposable Linux development host without credentials. The test runner executes trusted code. Keep the journal directory private. This offline experiment has no live model, remote service, queue or deployment permissions.

## Start and recover

```bash
work=$(mktemp -d)
python3 -B -m tools.stream_repair examples/stream19/windows.json "$work/windows"
```

Run the same command with the same inputs and directory to reopen the session. Keep the original project and journal together. A new directory starts a new experiment. Do not reset an interrupted or failed trial by deleting files. Missing, corrupt or incompatible state requires operator investigation.

A project supplies the name, plain-language requirement, three ordered module stems, a map of filenames to sources and ordered cases. Each case contains an initial integer state, an ordered list of incoming integers and the required final output for each event. Include passing cases, first-event failures and failures visible only after rollover. Across all cases the maximum is 256 events. Each case starts afresh.

The first function receives the previous state and an event. It returns the new state, which is retained for the following event. The second function transforms the new state and the third emits the final result. Each function must be named after its module and consist of a single integer return expression. Accepted operations include arithmetic, floor division, remainder, bit operations and bounded shifts. Values are limited to 128 bits. Calls, loops, branches and mutable external state are outside this experiment.

## Interpretation

The search considers one token substitution in a supported family, an adjacent integer literal or a missing modulo around a parameter or return expression. Decimal quantities in the requirement are possible moduli. The engine does not interpret the full meaning of prose. It tests hypotheses across the complete sequence of final observations. Correct intermediate values and culprit labels are never required inputs.

- The forecast records the effects of the original and an inferred unique edit before running project code. Independent Python execution checks that these predictions reproduce exactly. This is a consistency check. Only an external reference can establish the correctness of an inferred internal value.
- `first_divergence` and `first_output_error` count events from zero across the supplied sequences. An earlier state difference can be hidden by rounding or masking. If several edits fit, `distinguish` reports the first differing intermediate prediction when available. It does not select the correct value.
- A unique edit can use at most one proposal slot in the existing [repair session](repair-session.md). The replay binds the exact patch, input, suite, policy and journal. Other files keep their original bytes. An ambiguous or absent match consumes no submission. An interrupted submission stays spent.
- `AWAITING_REVIEW` means the source is a public candidate only. Other outcomes retain the original. An independent operator must check reserved behavior before any human decision.

## Review

```python
from aura.stream_repair import review

result = review(session_path, original_project, tests=review_tests,
                inventory=expected_test_ids, reviewer=reviewer_identity)
```

Reserve a fresh suite and its test identifiers independently before evaluation. The API binds the first supplied reviewer, private checks and inventory before running them. Exact or cosmetic copies of the public test module are refused. These checks cannot prove that reviews are genuinely independent. The local operator owns identity and test quality.

The independent suite must expose a fault on the starter and agree on two passing checks of the candidate. On veto or interruption the original files remain available, with no automatic second attempt. A changed review plan is refused. A successful receipt goes to human review only. Protect local storage against deletion or replacement. A whole-host reboot and remote settlement are outside this test.

Run `python3 -B -m unittest -v tests.test_stream_repair tests.test_stage_repair tests.test_repair_session` to exercise E3, E4, E5, E8, O6 and O10 in practice. These controlled checks do not establish autonomous model capability.
