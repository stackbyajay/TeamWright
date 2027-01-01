# Paired diagnosis experiment, version 0.6.2

This is a small, controlled experiment on three newly written Python functions. Each has one seeded fault. They represent rolling signal energy, pulse grouping and rate-limited motion. They do not measure performance across arbitrary repositories, naturally occurring bugs, or whole teams.

## What changes between the two runs?

Every diagnosis sees the specification, numbered source, one input, four possible explanations and three other inputs. The trace condition adds the measured and required lists, the first differing zero-based tick and the two values there. The plain condition omits that block. Both must identify the source line and explanation and predict which additional input fails. Knowing the first wrong value alone cannot satisfy the gate. An operation can corrupt state several ticks before its effect becomes visible.

Each project starts once in each condition, in the same order for every model. Plain goes first for energy and slew, trace goes first for pulses. One message is sent at a time without conversation history. Prompt caching may affect runtime. A correct diagnosis unlocks one full-function replacement. Given the same verified answer, repair prompts are byte-identical. No retries, partial credit for repair or cross-condition transfer. The provider receives neither the answer commitment nor the withheld tests. A trusted collector operator could enumerate the small answer space, so honest operation is required.

## Limits and decisions

| Stage | Maximum input | Maximum generated | Maximum seconds |
| --- | ---: | ---: | ---: |
| Diagnosis | 3,072 | 256 | 300 |
| Repair after verification | 3,072 | 512 | 600 |

The same ceilings cover each project, condition and model. A maximum of twelve requests per model allows 36,864 input tokens and 4,608 generated tokens, including reported thought tokens. Actual usage depends on verified diagnoses. Equal ceilings do not imply equal tokenisation or spend. The Gemini budget is unique to this approved run and expires after one attempt. The operator must check the job reservation across machines before starting. The collector prevents reusing the same directory, but cannot enforce a global reservation across copies.

[Limit handling](limit-handling.md) records flags and continues eligible work. A discarded request still counts. A rejected diagnosis or skipped dispatch cannot count as a repair. A paid timeout with unknown usage blocks further spending. Never repeat this job to fill a missing cell.

## Offline verification

Use a trusted Linux host with Python 3.11 or later and libseccomp. From the source directory inside the owner evidence package, reconstruct the public packet into a new file. The private fixture must match the SHA-256 pinned in the judge. Keep private fixtures, judge and review scripts away from collection hosts.

```sh
scratch=$(mktemp -d)
python3 -IBS tools/judge62.py prepare "$scratch/public.json" --private ../validation/private.json
cmp "$scratch/public.json" ../evidence/public.json
mode=3b
python3 -IBS tools/judge62.py grade ../evidence/public.json --private ../validation/private.json \
  --mode "$mode" --folder "../evidence/$mode" --closure "$(cat ../logs/$mode.txt)"
```

Use the external closure recorded at collection time. A digest stored only with the records cannot authenticate their origin. The private judge reconstructs both conditions and verifies the full ledger before scoring. Each original and submitted program runs in a constrained child. The judge checks six public and eighteen withheld cases per project. It keeps a replacement only if every case passes and no earlier pass is lost. Unavailable repairs leave the original selected. Report diagnoses, dispatches and fully repaired functions separately out of three in each condition. Treat these results as paired observations. This design neither tests unrestricted root-cause explanation nor establishes that traces generally improve repair.
