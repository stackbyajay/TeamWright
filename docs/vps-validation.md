# Validate a checkout on a Linux VPS

Run the offline checks first. Use a non-production working directory with a fresh checkout of the exact revision under review, Python 3.11 or later, Make and a C17 compiler. Read external proposals before executing them. Use an isolated disposable environment when the work is untrusted.

## Offline checks

From the checkout root, capture the actual commit and interpreter version. Choose a temporary folder for all state. These commands do not request a model response.

```sh
set -eu
git rev-parse HEAD
git status --short
python3 --version
work=$(mktemp -d)
python3 -B -m unittest discover -v
python3 -B -m aura design examples/fieldlog/design.json
python3 -B -m aura design examples/fieldlog/design.json --budget 55
python3 -B -m aura demo "$work/pcm"
python3 -B -m aura audit "$work/pcm" examples/pcm --rerun-trusted-code
git status --short
```

Expect the default plan to select two slots. The 55-minute version should require revision. The demo uses stored fixture code and a simulated approval. Look for the reported replay verdict. Record failures and skips separately. Preserve the actual command and first failing assertion, where applicable.

## Optional Gemini validation

Use the [published profile example](hosted-profiles.toml) for Google's [OpenAI-compatible endpoint](https://ai.google.dev/gemini-api/docs/openai). This profile expects an authorised model identifier and an existing environment variable named `GEMINI_API_KEY` in the provider process. Never include a key in a file, transcript, issue, command argument or review comment. Run candidate tests separately from the model process and its credentials.

First set `GEMINI_MODEL` to an allowed identifier. Run the following offline check from the environment that has access to the existing provider configuration. It reports configuration and key presence only. It cannot verify a subscription, service availability or a model response.

```sh
python3 -B -m aura doctor --config docs/hosted-profiles.toml --profile gemini --model "$GEMINI_MODEL"
```

A live call can incur cost and transmit the supplied public input. Obtain agreement on the model, work, request count, timeout and spend before invoking it. One optional advisory check uses the public description below. The advisory command below requests one draft. It caps the request at 1,024 output tokens and 600 seconds even though the sample profile allows 900 seconds. A client timeout cannot guarantee the provider has stopped processing.

```sh
python3 -B -m aura design --goal "Plan two Python modules. In pcm_size.py compute the byte length of interleaved stereo S16_LE frames. In periods.py count complete periods given elapsed frames and a positive period size. Use whole numbers and reject negative counts. No device access." --config docs/hosted-profiles.toml --profile gemini --model "$GEMINI_MODEL"
```

A valid advisory draft needs two independent write targets and no dispatch. Reject an unrelated split or invented requirement. A planning response is distinct from an engineering solution. For a coding assessment, prepare independent held-out tests and a separately approved run. Keep all generated text unchanged. Stop after the agreed attempt budget. Never report a provider timeout or a missing check as success.

## Report

Return the revision, OS and Python version, passed/failed/skipped counts, selected worker caps, demo and audit verdicts, and the state of the optional hosted check. If approved and attempted, include the requested and returned model identifiers, elapsed time, number of calls and observed usage where available. Mark unknown cost or unavailable usage as unknown. Do not return raw environment dumps or private materials.
