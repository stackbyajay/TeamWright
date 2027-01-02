# Comparing team delivery with a solo engineer

Use this offline exercise to ask whether changing the division of work or combining independent proposals improves the final application. The design adapts [Swarm](https://github.com/cursor/plugins/blob/3f7f415a493a0d5d42c8a178469f0146e8e7f6a1/pstack/skills/swarm/SKILL.md) and [Arena](https://github.com/cursor/plugins/blob/3f7f415a493a0d5d42c8a178469f0146e8e7f6a1/pstack/skills/arena/SKILL.md). The Python implementation needs no plugin, model key, provider, database or service. An operator handles assignments, private files and clocks.

For a self-contained demonstration in a trusted Linux checkout, run the following command.

```sh
python3 -BS -m unittest -v tests.test_arena.ArenaCli
```

The [example](../tests/test_arena.py) builds two deliberately small projects in temporary directories. Proposal X breaks B and proposal Y breaks A. Both fail in isolation. The selected assembly passes, as does the solo revision. These seeded examples demonstrate the mechanism only.

## Before anyone sees a project

Prepare two to sixteen distinct projects across at least two cohorts. Keep all material outside the source tree. Each project directory contains public/brief.md, public/test_public.py, private/test_hidden.py, private/test_join.py and private/reference.py. Suites use unittest and import solution. Use classes A, B, C and D for public methods. The join suite must exercise the combined result and detect the loss of each function. In addition to reference and null controls, test that changing each helper's result changes the final answer on a real input.

Store a JSON plan like the following, replacing the example identifiers and allowances. Label a baseline human only when an independent person selected the splits before seeing the agent choices. Preserve the evidence separately.

```json
{
  "campaign": "comparison-01", "baseline": "fixed", "max_ms": 300000, "max_bytes": 16000,
  "cases": [
    {"case":"east","cohort":"first","names":["low","mid","high","total"],"split":["AB","CD"]},
    {"case":"west","cohort":"second","names":["low","mid","high","total"],"split":["AB","CD"]}
  ]
}
```

Review all local code before allowing execution. The trial sandbox is for trusted inputs. Maintain separate private storage, a common clock, externally retained IDs and independent worker identities. A digest detects changes relative to the retained copy. It cannot attest to the worker, model, timing, secrecy or independence of the work.

## Dispatch and retain first responses

Run from the private exercise directory with the installed CLI. At each step retain the emitted ID outside the writer's control. Here STUDY is the registry's study_id and PACKET is packet_id from the issued task. START and END are positive nanosecond timestamps around the entire assignment.

```sh
aura arena freeze projects plan.json --trusted-code --output registry.json
aura arena issue projects registry.json east author --study-id "$STUDY" --output packet.json
aura arena record packet.json solution.py --packet-id "$PACKET" --worker east-author \
    --start-ns "$START" --end-ns "$END" --output author.json
```

Give each worker only the corresponding task. A code response contains the requested top-level Python function definitions in plain UTF-8. Keep imports local, defaults literal and annotations simple. No top-level setup, decorators or additional definitions. Use distinct participants across all projects, except the solo engineer revises their own work.

| Arm | Roles in order | Input to later roles |
|---|---|---|
| Solo | author, revision | Author's complete first answer |
| Baseline | left and right | Two functions each from the registered split |
| Swarm | planner, then one and two | Two functions each from the planner's split |
| Arena | x and y, then judge1 and judge2 | Both complete proposals with author IDs omitted and order reversed for the second reviewer |

The planner submits JSON such as `{"groups":["AC","BD"],"why":"Keep each calculation with its data reader."}`. Each judge submits four entries keyed A through D. Each entry has a pick of first, second or tie, plus a one-line why. Preserve losing submissions, ties and reasons. For dependent tasks store a JSON object keyed by the required parent roles with the complete receipts as values. Use author for revision, planner for one and two, and both x and y for either judge.

```sh
aura arena seal parents.json
aura arena issue projects registry.json east revision --study-id "$STUDY" \
    --parents parents.json --parents-id "$PARENTS" --output revision-packet.json
```

Use the evidence_id returned by seal for PARENTS. Record the remaining tasks the same way. Keep one object per case keyed by all eleven role names in records.json. A rejected parent cannot be used to issue children. Retain the rejection and stop that comparison. Do not invent downstream submissions.

## Select before grading

```sh
aura arena seal records.json
aura arena select projects registry.json records.json --study-id "$STUDY" \
    --evidence-id "$EVIDENCE" --trusted-code --output selection.json
aura arena score projects plan.json registry.json records.json --study-id "$STUDY" \
    --evidence-id "$EVIDENCE" --selection-id "$SELECTION" --trusted-code --output report.json
```

EVIDENCE comes from the records seal. Retain SELECTION from selection_id before scoring. Public passes per function take priority, followed by votes, then X for A and C or Y for B and D. Each whole function has a source digest and receipt. The selection binds the public method outcomes. Scoring repeats selection and controls before checking original proposals and final assemblies on public, private and integration suites. Stable results are required.

Each arm has the same per-project ceiling on total submitted UTF-8 bytes and summed worker milliseconds rounded up per role, including planning, revisions, discarded proposals and reviews. Parallel work counts in full. The report also records elapsed span. Deterministic assembly and grading are separate. These limits cannot establish equal inference tokens, compute, monetary cost or model identity.

A solved project passes every suite within both limits. A completed comparison can include failing projects. Pairwise results show wins, losses and ties by cohort. Exit 0 means the operation completed. Exit 1 records a hold, including invalid terminal submissions. Retain the first record and keep diagnostic results unranked. Exit 2 signals an invalid request, missing evidence or verification error. Keep later corrections separate. No score grants release or merge approval.

## Pilot outcome

Seven out of eight final applications passed all 37 checks each. One Swarm response was syntactically invalid and had to be reconstructed after a worker edit. The original comparison remains unranked. Arena matched one whole candidate and solo on both exercises, with more aggregate worker time. The fixed split leaves the blind human comparison open. See the [checklist](adoption-checklist.md) for what remains to be demonstrated.

A later human split assigned A with C and B with D. Four fresh contributors built two passing assemblies under the same limits on the same tasks. The planner had already committed its choices. The human response came after preliminary feedback, so this remains a separate observation. A syntax error in a submission cannot tell us which division of work is better.
