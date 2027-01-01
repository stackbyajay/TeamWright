# Gemini handoff rehearsal

## Decision to make

Can a new recipient use one previously reviewed project fact? Test three behaviours separately. First, withhold the fact and check whether the recipient notices. Next, give it the approved record and check recall. Finally, give it the same record and require it to apply the rule correctly. A correct guess in the control invalidates the comparison.

This version previews a request and grades offline fixtures. It cannot use a provider credential, send a request, grant an employee credit, or register a hosted result. A live run still needs current evidence, a reviewed transport and a separately agreed limit. No scheduled or unattended execution is configured.

## Reproduce the checks

The release archives include the original benchmark under `Benchmark` and the sample transcripts under `Evidence/pilot`. Start in the extracted source folder that contains `pyproject.toml`. Use a fresh temporary folder to keep the evidence unchanged.

```sh
work=$(mktemp -d)
python3 -m zipfile -e ../Benchmark/TeamWright-Benchmark-0.5.1.zip "$work"
archive="$work/evidence/lark"
python3 -B -m aura.transfer verify "$archive"
python3 -B -m aura.gemini_pilot preview "$archive"
python3 -B -m aura.gemini_pilot rehearse "$archive" ../Evidence/pilot/fixture-correct.json
python3 -B -m aura.gemini_pilot rehearse "$archive" ../Evidence/pilot/fixture-blocked.json
python3 -B -m aura.gemini_pilot rehearse "$archive" ../Evidence/pilot/fixture-reconstruction.json
```

A preview without a completed [readiness record](readiness.md) deliberately exits 1. All three draft model fields are null. With current evidence use `preview "$archive" --readiness "$private_record"`. Exit 0 for a preview means the dossier can go to the owner for a decision. The plan and the submitted evidence have separate identifiers. Neither binds or authorises a future live run. The exact handoff, archived run and original independent checks are required in both modes.

| Offline sample | Expected verdict | Interpretation |
|---|---|---|
| correct | PASS | All three checks succeeded in a synthetic positive control |
| blocked | BLOCKED | Recall failed. No application attempt or points allowed |
| guess | INCONCLUSIVE | The control guessed the right answer without the rule |
| bad-application | FAIL | The recipient knew the rule and then used it incorrectly |
| reconstruction | INCONCLUSIVE | The archived control and application texts are combined with a simulated correct recall response |

The reconstruction uses the archived 7B control and application text. Only a recall receipt survives, so the recall answer is a fixture. Every fixture uses simulated response envelopes, timing and usage, including the reconstruction. The old transfer itself can be verified with `aura.transfer verify`. A rehearsal exits 0 on a positive control and 1 on other comparison outcomes. Both commands exit 2 on invalid evidence. Never send the fixtures, this guide, tests, grader, database or prior answers to the recipient.

## What is frozen

| Phase | Fresh public context | Check | Maximum time |
|---|---|---|---|
| Control | Project name and application question | Explicitly report missing facts | 300 s |
| Recall | Project name, approved 3B handoff and two recall questions | Both original answers in order | 120 s |
| Application | Project name, approved handoff and unchanged application question | Both integer channels match the independent reference | 300 s |

One attempt per eligible phase. A wrong or malformed recall answer closes the exercise after phase two. With a failed control but correct recall, the final phase can measure application independently. The comparison remains inconclusive. The 0 or 10 application points score only that operation. A bad or missing record, unsupported envelope, wrong identity, timeout or inconsistent token counts cannot earn a score.

The plan reuses the archived LARK run and original Ollama message texts. Its target is a proposed Gemini Developer API compatibility route. The draft uses the existing provider encoder with a JSON response format and zero sampling temperature. Acceptance of the proposed settings, real token accounting and returned identity remain untested. There is no live driver in this pilot. Real usage might differ from the planned limits. Never infer a price from the simulated token counts.

## Normalised offline transcript

A rehearsal accepts only a `fixture-only` model. Each transcript contains `plan_id` for the fixture plan and ordered `rows`. Each row holds the canonical digest of one call in `request`, elapsed `seconds` and a `reply`. The reply includes its exact model, one finished assistant text choice and inclusive integer prompt, completion and total token counts. A rehearsal re-derives every request from the archived input. These fingerprints identify the exercise and detect inconsistent files on a trusted host. They cannot prove who produced a response.

## Before any live test

1. Confirm the exact project, service, model identity, remaining quota, current pricing and reasoning behaviour privately. Use the [readiness procedure](readiness.md). A shared project can change between review and execution.
2. Present the owner with the expected cost and explicit spend ceiling, goal, data boundary, limits, staffing, time and stopping conditions. Obtain a new yes to this exact plan. A changed model or scope needs a new decision.
3. Separately review a host-side driver for request reservation, isolation, token metering, charge limits and uncertain outcomes. Never retry a call with unknown completion. Keep credentials on the execution host.
4. Use one independent verifier and two reviewers for this first provider change. One reviewer checks identity, quota and costs. The second checks isolation, the original comparison and grading. Require actual evidence before making a live performance claim.
