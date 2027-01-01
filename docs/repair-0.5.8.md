# Diagnose and review one correction

A local repair starts from three existing Python function drafts. Two helpers supply a consumer. An isolated evaluator checks the published examples, identifies the earliest failed component and sends one request to the role responsible for that component. A fresh proposed function can move to independent review. No model can certify its own code.

## What changed

The older exercise session inferred some mistakes from words in the previous answer. This path records a public observation before asking for a replacement. It can report actual and expected values or type and length, the exception class, a missing call, a helper name that was reassigned, or a simple case of returning a result without using a helper value. The verifier suppresses exception messages and arbitrary returned text. Diagnoses are observations from a single execution. They cannot establish intent, a complete causal explanation or behavior on other inputs.

The helper implementations reach the consumer as read-only context after their public examples pass. A helper correction receives its own contract and published example. The failed source stays out of the replacement prompt. After one response the system checks these conditions.

1. The reply is a JSON mapping containing only the assigned function.
2. The syntax tree differs from the original. A change in spacing or comments still counts as a repeat. A changed syntax tree can repeat the same measured symptom. The receipt tracks these cases separately.
3. All earlier public passes remain intact, the failing component now passes and no other public failure remains. A second error is escalated without another generation.
4. After closure the independent verifier checks five private rows for each function, including evidence that both helpers influence a correct nonempty answer. It reports newly gained and lost row IDs. A lost row means a regression even when more rows passed overall.

Public checks may miss an overwritten value or a multiplication by zero. This is why the private gate stays mandatory. Passing 15 private checks before and after a public correction counts as a public-only recovery. A verified repair requires an original private failure or blocked work, an accepted public correction and all 15 final checks. A passing public draft with a private failure receives no corrective model request.

## Offline review of the source

Run in a trusted Linux checkout using Python 3.11 or newer and libseccomp. The test provider is a fixture.

```sh
python3 -B -m unittest -v tests.test_diagnose58 tests.test_repair_lab58 tests.test_queue_repair58
```

Candidate parsing and execution occur in restricted children. The observation uses a bounded shared memory page and the existing child restrictions. The parent receives a compact JSON record. The original queue's ordinary Python suites still require trusted, inspected code. The repair workflow does not execute those suites on new proposals.

## Start with a blocked workforce project

Use a v0.5.7 marked integration contract and verified-source approval. The two helper deliveries and reviews must be intact. The consumer must have a recorded draft and a public failure that can be reproduced. The original project, checks and active approval must still agree with the evidence.

```sh
python3 -B -m aura.queue_repair58 prepare "$BLOCKED_RUN" "$NEW_JOB"
```

Run preparation in the trusted verifier context. The new job receives just the three drafts, public contract and a commitment to the private checks. It never receives the original private suite or private rows. The new location is part of the approval. Restrict access to the job directory. The original mission stays blocked, including after a successful correction.

The preparation command does not launch a provider. Use the collection command below only for an explicitly approved local job, then bring its closure digest back to the verifier.

```sh
python3 -B -m aura.queue_repair58 review "$BLOCKED_RUN" "$NEW_JOB" --closure "$RECEIPT"
```

Review rechecks the original mission and handoffs. A successful result offers only the corrected consumer file for inspection. It cannot reopen the old ticket, promote an answer, or export it as a verified workforce delivery. A person must inspect any new source and arrange normal project validation before adoption.

## Standalone local experiment

For each case, the public JSON maps the case ID to level, title, parts and public_checks. The parts contain name, needs, skill and spec. The draft JSON maps each case ID to its three function names and their source text. The verifier keeps a third JSON file mapping case IDs to five input and expected-output pairs per function. Only the SHA-256 of its exact bytes goes into preparation. Use the historical cases56 contract layout and a nonempty consumer example.

```sh
python3 -B -m aura.repair_lab58 prepare "$NEW_JOB" --public "$PUBLIC" --drafts "$DRAFTS" --commitment "$PRIVATE_SHA"
```

For a controlled experiment add the explicit `--paired` option. Each case gets a contract-only attempt and an attempt with measured public evidence. Both receive the same assignment and eligible dependencies. The first policy alternates by case. One model handles all roles in separate requests. The prompt with evidence consumes more input. Equal ceilings do not guarantee identical usage.

## Collection and replay

Collection checks the pinned local Qwen2.5-Coder 3B identity and Ollama 0.40.26 on loopback port 11555. Use a cloud-disabled server. Each policy has one request per case, at most 3,584 input tokens reserved including framing, 512 generated tokens and 300 seconds. No paid provider, retries or fallback. Passing cases use zero model calls. The audit can check the provider's reported counters. Runtime identity relies on the operator keeping the local environment stable.

```sh
# Only after operator review and authorization, using the prepared approval value
python3 -B -m aura.repair_lab58 collect "$NEW_JOB" --approval "$APPROVAL"
# Keep the reported closure SHA-256 outside the run
python3 -B -m aura.repair_lab58 verify "$NEW_JOB" --closure "$RECEIPT"
# Standalone verifier only, after collection closes
python3 -B -m aura.repair_lab58 grade "$NEW_JOB" --closure "$RECEIPT" --private "$PRIVATE"
```

The collector checks the destination and code, writes the request before dispatch, and refuses to resume a started directory. A stop record or incomplete directory is terminal. Preserve the entire directory. Replay requires the same module bytes. The approval digest is a local consistency check, not authentication. Do not treat an automatically printed approval value as authority to spend or to start another run.

The earlier four-way Ollama and Gemini study remains on its exact v0.5.7 collector tree. Use that frozen checkout for its replay. The v0.5.8 exercises have a different question, different inputs and a different budget.
