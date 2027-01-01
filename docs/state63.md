# Verified state diagnosis in 0.6.3

A program can corrupt its state while still returning the right value. This experiment measures whether seeing additional executions helps a local model identify the first incorrect post-tick state and then fix the program. It is a standalone study on three new, controlled, single-fault functions. It does not establish performance on naturally occurring failures or full repositories.

## Paired conditions

The main input, numbered source, specification, actual and required output lists, cause choices and extra inputs are identical in both conditions. The prediction condition provides only the inputs for the three extra runs. The tool condition also gives their actual and required output lists and a comparison of those lists. Output PASS can coexist with an incorrect internal state. The judge runs the same extra probes for both conditions before the study.

Each worker must supply the same five fields. Source line numbers start at one. Ticks start at zero. The cause is a choice among four explanations. The tick, observed value and expected value describe the first wrong state at the end of a loop iteration on the main input. They describe the named variable, even when the output is still correct. Changing to an easier answer format in only one condition would confound the comparison.

The judge observes stock in tank, run in streak and remaining in lockout. It records a separate state sequence by appending the variable after the original output in a fixed, reviewed loop. It confirms the original output is preserved, verifies a single additional output failure per task and checks that a one-line intervention restores outputs and state. Only the original programs and reviewed controls are instrumented this way. The observer is specific to these loop shapes.

## Collection and repair

Each local profile gets six diagnoses in the same fixed order. Prediction comes first for two projects and tool evidence comes first for one. Both conditions have identical allowances per project. Each request has one user message and no conversation history. A verified diagnosis allows a single full-function replacement using a byte-identical prompt across conditions. No retry, substitute, paid provider or deployment is part of this job.

| Stage | Input tokens | Generated tokens | Seconds |
| --- | ---: | ---: | ---: |
| Diagnosis | 3,072 | 256 | 300 |
| Repair | 3,072 | 512 | 600 |

The limits are ceilings. The job reserves at most twelve requests per profile, including conditional repairs. Known excesses and incomplete responses are discarded and recorded. An exact limit with a complete reply can proceed through normal checks. A provider hold is distinct from a skipped stage. See [limit handling](limit-handling.md).

An independent grader reconstructs the packet and replays each sealed ledger. A separate strict comparison of the typed JSON fields checks the gate. Every attempted repair must pass six public and eighteen withheld examples without regressing earlier passes. Original passes are reported separately. An unavailable repair retains the original. Zero attempts means repair quality is unmeasured. A non-passing answer still contributes to the denominator.

## Reproduce without inference

On Linux with Python 3.12 and libseccomp, from the source directory in the private evidence package, use the following commands. Supply a closure previously obtained independently of the records. Keep the private fixtures and judge off collection hosts.

```sh
tmp=$(mktemp -d)
python3 -IBS tools/judge63.py prepare "$tmp/public.json" --private ../validation/private.json
cmp "$tmp/public.json" ../evidence/public.json
for mode in 3b 7b
do
  python3 -IBS tools/judge63.py grade ../evidence/public.json --private ../validation/private.json \
    --mode "$mode" --folder "../evidence/$mode" --closure "$(cat ../logs/$mode.txt)" \
    | cmp - "../evidence/$mode-grade.json"
done
```

The published packet contains commitments to a small answer space. Trusted operators are necessary. A local digest establishes consistency with an external copy and cannot independently authenticate the origin of the replies. All three main failures have the same two-tick delay, so this trial cannot test variation in delay. Earlier studies use different programs and answer fields. Compare only the paired conditions within this study.
