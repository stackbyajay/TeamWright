# TeamWright v0.8.8 · Measured helper results

The workbench runs the approved threshold and packing functions on the same two public rows. It records the exact arguments and returns before dispatch and provides them as observations to a single local worker. The worker supplies only `encode_row(row, cutoff)`. The manager checks the stored trace against fresh helper results before dispatch, after inspection and before export.

The live path permits one Qwen2.5-Coder 7B request with 384 generated tokens, 4,096 tokens overall and 300 seconds for the provider inside a 420-second workflow. There is no worker prediction request, retry, coordinator code repair or fallback. A failed or incomplete attempt cannot deliver a product.

The fixed v0.8.7 adapter calls the inspected function exactly once per row. The public check records the actual threshold and packer calls and returns. The approved independent verifier checks all image results, both helpers, call arguments, changed helper outputs and file behavior. Queue verification and the final join must pass before the workflow can export the four files for independent review.

This is a test of assisted implementation on a known case. The coordinator supplies the task split, previously verified helpers and row traversal. Success here cannot establish independent decomposition or transfer to another task. The previous prediction experiment remains reproducible with its own entry point.

Run `python3 -B -m unittest -b tests.test_row88 tests.test_row87` for the offline checks.
