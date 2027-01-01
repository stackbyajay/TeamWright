# PCM16 frame reporting on the local workforce

A full-scale sample reaches one of the two representable signed 16-bit endpoints, −32768 or 32767. A full-scale sample alone cannot establish that acoustic clipping occurred. The diagnostic reports digital endpoints. Frame zero contains the first sample of every channel. A stereo capture with a full-scale left sample in frame 1 and right samples in frames 0 and 2 must report [[1], [0, 2]]. Interleaved indices [[2], [1, 5]] would send a recording engineer to the wrong positions.

## Scope and ownership

The local project is a purpose-built repair exercise feeding a usable WAV reader. The starter faults are deliberate. The host supplies the WAV container parser, checked test expectations, input and output contracts, and the module graph. The manager derives assignment order and holds dependent tasks. A single locally enrolled provider serves four separate tickets. A verified output is delivered to the next worker as read-only source. Each worker controls only its declared module.

| Ticket | Module | Contract |
|---|---|---|
| a | channel_samples.py | Return one channel for a complete interleaved buffer, including non-stereo recordings. |
| b | rail_frames.py | Find every signed endpoint and exclude values just inside the endpoints. |
| c | diagnosis.py | Identify the faulty operation, localize an observed mismatch and predict a second position. |
| d | scan_rails.py | Use the two approved functions to produce one frame list for every channel. |

The existing diagnosis record uses block for the channel number and local for the reported value. The record is treated as data. Both the private suite and the queue must confirm the diagnosis before releasing the repair. The evaluation keeps private tests separate from the worker packet. The final suite replaces each helper result for each channel in a three-channel example and checks the precise effect on the report.

## Run the independent checks

Run the following in an isolated checkout containing only reviewed code.

```sh
python3 -B -m unittest tests.test_wav80
python3 -B -m tools.demo80
```

The demonstration is an offline positive control. It temporarily uses a custom provider with a fixed reference. It cannot issue a real request. A negative test checks that a wrong diagnosis prevents the repair ticket from being dispatched. For an approved live mission the ordinary provider path uses a loopback Ollama profile and the operator agreement. Review the returned text before queue tests execute it. The regular Python test host is a trusted runtime.

## Command line product

From the delivered product folder, run the following with Python 3.11 or newer.

```sh
python3 -B scan_wav.py capture.wav
```

The scanner reads uncompressed, little-endian RIFF PCM16 with 1–32 channels, a 1–384000 Hz integer rate, complete frames and one data chunk after the format. The file limit is 16 MiB. Extensible, compressed, floating-point and RF64 inputs are unsupported. Errors go to standard error with status 2. The output is a single JSON object. Reported positions are zero-based frame numbers, one list per channel. Divide a position by sample_rate for seconds. Memory includes the decoded input and all reported positions. The wrapper processes groups of 4096 frames, keeping the absolute frame origin across boundaries.

The owner retains release authority. This exercise cannot qualify real-time audio operation, arbitrary repositories, multi-host scheduling, autonomous goal decomposition or a repeatable team advantage.
