# Evidence for changing a diagnosis

This version deliberately targets a weak initial ranking. Each of four small tasks has six measurements fitting four specified alternatives. The shortest surviving expression is initially wrong. The alternatives are written for the task and include an exact correction. These cases test selection and handoff under ambiguity. Broad code discovery remains outside the experiment.

## Worker sequence

- Each method gets its own single-attempt mission. The investigator compares the alternatives on an unlabeled finite grid. The fixed policy asks for the first two eligible inputs in a reproducible hash order. The targeted policy chooses an input separating the most previously unseparated pairs among the current leaders. It stops when no such input exists. All inputs exposed by either approach, including a reserved probe, leave the common holdout.
- The investigator submits the observed data under a queue ticket. Public and private checks validate the instrument record. The deterministic worker can claim repair after this handoff. It chooses the highest score, then shortest source, then earliest letter.
- In model missions, a separate diagnosis must pass review first. One local call chooses a provisional interpretation. A second call sees the initial answer and the new observations for only its policy. The revised choice is accepted only if a cited row contradicts the earlier interpretation and supports the replacement, and the replacement fits every new observation. A rejected change retains the initial answer, which still has to pass independent checks.
- The AI writer receives the public measurements and verified interpretation. The hybrid selector receives the same information plus scored expressions in the same letter order. It may copy the diagnosis letter. This is an assisted selection task. It does not demonstrate independent implementation or a multi-model advantage.
- The successor checks approved predecessor bytes and tickets. The independent evaluator scores every legal input before submission to queue QA. The joining tests exercise the repair on actual investigation rows. Only complete, regression-free repairs can reach owner review. The release contains no external deployment step.

## Frozen study and follow-up

The locked trial in `tools/trial75.py` required witness zero for an unchanged answer. This rejected correct decisions when the model cited a real confirming row. The current handoff in `aura/evidence75.py` validates row identity, predicted and measured values and consistency across the whole panel before allowing that citation. The rule for changes remains strict. Use this handoff for new work.

The supplementary check binds each request to a previously unused repair slot and a checked prompt hash. Its fresh queues replay the original investigation and diagnosis records. No second model diagnosis or repeat of an existing repair is allowed. The original experiment, its scores and approved catalog stay sealed. The follow-up has separate inputs, receipts, checks and outcomes. It cannot qualify a new architecture score or establish generalization.

## Reproduction

Within the evidence archive, run `bash replay.sh` at the archive root. It uses recorded local responses and makes no provider calls. From the source directory these commands run targeted checks, validate the available catalog, and check architecture alignment.

```sh
python3 -B -m unittest tests.test_investigation75
python3 -B -m tools.retention75 ../evidence
python3 -B -m tools.supplement75 ../supplement
python3 -B -m tools.lookup75 ../reuse/catalog.json b0982ea8d4dfc7db71801d10c2a80dde7ecb54f21e2de48fb25a289769149e0a stride 7 10 11 94
python3 -B -m tools.alignment ..
```
