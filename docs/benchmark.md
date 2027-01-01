# TeamWright local benchmark handoff

The lead freezes the public tasks and constraints. A single local Ollama engineer receives one onboarding question, then five audio tasks and ten programming tasks in order. The independent verifier grades each raw reply once against the frozen rules. The two suites have different scales. Keep separate totals.

## What is being measured

| Suite | Worker sees | Verifier uses | Result |
|---|---|---|---|
| audio-1 | A reviewed project fact and one task at a time | Five binary requirements per task, with independent reading of the teaching answer | 2 points per satisfied criterion, 10 possible per task |
| humaneval-0-9 | A body-only system instruction and the original prompt | Original OpenAI check function for that task after strict format and isolation checks | 10 for pass, 0 for a failed first attempt, ungraded if unsupported |

The custom audio tasks exercise debugging, ownership design, applying a new format, teaching and planning. The sample of ten Python programming tasks is the deterministic first ten of 164. The [Qwen2.5-Coder technical report, §6.1](https://arxiv.org/pdf/2409.12186) describes HumanEval and MBPP. This is a local subset with our own chat wrapper, quantisation, execution policy and budget. Never compare it directly to a full-suite leaderboard or infer a model's general ability from ten items.

The [original OpenAI data](https://github.com/openai/human-eval/blob/master/data/HumanEval.jsonl.gz) and MIT notice are in vendor/human-eval. Git blob 998d25196e17af24daf9b6cb3a975fe752528e46. The loader checks the compressed file's SHA-256 before reading prompts. Keep the dataset with the verifier. The worker gets no tests, solution, manual scoring key or feedback from prior tasks.

## Inspect existing evidence first

The separate benchmark archive contains the Python modules, original data, profile, public prompts, frozen plans, untouched responses, rubric and signed-off teaching decisions. Run these commands at its root, with Python 3.11+ on Linux and libseccomp.so.2 available. Offline verification makes no inference requests.

```sh
sha256sum -c SHA256SUMS
D=vendor/human-eval/HumanEval.jsonl.gz
python3 -B -m aura.benchmark_report baseline/audio
python3 -B -m aura.benchmark_report baseline/human --dataset "$D"
PYTHONPATH=. python3 -B diagnostic.py baseline/human "$D"
```

Each score.json records original quality and timing. The authoritative programme score uses the exact response appended to the original stub with no cleanup. Extra Markdown or another function definition violates the requested interface. Only allowed Python constructs enter a restricted subprocess. Verifier errors and unsupported syntax get no pass credit and remain visibly ungraded. This is a narrow local exercise. Do not use the verifier as a general service for untrusted software.

The optional diagnostic was designed after observing fence failures. It recognises a single unambiguous Markdown code block and grades its unchanged payload with the same verifier. This estimates sensitivity to output handling. No model is called, no code is edited and the locked score remains unchanged. Do not put this secondary number in the primary trend.

## Prepare a future run

An authorised operator should start a dedicated local Ollama daemon with cloud inference disabled, one request slot, context size 2048 and the exact model installed. The included profiles.toml uses 127.0.0.1 port 11550 and two CPU threads. Each plan reads only local model metadata. Match the model digest, quantisation, daemon version, requested options and hardware. Record CPU, competing load and warm-up conditions. No synthetic warm-up request belongs in this baseline.

```sh
D=vendor/human-eval/HumanEval.jsonl.gz
python3 -B -m aura.benchmark plan audio-1 next/audio --config profiles.toml --profile audio
python3 -B -m aura.benchmark plan humaneval-0-9 next/human --config profiles.toml --profile audio --dataset "$D"
```

Before calling a model, restate both run IDs, task list, exact roles, budgets, anticipated duration and outstanding questions. Resolve corrections and get a new explicit confirmation for the current plans. Use a fresh team directory for a newly authorised repeat only. The first command below makes one onboarding request limited to 120 seconds and 256 generated tokens. Both suites use one request per task with a 300-second ceiling and 256 generated tokens. The second command must reuse the same inducted employee. Inspect the proof before starting it. Replace AUDIO_ID and HUMAN_ID with the two separately approved hashes.

```sh
python3 -B -m aura.benchmark run next/audio --team next/team --approve AUDIO_ID
python3 -B -m aura.benchmark run next/human --team next/team --approve HUMAN_ID --dataset "$D"
```

The runner uses exclusive reservations. It refuses a second attempt in that run directory or the same team directory. Preserve incomplete evidence on interruption. Restoring or replacing the whole directory can remove that safeguard. The plan ID identifies a configuration and cannot authenticate consent. Store the owner's approval separately. Do not count a new directory as authorisation.

## Grade the new responses

Give an independent reviewer the five published teaching criteria from aura/bench_audio.py plus the raw text in next/audio/03.json. Each criterion receives one bit in order. State the reason and evidence for each decision. Set the shell variables below to that reviewer's actual decisions, name and notes. Preserve review.json after the first invocation. Omit the three review flags on replay.

```sh
python3 -B -m aura.benchmark_report next/audio --teaching "$BITS" --reviewer "$REVIEWER" --notes "$NOTES"
python3 -B -m aura.benchmark_report next/human --dataset "$D"
python3 -B -m aura.benchmark_report next/audio --baseline baseline/audio
python3 -B -m aura.benchmark_report next/human --baseline baseline/human --dataset "$D"
```

Comparison requires two distinct, fully graded runs with matching plans. A model change starts a new baseline. For an experiment across models, label the two configurations explicitly and show task-level differences separately. Never infer improvement from one run or from new test coverage alone. Repeated public tasks can be memorised. Confirm a promising improvement on an independently approved, unseen sample.

## Read the numbers

- First-attempt success divides fully passed tasks by planned tasks. Also show graded coverage and ungraded counts.
- Generated tokens per second equals the sum of eval_count times one billion divided by the sum of eval_duration in nanoseconds. It excludes prompt processing and waiting. See [Ollama usage metrics](https://docs.ollama.com/api/usage).
- Completed tasks per minute counts returned replies over the full timed request window. Solved tasks per minute counts fully correct tasks over the same window. The separate induction, human assessment and offline checks are outside both windows. The raw files preserve prompt and load durations for analysis.
- The workforce captures general engineering outcomes in a separate database. These benchmark results do not grant engineering skills, train the model or establish that management caused a change.
