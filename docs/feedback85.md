# TeamWright 0.8.5 · Repair feedback on an existing draft

The input under examples/feedback85 is the failed first integration attempt from 0.8.4. It deliberately retains the defect. Its two helpers were already approved. The supplied file reader and writer stay fixed. The only editable file is encode_rows.py. The experiment uses one existing queue, claim and independent join per attempt.

The standard request reproduces the earlier correction prompt byte for byte, including the actual and required output. The alternative runs a public batch and its individual rows through the inspected draft. A recording wrapper captures each packer input and checks the relationship of the returns to the emitted bytes. Both runners measure the same input. Only the alternative shows these extra observations. It receives no reference code, private examples or repair instructions beyond the common contract.

Use a fresh local Ollama Qwen2.5-Coder 7B server for each attempt. Allow one request with up to 3,584 input tokens and 512 output tokens, 300 seconds per request and 420 seconds including measurement, inspection and verification. Charge attempted calls even on provider failure. A failure closes the attempt. No inference is required for replay.

The acceptance panel and private review scripts live in the separate evaluation archive. The verifier checks exact bytes, unchanged inputs, helper calls and responses to changing helper outputs, loss of previously correct cases, silent pixel errors, and valid and malformed file handling. The file command checks length and padding. These do not suffice to establish pixel accuracy. Only the independent oracle can confirm the output on the selected cases.

Run the offline source checks from the repository root with `python3 -B -m unittest tests.test_feedback85`. Results on this known case cannot establish transfer to another project or an advantage from adding more agents.
