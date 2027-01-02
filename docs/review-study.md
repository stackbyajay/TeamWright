# Review a common draft against a historical defect

Use `aura review-study` to measure what a second reviewer contributes. Start with an actual failing revision and a known fix. Keep the first answer, including failures. Compare the author, a second engineer and a third engineer who receives one diagnostic principle. Tests run offline in fresh Linux trial sandboxes. No command selects a provider, issues a remote job or approves a release.

## Register the study

Select two or more independent sets of problems in advance. Write down the worker model, budgets, allowable actions, pass criteria and any proposed scoring changes. Keep the original repository snapshots and licences privately. Check both commit IDs, parentage, source blobs and any local adaptations independently. The command compares your supplied metadata and content digests. It has no connection to an upstream repository.

Supply a JSON plan with a positive time and UTF-8 output limit per stage and 2 to 32 cases. A minimal structure for two cases is shown below. Replace the example metadata with your verified records. Additional plan fields also affect the study ID.

```json
{
  "budget": {"stage_ms": 180000, "stage_bytes": 8500},
  "cases": [
    {"case":"east","cohort":"one","repo":"example/one","path":"one.py",
     "parent":"1111111111111111111111111111111111111111",
     "fix":"2222222222222222222222222222222222222222"},
    {"case":"west","cohort":"two","repo":"example/two","path":"two.py",
     "parent":"3333333333333333333333333333333333333333",
     "fix":"4444444444444444444444444444444444444444"}
  ]
}
```

Under projects, create one folder for each case. Use UTF-8 files of at most 256 KiB each. For example, projects/east contains the following files.

| File | Contents |
| --- | --- |
| public/solution.py | Original module or isolated excerpt with the defect |
| public/brief.md | Reproduction, scope and contract |
| private/fixed.py | Corresponding historical repair |
| private/test_hidden.py | Independent unittest suite importing solution |
| private/advice.txt | A short principle to try in the guided review only, up to 2,048 bytes |
| private/provenance.json | At least repo, path, parent and fix matching the plan |
| private/LICENSE | Licence and attribution for the excerpt |

Review every source and test before allowing execution. Keep the operator directory separate from worker access. Use explicit unittest methods with meaningful assertions. Runs require Python, Linux user and network namespaces, bubblewrap and libseccomp. No fallback runs outside the sandbox. The code and tests share an interpreter. This setup is for reviewed, trusted local exercises.

```sh
aura review-study freeze projects plan.json --trusted-code --output registry.json
```

The original must fail at least one test and pass a control. The fix must pass every method. Each run is repeated in a clean directory. Discovery errors, unverified passes, skips and mismatched observations stop the study. Store the returned study_id separately as STUDY_ID. Keep all IDs and time measurements in an independent record.

## Collect one initial answer and three independent reviews

```sh
aura review-study issue projects registry.json east first --study-id "$STUDY_ID" --output task.json
aura review-study record task.json solution.py --packet-id "$PACKET_ID" --worker alex \
  --started-ns "$START_NS" --finished-ns "$END_NS" --output first.json
```

Only share the issued task contents. Record wall times in integer nanoseconds from dispatch to submission using the same clock. Use the packet_id from that exact task. Keep the full submitted replacement source. Record the returned receipt_id as FIRST_ID before revealing the draft to reviewers.

```sh
for arm in solo peer guided
do
  aura review-study issue projects registry.json east "$arm" --study-id "$STUDY_ID" \
    --first first.json --first-id "$FIRST_ID" --output "$arm-task.json"
done
```

Repeat the record command on each review with the corresponding packet, file, ID, worker and times. Each reviewer receives the same contract, starter and first submission. Only guided receives advice. Use the original author for solo and two distinct independent reviewers for peer and guided. Do not share test results, other reviews or the historical fix. Keep unchanged answers. Use different workers on the next problem, vary dispatch order and document warm-up and coordination costs.

## Replay and interpret

Collect the four unchanged receipt objects under each case in submissions.json. Its outer keys are case names. Each value has exactly first, solo, peer and guided. Retain the evidence_id returned by seal before scoring.

```sh
aura review-study seal submissions.json
aura review-study score projects plan.json registry.json submissions.json \
  --study-id "$STUDY_ID" --evidence-id "$EVIDENCE_ID" --trusted-code --output report.json
```

The score command reconstructs issued inputs and replays the controls and all submissions. Missing, extra, malformed, out-of-order or conflicting records block a complete report. Never remove an unsuccessful case to obtain a score. Keep incomplete trials and report the gap. Hashes bind content relative to retained pins. They cannot authenticate workers, prove access separation or attest timing.

- Each review pays for the first answer and its own revision. Durations round up to milliseconds per stage. Exceeding a cap in either stage forfeits the full solve even if all methods pass.
- In totals, repaired and broken_controls compare with the historical original. Gained and lost compare with the unaided answer. Over-budget methods still appear in the raw counts.
- In peer_vs_solo and cohorts, team is the unassisted peer. Wins and losses count full solves. A strict lead is required in every registered cohort. Guided is measured separately against the peer without advice.
- Correct first answers leave no room to increase full solves. A tie does not establish a coaching benefit. Wall time and output size do not measure equal inference cost.

For a complete runnable example, see [the synthetic CLI trial](../tests/test_review_study.py). The [earlier comparison](decisions.md) remains available for scoring operator-supplied outcomes.

## Investigate a newly discovered failure

Keep new checks outside the registered case directories. After reviewing the additional test code, run it against the same study and name the affected case.

```sh
aura review-study challenge projects plan.json registry.json submissions.json east extra.py \
  --study-id "$STUDY_ID" --evidence-id "$EVIDENCE_ID" --report-id "$REPORT_ID" \
  --trusted-code --output follow-up.json
```

The original score must reproduce and the historical fix must pass the additional suite. A previously solved submission that fails a new check produces HOLD and exit 1. Keep it out of delivery. NO_NEW_LOSS means no previously completed solution failed these particular checks. Invalid evidence stops the command with exit 2. The new finding is bound to the original report and stored separately. It cannot change who won the original trial. Future repairs need their own evidence.
