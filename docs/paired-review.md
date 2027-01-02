# Diagnose a three-stage delivery offline

Use this exercise for a trusted, two-module Python command with a JSON input and a JSON report. The author supplies a draft, a tester writes the tests, and an integrator supplies final code and a README. All three original answers are preserved. A reviewer supplies an independent implementation of the public contract and examples. No model endpoint or deployment is involved.

## Reproduce a repair

Use a trusted non-root Linux x86-64 checkout with CPython 3.12, bubblewrap, util-linux, libseccomp and functioning unprivileged namespaces. Review the example code before running it. Choose an unused output directory outside the checkout.

    python3 -BS -m tools.review_pair examples/paired_review/submission.json examples/paired_review/reference.py ../review-example --trusted-code

Inspect review.json before reading proposal.json. The command returns 0 for READY_FOR_REVIEW. A held review returns 2 and creates no proposal. Invalid input, an unavailable runtime or an existing destination may stop the command without a review file. No result grants release approval.

The example triples an integer. The command accepts valid input and rejects ordinary malformed input, but its JSON decoder can raise an unhandled recursion error. The review reproduces this failure and adds a guard at the parse assignment. The unrelated calculation stays outside that guard. Repeating the public probes and the submitted tests verifies the proposed change. Try changing the expected result for 3 from 9 to 9000 in a private copy. The reference check will hold the submission and leave the assertion intact.

## What gets checked

- The input has four fields. Supply a nonempty brief, arm (solo or team), prior (draft, test and final) and one to eight public cases. Each case pairs a raw input string with its expected JSON output object. See the checked-in example for the exact format.
- The handoff planner checks the complete prompt and response schema in UTF-8 bytes. The draft, test and final ceilings are 6144, 11264 and 17408 bytes including 1024 bytes of reserve. A team tester receives only the contract. If needed the planner serializes visible files once and proves that decoding reconstructs the original request. If neither representation fits, it withholds the payload. Record the actual provider request, tokens and cost separately in any future live trial.
- Each Python field must compile. If all line breaks were escaped and the resulting final module is invalid, the tool may propose the exact original draft for that module. A different syntax error stops the review. The original final answer remains available for scoring.
- The public reference must provide core.build. The frozen unittest suite runs against it twice and against a control that returns None. The audit flags conflicting expected values. A method that invokes the CLI stub gets no reference credit. A mixed test may be inconclusive. Put CLI checks in separate methods. This audit cannot prove complete coverage or detect deliberately misleading tests.
- The application must exercise core.build and cli.main in the submitted suite. At least three distinct methods must run, with no missing or skipped tests. The full suite runs twice before and twice after the proposed edit. Both final runs must pass in full. The probes check ordinary errors and two nesting depths, intact input files, previous reports and directory contents. Only a narrow, direct JSON assignment in main is eligible for repair.
- The source and tests run in disposable environments. The reference shares an interpreter with the tests. Use reviewed inputs only. Never provide secrets or hidden cases. Before accepting a proposal, independently check hidden behavior, the actual README commands, error handling and the complete delivered project. Keep first-attempt results separate from later repairs.
