# A verified repair handoff for PCM positions

Use a single diagnosis to compare two repair workflows on the same failure. This is a local Python exercise on one audio interface. Both workers receive the same code, frozen helpers, five verified fields, rule for nonnegative hits and boundary requirements.

## Diagnosis

The measured failures double the within-period offset or omit the start of the period. The worker selects a description and supplies the corrected arithmetic rule. Seed 68 shuffles the four possible descriptions for each case in both the prompt and the response schema. The first option happens to be the same on both cases. The correct options are in different positions.

The existing restricted calculator derives the first disagreement, local hit, corrected recording index and prediction on a second recording. An algebraic check rejects rules that happen to match the examples. The cause and all four positions must also agree with the independent answer file. The two position calculators for the assignment never run the rule as Python.

## Handoff and repair

A passing diagnosis creates a record tied to the plan, case, intended recipients, returned expression, observations and three original receipt digests. The in-memory checker only validates internal consistency. Before releasing a repair and during replay, the collector rebuilds the record from the original diagnosis request, response and meter. The grader compares the exact assembled source with separately inspected bytes before allowing evaluation.

- A constrained worker returns only the verified expression. TeamWright requires the same parsed operands and operations and replaces the nonnegative hit expression in the faulty source. Parentheses preserve grouping. The word size is bound to the length of the current block. The existing clean-period branch stays intact.
- A free worker returns the complete corrected function. The system preserves the submitted source unchanged.

A hit at offset zero belongs at the start of the period. A clean period must remain −1. The project evaluator checks both helpers, the consumer, both assignment recordings and the effects of changing helper results. Longer sequences exercise up to 41 consecutive periods. Sampling can miss behavior outside the probe set.

One local Qwen2.5-Coder 7B diagnosis per fault is shared across the methods. Each eligible repair receives its own fresh context. The order of methods reverses between the two faults. All requests have a 4,096-token context, 512 generated tokens and 300 seconds. No retries. Timeouts and length limits are recorded and independent work can continue. The experiment can spend at most six calls. No attempt means conditional success is undefined.

## Checking an explanation

The offline cause checker tests the observed positions against each of four possible arithmetic mistakes. It uses the width, local hits and measured outputs without the answer column. It explicitly distinguishes a unique match, ambiguous evidence, no failure and no matching hypothesis. A counterexample can disprove the selected explanation. The tool cannot change a recorded verdict or grant repair permission.

Run the fixture tests without contacting a provider.

```sh
python3 -B -m unittest tests.test_handoff68
```

On a matching extracted evidence package the following commands reproduce the grading and offline explanations.

```sh
python3 -B -m tools.judge68 ../evidence
python3 -B -m tools.explain68 ../evidence
```
