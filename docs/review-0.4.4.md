# Solo and manager-guided engineering · 0.4.4

27 December 2026 · Ajay Kumar Nandam (@stackbyajay), assisted by OpenAI.

**Neither implementation passed.** Both missed the six-byte public example. The guided attempt passed one fewer check, used 583 more tokens and took 48.5 seconds longer.

## Live result on the DMA planner

Both arms used the same pinned local Ollama Qwen2.5-Coder 7B model, identical public inputs and fresh contexts. The assignment was new to this project. The experiment cannot establish what the model encountered in pretraining. Both arms closed before grading. The manager had no access to the solo response, hidden tests or independent control. Its instructions allowed exactly two short steps and no code. Both engineers saw the same contract, starter and examples. Only the second engineer received the unedited advice.

| Independent checks | Solo | Guided |
|---|---:|---:|
| Public examples | 1 / 2 | 1 / 2 |
| Hidden component checks | 7 / 15 | 5 / 15 |
| Integration | 0 / 4 | 1 / 4 |
| **Passed methods** | **8 / 21** | **7 / 21** |

Each method counts once. The 96 subtests sit inside the methods. All 21 methods and complete inventories are required. Diagnostic checks continue after failures without granting acceptance.

**Solo.** The transfer needed slots 1 and 2. The code used 0 and 1, even though it returned the correct next slot. It also split a run of three adjacent one-byte spans into two descriptors.

**Manager.** The manager advised dropping empty spans and merging neighbours. It gave no check for preserving all bytes, splitting at page boundaries or filling the last slot. Both submissions also accepted a Boolean ring position.

**Guided.** The transfer needed chunks of four and two bytes. The code emitted just two bytes. It also crossed a 4 KiB page boundary and rejected a batch that fit the ring exactly.

For the public call `plan([(12, 6)], 4, 4, 1)`, the expected descriptors are `[(1, 12, 4, False), (2, 16, 2, True)]` and the next head is 3. The solo submission put both chunks in the wrong slots. The guided submission returned `[(1, 12, 2, True)]` and next head 2. Its only integration pass checked that two ways of describing the same spans gave equal answers. That check alone cannot establish byte coverage.

Both failed 11 of the same methods. Guided passed two that solo missed, covering out-of-order spans and equivalent segmentations. Solo passed three that guided missed, covering transfer limits at a page boundary, output types and capacity rejection. Three uncaught candidate errors on each side were counted against their parent methods. Every suite completed with the expected inventory.

## Equal ceilings and observed spend

| Arm | Input | Generated | Total | Request time | Verdict |
|---|---:|---:|---:|---:|---|
| Solo | 314 | 355 | 669 | 317.796 s | FAIL |
| Guided | 743 | 509 | 1,252 | 366.311 s | FAIL |

Both arms had 3,072 combined tokens, at most 768 generated tokens and 600 seconds of requests. The guided arm reserved 160 generated tokens and 180 seconds for advice, leaving 608 generated tokens and 420 seconds for coding. No retries or unused time transfers. The clock includes local model loading. It excludes grading and human review.

- Solo engineer used 314 input and 355 output tokens in 317.796 seconds.

- Guided manager used 347 input and 83 output tokens in 93.199 seconds.

- Guided engineer used 396 input and 426 output tokens in 273.112 seconds.

All three requests ended normally. Compared with solo, the guided attempt used 583 extra tokens (87.1%) and 48.5 extra seconds (15.3%). The manager used 430 of those extra tokens. The guided engineer used another 153 beyond the solo request. Neither submission hit the generation cap. The fixed order and single assignment limit what can be inferred from this difference.

## Independent checks and adversarial reviews

The verifier inspected both anonymised submissions before testing. All three calls began with zero cached prompt tokens. Neither engineer received hidden feedback. Two reviewers rechecked the comparison code after fixes.

The separate control passed all 21 methods and 96 subtests. Ten faulty versions changed merging, page cuts, error precedence, Boolean input, capacity, ring wrap, completion flags, zero spans, mutation or large addresses. Public tests detected one, hidden tests all ten and integration six. Every fault was detected by the intended hidden check.

The first reviewer reproduced acceptance of missing cache data and numeric fields with changed types. Metering now requires an explicit zero cache count and an exact request fingerprint. The second reviewer reproduced changing requirements during management, altered inspection records, prompt drift and a false winner after a runner error. The harness now rechecks frozen inputs at dispatch and sealing, binds both engineering templates, checks the review digest and treats missing evidence as inconclusive. Both reviewers rechecked the fixes offline.

Clean public suite on Python 3.12.16 passed 460 tests in 295.492 seconds. The same 29 new regressions are included in both source trees. The original demo, audit, lab, native, coaching and parallel recovery checks passed. The wheel installed offline and reproduced the approved preview.

## Interpretation

Keep guidance optional. Give the engineer time to trace a public example before submitting, then test that change on fresh assignments under the same limits. One task cannot establish a general winner.

This experiment tests a single bounded advisory intervention. It does not test multi-round repair, an autonomous organisation, a remote service, physical DMA hardware or other models. No manual correction or repeated inference was used.

[Protocol and replay instructions](paired.md) · [Architecture and legend](../ARCHITECTURE.md) · [Recorded measurements and hashes](qualification/0.4.4/checks.json)
