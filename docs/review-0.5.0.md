# Workforce and benchmark verification

28 December 2026 · Local candidate · Ajay Kumar Nandam, assisted by OpenAI

## Intended result

A change of model should preserve the reviewed brief, historical assignments and ownership. The replacement should need a fresh knowledge check and its own evidence. A separate benchmark measures a named model on a reproducible set of assignments.

- The persistent store uses the Python standard library's SQLite support. Team selection reuses the existing design, routing, agreement, queue, resource admission, supervision and trusted replay mechanisms.
- The benchmark reuses provider transport and onboarding. The programming data and checks come from OpenAI HumanEval. The verifier limits execution to a restricted Python subset in a separate Linux process with resource and syscall restrictions. The audio exercise uses a small expression evaluator and a five-part rubric.
- The two adversarial reviewers worked independently on continuity and delivery. An independent verifier froze the tasks and checks, then reviewed the actual raw answers and timing record. These roles were separate from the local worker.

## Reproductions and corrections

| Finding | Correction and regression |
|---|---|
| A provider descriptor could disagree with its configuration. A public change followed by retirement could revive old eligibility. | Require matching kind, model and fingerprint. Record the public journal generation in a project exam. Test changed context, interrupted induction and organisation-only knowledge. |
| Case folding equated mHz with MHz. A prepared plan could carry manager information across organisations. | Preserve units and case, normalise whitespace and require the same organisation and project. See test_continuity50. |
| A restored fork could attribute outcomes to the wrong employee. A backup could overlook missing history. | Match the exact historical binding and validate all journal heads before backup. Test divergent generations and truncated records. |
| An old backup could lose a qualification while already approved work continued. | Check assigned evidence at claim and pickup. Hold stale assignments on the board. Rebinding a specialist keeps the role. See test_workforce50. |
| Cancellation could erase a failed review. The initial repair left an active blocker on a closed mission. | Retain the terminal evidence and close active alerts. Both the existing programme test and the new cancellation test require this behaviour. |
| Duplicating a plan into another folder could reuse its approval. An uninitialised HumanEval run could start another induction. | Reserve each suite once per team directory. Require the pre-existing employee and proof. Reject mismatched model, tool responses and duplicate attempts. |
| Blank teaching content or excess words could receive unsupported manual credit. | Enforce the objective checks, bind the reviewer record to the exact response and reject changed evidence. Exercise failure and missing-telemetry denominators. |

The new tests are in tests/test_*50.py. Run `python3 -B -m unittest discover -v` from the repository. The distribution archive includes the complete local suite log, source hashes, installation checks and replay evidence. The candidate is for a trusted operator and a single host. A copy of the whole database can still be rolled back. Local names and checksums do not authenticate people.

## What was observed

A controlled offline provider replacement retained project facts, retired eligibility and preserved historical outcomes. A second offline scenario exercised departure, handoff and rehire. These are fixture tests. No live cross-model transfer took place.

The live worker was local qwen2.5-coder:3b, Q4_K_M. One knowledge check passed, then all 15 requests returned within their caps. The audio rubric yielded 24/50, with no fully correct answer. All ten raw Python answers included Markdown fences. The frozen interface decision was 0/10 passed. A later diagnostic found that all ten unchanged interiors passed the original assertions. The independent verifier reconciled all 1,826 bytes of Python and all ten outcomes. No coding credit or qualification was retroactively issued.

The distribution keeps [summary data](qualification/0.5.0/benchmark.json). The separate handoff contains the worker packets, original responses, reviewer rationale, Ollama timing evidence, source, checksums and offline diagnostic. The later safeguards in the distributed runner do not alter the two original task lists or the verifier digests. The raw runner used for those requests is included for audit.

No production model qualification follows from a small public sample. An improvement claim requires another controlled run and an unseen validation sample. See the [benchmark handoff](benchmark.md) for the exact comparison procedure.
