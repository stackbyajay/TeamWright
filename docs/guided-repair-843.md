# Reproduce and verify a bounded repair

Use this optional offline tool for a reviewed Python function named `solve`
that takes one to four positional integer arguments and returns an integer.
An operator supplies an approved draft, a proposed answer and two sets of
trusted public examples. The second set sweeps boundaries that could disprove
a proposed fix. Keep the hidden cases and their independently calculated
answers outside the public packet. Freeze all expectations before dispatch.

## Run a small example

From a clean checkout on a supported Linux host with the existing trial sandbox,
create `packet.json` in a disposable directory outside the repository.

```json
{
  "draft": "def solve(x): return x - 1",
  "proposal": "def solve(x): return x",
  "public": [[[8], 9]],
  "probes": [[[0], 1], [[-3], -2]]
}
```

The verifier holds this example's private cases in a separate `hidden.json`.

```json
[[[10], 11], [[-7], -6]]
```

Set `WORK` to the exercise directory. Use unique filenames for each attempt.
The following helper prints the project's canonical JSON digest. Pin the hidden
ID before selection and have the verifier retain both IDs outside the writer's
control. The command assumes the operator has reviewed and authorised the inputs.

```sh
json_id() {
  python3 -BS -c 'import json,sys; from aura.engineering import digest,unique_object; print(digest(json.load(sys.stdin,object_pairs_hook=unique_object)))' < "$1"
}
hidden_id=$(json_id "$WORK/hidden.json")
python3 -BS -m aura.guided_repair "$WORK/packet.json" --trusted-code > "$WORK/receipt.json"
receipt_id=$(json_id "$WORK/receipt.json")
python3 -BS -m aura.guided_repair "$WORK/packet.json" --trusted-code \
  --verify "$WORK/receipt.json" "$receipt_id" "$WORK/hidden.json" "$hidden_id"
```

Selection returns `PUBLIC_ONLY` or `HOLD`. In the example it reproduces the
wrong output of -1 for zero, emits the executable counterexample
`assert solve(0) == 1` and proposes changing the subtraction to addition.
Verification repeats the public decision against the external pin, rejects
overlapping private inputs and runs the selected source twice on the held-out
set. Only this second command can report `PASS`. A hold or invalid request
exits 2. Keep the first attempt, including failures. Never feed a hidden answer
back to selection or treat the same exercise as fresh after private scoring.

## Decision rules

* Each candidate runs twice in separate instances of the existing offline
  sandbox. Only argument lists reach the runner. The observer compares exact
  integer results outside the sandbox. A boolean return, exception, malformed
  receipt, missing observation or disagreement cannot count as a correct answer.
* Keep a draft that passes all public cases. Otherwise record the failing
  example with the smallest sum of absolute inputs, breaking ties by argument
  order. This minimum is relative to the supplied table. The program does
  not derive an oracle from a candidate.
* Use a passing proposal first. On failure, search the original draft for a
  single comparison boundary, equality or addition/subtraction flip. Keep exact
  source hashes and observations for every attempted edit. The limit of 16
  applies to the entire search. Unsupported, oversized, absent or ambiguous
  repairs stay on hold. The verifier does not edit a candidate.
* Inputs use UTF-8, bounded integer arithmetic, plain assignments and
  conditionals. Only calls to abs, int, min and max are permitted. There are
  no imports, loops, decorators, annotations or extra functions. Use at most
  64 distinct rows per set. Source length is limited to 4,096 bytes per answer.
  No privileged mode or unsandboxed fallback is provided. This is a trusted
  toy repair workflow, with no independent host attestation.

## Fresh local comparison on 2 January 2027

The [two earlier prompt-based studies](fresh-comparison-842.md) remain on hold.
This separate study changes the workflow by adding deterministic operator
search after a failed public check. It used 12 fresh, synthetic integer tasks.
Each group included two correct drafts, two single-operator defects and two
other defects. The fixture author checked all 55 examples, 134 public probes
and 384 private answers by a second calculation. Every flawed draft failed
at least one check in each partition. The split and decision rule were fixed
before inference. All selections were sealed before scoring.

Both arms had the same prompts, local Qwen2.5-Coder-1.5B-Instruct Q4_K_M
model, temperature zero, one call per task, 384 generated tokens, 2,048 total
tokens and 90 seconds through selection. Order alternated. Neither arm retried.
Both preserved passing drafts and accepted passing proposals. Only the guided
arm searched the original draft. The separate scorer repeated every selection
and checked both the selected code and the original model answers. Holds count
as unsolved. Each group required more full solves and more weak-draft repairs
than both raw responses and the guarded baseline, with no lost control and a
verified gain from a unique edit.

| Group | Baseline | With search | Weak drafts fixed by search | Correct drafts retained |
|---|---:|---:|---:|---:|
| Audio and embedded arithmetic | 2/6 | 4/6 | 2/4 | 2/2 |
| General data processing | 2/6 | 4/6 | 2/4 | 2/2 |

TW1 met this scoped criterion. In all 12 pairs the raw model code matched
byte for byte. Per arm, four responses passed, seven were wrong and one was
invalid source. Neither raw model arm repaired a weak draft. The guided
workflow recovered four defects with 19 total operator variants. Four other
defects remained on hold, including a layout transformation, signed decoding,
a calendar rule and duplicate ranks. Each arm consumed 4,832 tokens. Aggregate
time through selection was 60.37 seconds for the baseline and 62.45 seconds
for guided work. Hidden scoring and review are separate. No hosted model calls
or charges were incurred.

This is evidence of a useful deterministic tool on a deliberately mixed,
small set. It cannot establish broader coding ability, an advantage from
team formation, general coaching transfer or the future 30-task benchmark.
Separate accounting and technical reviews matched all 24 execution records
and checked all four controls in every arm. The private study scorer's
automatic control gate covers the guided selection. The independent audit
also enforces the broader all-arms rule. A second judge replayed the selected
sources in both forward and reversed case order. There were no discrepancies.

PS3 still needs an independent human split before the planner chooses.
The architecture ledger stays unchanged. Private evidence includes the
fixtures, attempts, scripts and commitments.

| Evidence | SHA-256 |
|---|---|
| Frozen task file | `12b6886be9fe2c07c210fa2afba32c7b928e69527aa28333af8e36b5cc4fb122` |
| Trial registry | `b6a13569235735dfd996a848da9158d37a36d8a077f491bdc4a2936545451514` |
| Sealed selections | `2c9d1a75a7cd28657b317f1ac041709a81e4e4781671f0689c5f41ce15b99821` |
