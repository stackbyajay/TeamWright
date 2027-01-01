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

## Reporting

Record the Git revision, Python version, commands, counts of passed and skipped tests, and any failures. Exclude credentials, raw environment variables, private grading material and service logs. These checks use local fixtures. No model invocation or deployment is required.
