# TeamWright v0.8.7 · Single-row implementation

One local worker predicts the packer arguments and bytes for the public rows. The runner compares its answer with the exact verified helper results. Only a correct prediction allows a second request for one Python function, `encode_row(row, cutoff)`. The two requests share one job, one 420-second clock, 4,096 combined tokens and 512 generated tokens. The individual ceilings are 128 and 384 generated tokens, with at most 300 seconds for either request. No further attempt is allowed.

The adapter embeds the inspected function by indentation, checks its Python syntax tree and calls it once per input row. It concatenates the returned bytes in input order. The worker owns threshold and packer calls within a row. The adapter owns the boundary between rows. The worker sees the verified helpers and the public task contract. The earlier faulty source and private tests stay outside the prompt.

The public test compares the recorded packer arguments, observed returns, exported bytes and original prediction. A candidate must then pass the unchanged independent verification suite, queue checks, integration and exact file checks before it is eligible for review. Only inspected code may run on this trusted host. The private evaluation package holds the run decisions.

A successful converter demonstrates a combined result on a known problem. The earlier full-image task had a different scope and a single prompt. This comparison cannot establish independent model repair, autonomous task decomposition, transfer or a general team advantage.

Run `python3 -B -m unittest -b tests.test_row87` for the offline tests.
