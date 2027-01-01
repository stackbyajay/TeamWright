# Local comparison of row answers and a position calculator

The worker sees one row per PCM period, with the period number, start, local hit, faulty result and required result. Two existing helper implementations are frozen along with the faulty consumer, a main recording and a second recording. The worker never sees the answer key or the expected output for the second recording.

## The two tasks

One program computes a short tail's starting offset from its current length. The other shifts a hit at the start of a period back by one sample. These controlled faults use the same Python interface. Both require clipping on magnitude, preserving short periods, integer indices starting at zero and −1 for a clean period.

In the rows arm, Ollama returns the cause, first incorrect period, local hit, required recording position and a second prediction. In the tool arm, Ollama returns the cause and an expression for nonnegative hit positions. The calculator runs the proposed expression on the recording inputs, reusing the approved splitter and detector. It locates the first disagreement with the original faulty results and evaluates the first hit in the last period of the second input. It has no access to the required column or hidden answers. An independent check then compares all five fields. The two formats place different demands on the worker. Report the calculator's work separately from model answers.

## What a rule may contain

Allowed names are `i`, `width`, `size` and `local`. The grammar permits zero, one, parentheses and the binary operators +, − and *. The parser bounds the input to 96 ASCII characters, 15 operands and operators combined and total degree at most two. It converts accepted expressions to a small arithmetic stack. The system never calls Python eval or exec on the rule. Clean periods follow the fixed −1 contract. Only the two reviewed, pinned helper sources and built-in faulty programs execute directly.

The model can match both examples accidentally. A second check compares the rule with the required absolute position on a Cartesian grid with three distinct values for each input, 81 points altogether. Each difference has degree at most two in each variable, so agreement on that product grid establishes equality over integer inputs within this grammar. A separate review expands the coefficients. A correct rule alone cannot approve a wrong cause.

## Calls and evidence

The approved route is one local Ollama Qwen2.5-Coder 7B model in a single session with cloud disabled. Each request starts a fresh chat. The four diagnoses run in the order x rows, x tool, y tool, y rows. Repair is eligible only after all four decisions are recorded. Each qualifying arm gets one matching, format-neutral repair request for that case. No retries or unused-budget transfers. Every request has at most 512 generated tokens, 4,096 context slots and 300 seconds. A request is reserved before transmission. Limits and incomplete measurements are recorded separately from answer quality.

Repair code is retained for operator inspection. Only source digests confirmed after inspection can enter the isolated evaluators. The earlier 15-check integration evaluator, per-period interventions, both public inputs, a separate frozen set with regression accounting, and independent reviews determine acceptance. These are single-host controlled experiments. A correct result here alone cannot qualify general multi-agent delivery or deployment.

Use `python3 -B -m unittest tests.test_trace67` for standalone fixture checks. The separate evidence package supports offline replay. Neither command needs a model. New collection requires an explicit operator decision and a fresh, agreed scope.
