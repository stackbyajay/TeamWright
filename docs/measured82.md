# Measured PCM16 diagnosis

This version repeats one known failure on a trusted local host. The goal is to distinguish what the code does from the required behavior. The expected result of a repair is a poor prediction of the original faulty code.

## Evidence path

Opt into v2 in the assignment design and include the trace constraint in the approved scope. The scheduler reserves two calls per module and one onboarding call outside the graph. A second call requires a public error. Original v1 designs keep their old packets and checks.

The host inspects proposed functions and an independent program checks them. After both helpers pass, the separate measurement process loads their exact bytes and the unchanged scanner. It records the extracted signals, helper returns and final positions during one execution. The tool supports complete PCM16 frames from one to 32 channels. The assignment limits its outgoing evidence to one known stereo example. The checker rejects changes to the sample vector, sources, order or values. The worker sees the original scanner and helper sources, one measured position and a row for every hit. The remaining actual positions are withheld. The trace hashes travel in the worker receipt.

The response adds a rule in i, channels and channel. It is parsed as a short integer polynomial using addition, subtraction and multiplication. It is never evaluated as Python code. The verifier compares its coefficients exactly. Matching the stereo points alone is insufficient. The measured outputs, proposed mechanism, first mismatch, desired value and separate probe must agree. Retain each diagnosis response and the rule in the reviewed sidecar. Project only the five original fields to diagnosis.py. The correction check protects previously correct event positions, lengths and consistency checks.

The ordinary repair task receives the verified five-field diagnosis and both helpers. Its independent checks test actual helper influence. They cannot prove internal reliance on the diagnosis. The arithmetic is visible in the supplied source. This task measures tracing and correction on a known example. Autonomous fault discovery and transfer to a new project still need tests.

## Reproduce

Run the source tests with Python 3.12 on Linux.

```sh
python3 -B -m unittest tests.test_trace82 tests.test_predict81
```

The complete evidence bundle includes the separate verifier, runner and reviews. Its replay does not contact any provider. Inspect source before running the bundle in a trusted, isolated workspace. The short-lived measurement process executes reviewed Python and is not a general sandbox.
