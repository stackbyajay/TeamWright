# Predict the next failure and review one correction

Use this offline exercise on a trusted non-root Linux checkout with CPython 3.12, bubblewrap, libseccomp and unprivileged user and network namespaces. The example classifies a buffer as full when the queued frames reach capacity. The original code misses equality.

## Try the example

Review the sample files before executing them. Run from the repository root and choose a new, private directory outside the checkout.

```sh
python3 -BS -m tools.debug_trial examples/threshold ../buffer-trial --trusted-code attempt
```

The command records the source, public measurements, diagnosis, prediction check, baseline, one proposed module and result. Inspect the original, diagnosis and candidate. The prediction should report false at 257 queued frames with capacity 257. The correction changes the comparison from `>` to `>=`. Three checks recover and four stay correct. Keep the printed result digest separately. A ready proposal still requires review.

The reviewer checks the cause and control, verifies the original contract and inspects the exact source change. After making a decision, the reviewer can run the following command with the retained digest and an appropriate note. Use REJECT to record a refusal.

```sh
python3 -BS -m tools.debug_trial examples/threshold ../buffer-trial --trusted-code review \
  --reviewer independent-checker --expected "$RESULT_DIGEST" --decision ACCEPT \
  --note 'Check equality and preserve both unequal cases.'
```

The attempt returns 0 for READY_FOR_REVIEW. Review returns 0 for ACCEPT. A hold, rejection or stopped trial returns 2. An interrupted trial can lack a result. Keep the original directory intact. An existing directory blocks a second attempt. An accepted review can issue a lesson. Supply `--lesson PATH_TO_REVIEW_JSON --lesson-pin SAVED_LESSON_DIGEST` before the subcommand on a later job and on its replay. The reviewer must retain that digest independently. Advice is offered only for a different source containing one exact match for the diagnosed line. The example worker adds it to the control for inspection. New measurements and a new review remain necessary.

## Adapter contract

`aura.repair_cycle.attempt` accepts a mapping of flat Python filenames to source and an operator-owned plan. The plan specifies the editable module, brief, roles and uniquely named cases. Each case contains a JSON input and expected observation. The coordinator checks for duplicate input values by canonical JSON encoding. The operator must choose meaningfully distinct cases. The example's private cases are published fixtures for replay.

- The trusted measurement adapter receives a copy of the files and the current batch of named inputs. It returns each actual result and the executed line numbers for the editable module. Run the subject in a disposable environment. Raise on infrastructure failure. Each batch must repeat exactly.
- The diagnosis callback sees the editable source, brief, public cases and measurements, one new probe input and optional advice. It returns the exact line and operation, a causal explanation, a forecast and a control. The line must be observed in a public failure and the probe. The forecast must match a real failure. A distinct public pass is mandatory.
- Only then can the repair callback return a single replacement source. The coordinator retains all other modules and reruns the frozen public, probe and private cases. Any remaining failure holds the proposal. Check the preserved, fixed and regressed lists separately.
- A different reviewer replays both versions with the original inputs and independently retained result digest. A rejected decision cannot issue advice. No trial changes the source checkout, grants release approval or invokes a provider by itself.

The included worker handles a single Boolean order comparison between integer fields or a field and an integer literal. It predicts the result using the syntax tree and executes the original and proposed code in the existing offline sandbox. Other contracts need their own reviewed adapters. The paired application reviewer also stages the exact README for submitted tests. Its separate public reference audit still uses the reference and tests alone.

Keep trial records private. They include the original source and all grading cases. Trusted local callbacks share a process with the coordinator. Restrict access to the files and assign roles independently. Role labels cannot establish identity, and a line hit cannot establish causality on its own. The reviewer must judge the explanation. The local trial does not enforce budgets across unrelated directories or measure inference cost.
