# Can a replacement use the handoff?

TeamWright 0.5.2 · [Model switch](model-change.md) · [Onboarding commands](onboarding.md) · [Workforce](workforce.md)

The local LARK trial exposed an important distinction. A replacement could repeat the two offsets, then produced a wrong channel value. An employee with that evidence stays on hold.

## Prepare one practical exam

Use reviewed, public project facts and a new input. An independent reviewer should solve the example separately and check that the input exercises the actual engineering decision. Choose one unambiguous output format. For a synthetic calibration exercise with offsets of 13 and 27, a trainer could prepare this private JSON file.

```json
[
  {
    "kind": "recall",
    "question": "Which offsets apply to the two channels? Reply with left,right and no spaces.",
    "answer": "13,27"
  },
  {
    "kind": "application",
    "question": "Correct the frame. Reply with left,right and no spaces.",
    "input": "left 7, right 5",
    "answer": "20,32"
  }
]
```

The worked input and question are combined in the provider's ordered question list. The expected answers, reviewer identity and question kinds remain local. Use a different example in real assessments. The author and reviewer must differ from each other and from the person taking the exam.

Register this file in the current project and inspect eligibility offline.

```sh
python3 -B -m aura onboard exam company.sqlite audio private-exam.json --author trainer --reviewer verifier
python3 -B -m aura onboard status company.sqlite audio eva
```

A new project exam replaces previous exam proofs for **all project employees**. Coordinate that change with open assignments. The status reports whether a practical example is required and whether this employee has one in the current exam. Registering or inspecting an exam makes no model call. Use the [single approved check](onboarding.md#authorise-one-provider-request) only after confirming the scope and budget. One request carries every item.

## Admission decisions

| Situation | Result |
|---|---|
| First binding, original factual question format | Permitted for onboarding. A question without a kind counts as recall. |
| Any later binding, including administrative enrolment and rehire | Both a factual check and a worked input are required. A recall-only exam is rejected before inference. |
| Wrong application after correct recall | INCORRECT_APPLICATION. No proof, trial assignment or skill credit. |
| Correct application with wrong facts, malformed output or incomplete answers | No proof. Each answer must match its independently reviewed key. |
| All items correct for the current employee, exam and public knowledge | READY for staffing. A new assignment still requires its own approval and permission to attempt the skill. |
| Earlier pass followed by a failed or interrupted attempt | The later attempt supersedes the pass. Recheck the cause before approving another call. |

A correct worked example does not award an engineering qualification. Skill evidence still comes from an independently verified, replayed project export. The application check compares short answers, preserving letter case and collapsing whitespace. It cannot judge whether a trainer chose a challenging or genuinely new input. That judgement belongs to the reviewer. This workflow assumes a trusted operator who preserves employee identity across replacements.

## Earlier trials

Earlier receipts remain available for historical audit. A recall-only success for a replacement no longer admits it to real work. Inspect an extracted 0.5.1 benchmark offline from its root, using the 0.5.2 installation.

```sh
aura onboard status evidence/lark/team.sqlite lark engineer
```

The expected result is REQUIRED, with no proof. The frozen transfer experiment still measures recall and application as separate questions. Its recall measurement never qualifies the employee. This version's new admission tests use simulated responses. The old trial remains the only live evidence for this example.
