# Independent verification and adversarial review · 0.5.3

28 December 2026 · Local release candidate · Ajay Kumar Nandam, assisted by OpenAI

## Decision

The four offline commands can be evaluated locally. No test grants permission to send a request, charge an account, promote a worker or activate an unattended workflow. The existing scheduler and qualification decisions remain unchanged.

## Findings closed before packaging

| Reproduction | Impact | Correction and regression evidence |
|---|---|---|
| Reuse a late conflicting reply ID for a second job | One message could support two unrelated reviews | Reserve every accepted and conflicting ID across the ledger. The coordination tests cover several late conflicts, repeated delivery and cross-job reuse. |
| Clear an acknowledgement or conflict in a saved row | A completed review could disappear or a hold could reopen as accepted | Check the entire row before use. The independent recheck cleared each field separately and confirmed rejection. This only detects inconsistent records on a trusted host. |
| Report 22 solved tasks with no graded attempts | An impossible observation could support a trial | Check aggregate counts against both suite counts, attempts, blocked tasks and outcomes. A regression submits the contradictory record. |
| Label an unverified or timed-out control as a success | An unsupported recipient could receive a recommendation | Reconcile a passing step with the observed response, expected value and induction outcome. Replaying the original inconsistent record now fails. |
| Fail recall and include a correct third response | An ineligible attempt could receive ten points | Require two rows when recall fails and three when it succeeds. A blocked application has no score. Reject both an extra attempt and a missing required attempt. |
| Use one complete JSON code block for the correct recall | The new grader differed from onboarding | Reuse the same envelope decoder and preserve the original control and application grading rules. The original control, exam and application messages were separately compared to the archived run. |
| Add conflicting model, usage, authority or reasoning metadata to a valid simulated response | Additional fields could be ignored | Enforce the normalised fixture schema at each level. Reviewers reproduced the added fields separately and confirmed rejection after the correction. |

The cost reviewer also requested visible measured limits, remaining capacity, price basis and observation time. The report shows these separately from minimum requirements. Invalid or stale observations cannot qualify for owner review.

## Independent checks

* Reviewers outside the respective implementations rechecked each fix. The quota review covered 414 changed-field combinations, boundary times and decimal calculations. These are supplementary probes, separate from the 38 release tests.
* A fresh verifier ran all 38 tests in a clean copy, blocked network and provider access for an independent workflow check and verified all 16 original evidence files were unchanged. The verifier tested 3,072 versus 3,071 remaining input tokens per minute, role mismatch, stale evidence, late conflicts, wrong recall, unsupported task classes and a lucky control guess.
* Both source variants produced identical outputs on five offline transcripts, the manually simulated review sequence, a blank readiness preview and four task classes. The original 25 coding answers and transfer were regraded offline into a fresh registry. The report matched the earlier registry byte for byte.
* The 22/25 function result and failed 7B application are historical. The previous transfer remains inconclusive because the control also failed. The [rehearsal guide](gemini-pilot.md) identifies which response is simulated in the reconstruction.

## Limitations

The ledger assumes trusted manual correlation and durable local storage. The checker relies on operator evidence and a local clock. There is no live cost meter, production hosted driver, automatic mail trigger or model router here. A provider change needs a separate scope, owner approval and a fresh practical exam. See the release archive's Evidence directory for the full test runs and the supplied examples.
