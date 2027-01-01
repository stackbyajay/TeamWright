# Engineering qualification and cost decisions

Start with a useful result on fresh work. Keep time, tokens and measured spend beside the quality results. Speed and price enter the selection decision only after the required engineering outcome has been demonstrated.

## Current status on 1 January 2027

The v0.8.12 pilot completed one independently verified PCM repair. The [research register](TeamWright-Research-Register.md) records supporting evidence and the remaining gaps. The [v0.8.13 panel](qualification813.md) is offline and has its own denominator.

## 1. Prove one developer can do the work

Use one new defect per assignment. Write down the public contract and a reproducible failure. Before any request, freeze a private checker, an alternative explanation consistent with the failure, two probes and the assessment rules. Keep all previous examples out of fresh panels.

The reviewer gets the contract, existing code, one public failure and two inputs. Check the faulty operation, code outputs, required outputs, the probe distinguishing the alternative and an explanation that predicts the failure mechanism. Two independent readings must accept the explanation. A response can be on time and structurally valid yet technically wrong. An incomplete response is ungradable and still counts against delivery.

Only a fully correct diagnosis can make that case eligible for a correction. Give a fresh developer context the original public task without a solution. Inspect the source before executing it in a bounded environment. Keep the original and corrected results for each input, including previously working behavior. Any regression, missed required output or invalid type fails the candidate. A passing example earns evidence for that example only.

## 2. Demonstrate repeatability on fresh assignments

The proposed next assessment uses two independent sets of ten unseen problems. Include byte packing, bounds, masks, transitions, buffering and timing. Compare complete responses, correctly explained causes, successful repairs on first attempt, new regressions, deadlines and intervention count. Record both eligible-case and all-assignment denominators. A model that times out on most cases must never appear reliable because it passed a single easy one.

Proposed minimums for these 20 cases are 17 correct independent diagnoses, 16 end-to-end verified repairs and zero regressions in accepted work. Keep user review and publish authority separate. Small panels guide development and cannot establish a production failure rate. A paid benchmark requires the exact model, estimated input and output, maximum spend and approval before any call. Use a new problem for each previously spent attempt.

## 3. Measure the benefit of a team

Once there is a credible solo baseline, give the same fresh contracts to isolated solo and team runs with comparable limits, blinded grading and an independent verifier. Count full solutions and new regressions first. Keep the solo route when a team does not add enough value. Record useful reviews, disputed findings, failed handoffs and manual interventions.

## 4. Optimize cost while preserving correctness

Compare only configurations that meet the quality requirements. Measure total spend across all calls, including failures, divided by verified solutions. With zero successes the ratio is undefined. Also measure elapsed time per verified solution, peak memory, CPU time and energy where available. Keep unmeasured host expenses unknown. Trial smaller models for well-tested subtasks, caching of immutable inputs and earlier termination on repeated failures. Change one factor at a time. Reject a saving if a fresh comparison loses required coverage or accuracy. Recheck the full workflow under interruption before deployment.

## Implementation scope

The qualification functions check sealed observations, independent readings and before/after counts. They carry no permission to call a provider or apply a fix. The stream parser supports a single Python source field only when the request explicitly declares that exact response schema. The ordinary five-field review parser still rejects source replies. Neither parser runs generated code. Registry entries are advisory and specific to a model, configuration and measured assignment.
