# Schedule PCM packets at a fractional frame rate

A 44,100 Hz stream needs 44.1 frames per 1 ms packet on average.
Frames are indivisible. With a clock starting at zero, the first nine
packets each carry 44 frames and the tenth carries 45. At four bytes
per frame this means nine payloads of 176 bytes followed by 180 bytes.

The `boundary` task counts completed frames by rounding down the exact
elapsed frame count. After its checks pass, `packet` computes payload
size by differencing successive frame boundaries and multiplying by
bytes per frame. Each module is checked in isolation, then together.
The 19 checks include idle packet intervals, long-running clocks and
total byte counts over partial and whole seconds.

## How the local agents work

These deterministic adapters under `tools/clock_agents/` use Python's
standard library. The coordinator supplies one public JSON packet per
process. They need no model, private tests or reference implementation.

- `develop.py` tries at most five arithmetic mutations. It chooses the first
  expression that matches literal examples in the public tests and any
  counterexample in the review feedback.
- `review_code.py` compares syntax trees and checks that changes preserve
  signatures and guards, staying within a restricted integer expression.
- `review_tests.py` compares the proposed arithmetic with an independent
  remainder accumulator over 32 ticks at each of three clock ratios.
  Both reviewers inspect the source without importing or running it.

The first rounding edit fits the published examples but counts 221 frames
at tick 5 instead of 220. The reviewer supplies this counterexample, so
the second search can reject the initial fit. Give the exercise a budget
of two attempts per task to see the correction. The example demonstrates
coordination and a small search over arithmetic edits. It measures neither
general coding ability nor real-time audio performance.
