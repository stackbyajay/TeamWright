# Correct a local proposal once

Use the original confirmed discussion and its completed Qwen3 8B proposal. Keep the whole discussion folder, including its journal. A new folder does not carry the history. This pilot coordinates one private host and user account. It cannot prevent another host or copied folder from spending a second turn.

Write a short feedback file with the failing input, what happened and what was expected. Keep the solution, hidden checks, private data and secrets out. The program sends the approved goal, technical requirements, prior implementation and feedback. It does not send the grader or use an additional planning call.

Preview the exact local request from the repository root.

```bash
python3 -BS -m tools.local_correction runs/example spec.txt feedback.txt
```

Only after separate approval for this correction, use the same command with `--run-once` and the displayed input fingerprint. Use the same folder and fingerprint for recovery. A changed contract, changed approval or different feedback requires review. There is no automatic retry after dispatch. The local service must have cloud access disabled. This tool has no paid provider fallback.

## After an interruption

New engineering proposals and corrections share a per-user lock and an interruption marker under `~/.local/state/teamwright/11434`. A timeout or broken connection leaves the marker in place. For a loaded model the next request needs two matching checks two seconds apart. An empty or unavailable server holds the new request. A fresh private server may start cold after the owner confirms a restart. The owner must check that the previous server and its workers have stopped.

After restarting the dedicated server and confirming its model and version, acknowledge a cold restart for the reviewed correction as follows. Replace the three paths with the paths from the preview.

```bash
python3 -BS - <<'PY'
from pathlib import Path
from aura import local_correction, runner_health
binding, _ = local_correction.inspect(Path('runs/example'), Path('spec.txt').read_text(),
                                     Path('feedback.txt').read_text())
runner_health.confirm_cold_restart(binding['identity'])
PY
```

The check reads local metadata and the loaded model list. It cannot guarantee that generation will succeed or independently prove a server restart. Acknowledgement never deletes a model reservation. Other clients outside this pilot do not share the lock.

## Before accepting the change

The program saves a separate correction receipt in the proposal folder and leaves the original intact. A completed reply still needs review. Compare the submission with the original in isolated directories. Require every independent check, all previously passing cases, working developer tests and a clean second replay. Do not run generated code on the host. The program never applies a proposal to the project.
