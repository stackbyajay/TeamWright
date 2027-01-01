# Independent review · 0.5.5

28 December 2026 · TeamWright · Ajay Kumar Nandam, assisted by OpenAI

## What was checked

A separate case author prepared the three contracts and checked the literal examples against independent forms of the algorithms. The verifier independently checked all 45 held-out answers, including 10,000 additional generated inputs for each integrated function (seed 70355). All matched. One deliberately wrong helper per assignment yielded 7/15, 5/15 and 7/15. Dependent integration was withheld while the unrelated function remained eligible for its score.

Two additional reviewers examined budget fairness, protocol replay and correctness. Whole-run synthetic responses produced 45/45 for every reference arm. Missing or malformed responses could not produce a favourable control result after correction. The coordinator and independent reviewers also forced the same claim race using a delayed winner. The following findings were addressed before any live study.

| Finding | Experiment and correction |
|---|---|
| Approval portable across two fresh runs | Reused the first deterministic ID for 42 synthetic requests. Each plan now has a unique nonce and a digest of the original folder. A second invocation, copied pending folder, qualified yes, changed scope and concurrent requests are rejected. One synthetic flight issued exactly 21 calls. A moved completed archive can still be verified. |
| Empty submissions compared equal | Two sets of invalid JSON yielded identical empty maps. Report no control comparison unless both complete sets parse and their measurements are usable. |
| Prompt stricter than scoring | Clarified positional arity and function name requirements. The helper rule requires a successful call to each in the same nonempty integration case. Simple parameter renaming is legal. |
| Unchecked end time | Invalid, reversed and timezone-naive timestamps are rejected on replay. Request seconds come from the monotonic clock. |
| Claim committed before a peer wrote the packet | The earlier internal regression run failed the existing three-coordinator test. With a delayed winner, two peers reported a missing packet in each of three races. Refresh the snapshot after the claim loop even if this process did not win. Three forced races then returned nine correct pickup reports with one claim in each mission. |
| Employee or prerequisite changed after checking admission | A first fix closed the timing gap but could publish stale bytes during a model switch or after a receipt disappeared. Recheck current agreement, worker, attempt, ticket and handoff at publication under the existing queue transaction. Preserve conflicting files and withhold pickup. The tests cover both missing prerequisites and cancellation. |
| A withheld packet could hide a workforce hold | Check missing packets for workforce holds and expose the evidence gap separately. Independent reassignment testing also switched an employee immediately before claim. The first employee stayed on hold, the second received one ticket and the dependent component waited. |

## Evidence boundaries

The 46 new tests consist of seven case tests, six routing tests, twelve grading tests, fourteen protocol tests and seven publication tests. The portable and internal suites share all 46. Each edition's release evidence records its own full regression outcome, clean install, native checks and original audio replay.

Independent offline results show which errors the design can detect. A real provider result requires a separate approved study and offline replay. The matched control and two actual routing contrasts are too small to establish general superiority. The exercise has no hosted route. Repeating it on a different model or changing caps requires a new decision.
