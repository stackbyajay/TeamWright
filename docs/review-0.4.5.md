# Engineering feedback · v0.4.5

27 December 2026 · Ajay Kumar Nandam (@stackbyajay), assisted by OpenAI

## Live assignment

**Inconclusive repair trial.** The inspected draft passed 7 of 24 methods. The sole repair request reached its 320-second deadline without a complete response. There is no corrected module, diagnosis or repair score. No retry was made.

The approved assignment reconstructs high intervals from a four-channel trace with an 8-bit clock. A single engineer receives a public contract and examples. A separate verifier inspects the submitted source before public testing. A failed public example permits one bounded diagnosis and correction. Once the run is closed, the verifier independently grades every eligible version. An incomplete record cannot qualify.

| Ceiling | Draft | Diagnosis and repair | Total |
|---|---:|---:|---:|
| Generated tokens | 352 | 416 | 768 |
| Seconds of model requests | 280 | 320 | 600 |
| Prompt and generated tokens | Shared | Shared | 3,072 |

## Public execution and independent grading

| Check | Draft | Repair |
|---|---:|---:|
| Public assertions | 0 / 4 | Not graded |
| Hidden component checks | 7 / 16 | Not graded |
| Integration | 0 / 4 | Not graded |
| Total methods passed | 7 / 24 | Not graded |

Each method counts once. There are 98 subtests inside those methods. An exception from an inspected submission counts against the containing method. No partial result can pass.

### What happened during the run

The draft sorted raw ticks and used a single active event across channels. When the input clock wrapped from 250 to 2, sorting reversed the physical order. A high on a second channel could close the first pulse. The draft also accepted a Boolean level and an ambiguous 128-tick gap.

All four examples were available for the draft. The conditional repair packet included the original contract, full draft source and the first three failing assertions. It omitted the fourth public assertion on wrapping to keep the byte-based bound within the total allowance. The three observations covered the Boolean input, simultaneous edges and the gap. The preflight counted each prompt byte as a possible input token. It kept the full 416-token output ceiling. No hidden example or inspection rationale entered either prompt.

The first open pulse should have lasted from absolute tick 250 to 262. Instead the draft reported a pulse from 2 to 4 and invented an interval from 6 to 250. The high on channel 0 should have remained open until the stop time at 265.

The client stopped waiting after 320 seconds. The last progress sample showed 246 generated tokens at an average of 0.99 tokens per second. The draft’s last sample was 1.83 tokens per second. These progress samples cannot establish the final token count. No partial output was executed. The cause analysis here comes from the verifier. The engineer returned no complete diagnosis. Changes in quality and regressions are unmeasured.

### Model usage

| Request | Input tokens | Generated tokens | Elapsed time |
|---|---:|---:|---:|
| Draft | 344 | 263 | 188.851 s |
| Repair | Unknown | Unknown | 320.005 s |

Total client request time was 508.856 seconds, about 8 minutes 29 seconds. The draft used 607 confirmed tokens. The repair reserved up to 1,969 input and 416 output tokens, so the conservative combined bound was 2,992 of 3,072. Keeping all four failure details would have required a bound of 3,204 tokens with the full output allowance, or a lower repair cap of 284 generated tokens. The service logged 572 repair input tokens and progress during generation but returned no final usage receipt. Actual total tokens are unknown. The 320-second timer fired at 320.005 seconds on the client clock. The plan did not transfer unused draft time to the repair.

### Independent review of the live record

The independent verifier checked the exact draft before execution and graded it after closure. Separate reviewers checked the scope, recorded requests, timing, public feedback, and independent test results. Only the draft could be graded. This trial measures the behaviour of a fixed-budget workflow on one host. It cannot establish whether a completed repair would improve the result.

The public and private source trees both reproduced the verifier’s exact grade. SHA-256 of the retained grade is `b22a3b0980c110125f6a29f8c86a505847f37a41afe03ee3b8ee34c93f8bd557`. The owner confirmed scope `8ae063cce1175deb1da9e32b79d3af4ccc109af12095422053f53f02c28e38f3` before dispatch. No further model calls, manual edits, paid services, GitHub updates or deployment occurred.

### Recommendation

Keep the same total budget on the next fresh task. Try a short, targeted edit and include a compact example for each distinct failure. Let unused draft time carry into the repair. Keep the independent verifier and stop after one correction.

## What the previous manager comparison taught us

Under the same limits, the solo DMA engineer passed 8 of 21 methods and the guided engineer passed 7. The manager was allowed two brief instructions without code. It advised dropping empty spans and merging adjacent ones. The guided submission passed two checks the solo code missed, but lost three others. This was one fixed-order comparison. It cannot establish that the instructions caused the difference.

The previous submissions both finished normally. Both failed a public six-byte transfer. We ran their already reviewed sources through the new public observation step and separately reproduced the original grade byte for byte. The original submissions and grade remain untouched.

| Transfer check | Expected | Solo | Guided |
|---|---|---|---|
| Ring slots | 1 and 2 | 0 and 1 | 1 only |
| Bytes per descriptor | 4 and 2 | 4 and 2 | 2 only |
| Next ring position | 3 | 3 | 2 |

The most useful next management behaviour to test is requiring the engineer to compare expected and observed output before handoff. For a transfer, the sum of descriptor lengths must equal the input byte count. The new feedback loop makes the observed failure available without leaking the hidden suite. These replays consumed no model tokens.

## Independent control checks

| Battery | Methods passed by reference | Contained subtests | Deliberate defects detected |
|---|---:|---:|---:|
| Public | 4/4 | 0 | 6/12 |
| Hidden | 16/16 | 50 | 12/12 |
| Integration | 4/4 | 48 | 8/12 |

The independent verifier used a separate trusted implementation and a deterministic oracle. The empty starter failed all three suites through assertions. Every deliberate fault was detected by its intended hidden check. These are test-quality measurements. They say nothing about a model candidate until the model is actually run.

## Adversarial reviews

| Review | Reproduced problem | Correction and independent recheck |
|---|---|---|
| Accounting | A helper accepted a changed repair allowance of 500 tokens, conflicting request settings and invalid test counts. | Recheck the absolute ceiling, packet, preflight, counters and method IDs. All 16 negative probes stopped. The reviewer checked 492 prompt sizes and 72 receipt variations offline. |
| Workflow | An altered example could run before detection. A changed repair prompt could consume the final call before rejection. | Recheck the test digest before execution and the full request immediately before reservation. Both replacement paths stopped early and prompt drift used no extra call. |
| Verification order | A partial public replay could be discovered after some hidden checks had run. | Reproduce both public measurements first. A broken second replay now runs zero hidden checks. |

The CLI passed a simulated counter exercise through failure, correction, acceptance and offline regrading. Three simultaneous dispatch requests produced one simulated call. A failed final attempt could not schedule a third. An interrupted reservation never granted another model call.

## Regression evidence

This clean checkout passed 488 tests in 349.076 seconds, including 28 new tests. The internal and portable suites overlap. The demo, replay, lab and native checks passed, as did offline installation and the manager and parallel recovery replays. The offline wheel produced the same scope as the source checkout.

The comparison is a supervised engineering exercise on a trusted host. No hardware, hosted provider, publishing or deployment was involved. A fresh task differs from the earlier DMA problem, so the two scores alone cannot measure a treatment effect.

[Operator guide](feedback.md) · [Recorded results](qualification/0.4.5/checks.json) · [Architecture and legend](../ARCHITECTURE.md)
