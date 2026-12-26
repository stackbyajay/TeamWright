# Compare engineering repairs under a common budget

1. Restate the goal, constraints, evidence needed, roles, time estimate and remaining questions. Resolve corrections. Record explicit agreement to the latest scope before calling a model.
2. Freeze the public example, complete starter, contracts, public tests, private cases, integration checks, reference, verifier and prompt templates. Require two runners to agree on both controls by case ID. Label familiar tasks as familiar.
3. Pin the checkpoint, runtime, output and time caps. Change only the selected model in the first request. Keep the second request template identical and include only that engineer's own prior source when available. Do not reveal test results or grader feedback.
4. Reserve each attempt once. If a response disappears, stop and investigate. A timeout, invalid module, unchanged source or cosmetic rewrite spends the attempt. Never hand-edit a model submission.
5. Give changed source and its contract to an independent verifier without the model name or explanation. Inspect the exact bytes before execution. Reject an unsafe shape. Run inspected code with the frozen starter and reference in separate processes. Treat the host as trusted.
6. Compare every public, hidden and integration outcome using an independent runner and AURA. Require the correct contract, complexity bound, restored failures and zero regressions. A disagreement or missing evidence blocks the study.
7. Only then expose the explanation with the public example and original implementation. Check whether it identifies the faulty operation and explains the observed effect. Keep this verdict separate from technical success.
8. After technical success stop generation. Hold an inaccurate explanation for clarification. Send fully qualified results to the owner. On failure use at most the remaining approved attempts and then escalate.
9. Reproduce independent review findings, add regressions, rerun prior studies, inspect final evidence and verify the archive. Report calls, verified assignments, regressions, untested cases, time, usage and limitations. Close the comparison when it answers the decision.
