# Talk through a task

Run the following command from the source directory on a trusted local machine.

```bash
python3 -B -m aura discuss runs/alert --request "Show a warning when the battery drops below 20%." --chat
```

The lead asks what should stay unchanged. Try “Keep music playing.” It restates the rule, gives a check at 19% and waits. To change the trigger, try “Actually, when the battery drops below 15%.” The check changes to 14%. Say “yes” when the recap is correct.

- “No” or “hold off” pauses work. Open the same directory again to read the last turn. Use “resume” to review the recap.
- If the lead misunderstands a correction, enter “replace” followed by the complete new request. This discards the previous interpretation. Use a fresh directory for a new job or a changed exercise file.
- An answer to a question can never start work. A separate confirmation of the current recap is required.

## Using individual messages

```bash
python3 -B -m aura brief "Show a warning when the battery drops below 20%." --session runs/example
python3 -B -m aura discuss runs/example --turn 1 --reply "Keep music playing."
python3 -B -m aura discuss runs/example --turn 2 --reply yes
```

The offline `design --goal` command also accepts `--session`. Without a session both commands preview the same questions. Use `discuss DIR --json` to inspect the saved response. Reply using its turn number. An older turn cannot start work.

## What the confirmation does

For a regular request, the lead writes the agreed goal, outcome, constraints, trigger and acceptance example to `work.json`. A project author can start the discussion in a subdirectory of a trusted mission. Use the exact confirmed goal from that file in `mission.json`. In `scope.json`, set the field `discussion` to the relative subdirectory name. Leave out outcome, constraints and acceptance so TeamWright can read them from the confirmed conversation. It checks these terms against the recorded approval. Keep the other project inputs, estimates, tests and questions as described in the project guide. The existing `new` and `reply` commands still require separate approval for the team plan before any assignments leave the queue.

For a supported counter exercise, confirmation starts one local repair. Run the example below and choose either the full page count or only the pages in the current box. The final display examples are identical for both choices. Inspect `exercise.json` for the converted request and `result.json` for the attempted change.

```bash
python3 -B -m aura discuss runs/paper --exercise examples/intake21/stationery.json --chat
```

The exercise contains trusted Python code. A passing proposal still needs independent tests and owner review. A changed exercise blocks confirmation. An interruption after reserving work leaves the session on hold for inspection and never resubmits automatically. The examples above run offline and do not deploy anything.

## Limits

This reader recognises a limited range of English expressions. It can miss, repeat or misinterpret details. It can propose examples for supported counters and simple percentage triggers. Otherwise it looks for an example and may ask for one. The counter path supports positive whole-number conversions and simple one-word unit names. It does not support arbitrary code changes. Always read the recap before confirming.

## Optional local Ollama reading

Use an installed local model on a trusted host with Ollama cloud access disabled. The model name must include its tag. Start a new discussion in an empty directory.

```bash
umask 077
python3 -B -m aura discuss runs/local --ollama qwen3:8b --request "Sort the new files when I click Import. Keep the file names unchanged." --chat
```

One initial request goes to Ollama on 127.0.0.1 port 11434. The command checks local model metadata. It never pulls weights. The model suggests source quotes and uncertainties. The lead checks the source, asks one question at a time and shows a recap. Replies and replacements use the local rules. No more inference is requested. The model cannot confirm its own reading. An explicit confirmation writes a brief only. Read the whole recap first. The reader can still miss conflicting instructions.

The discussion folder contains the customer text and model receipt. Keep it private. To return, run `python3 -B -m aura discuss runs/local --chat`. If the first turn was interrupted before it was saved, repeat the identical initial command in the same folder. A recorded generation is consumed at most once within that intact journal. If the outcome is unknown, inspect the journal. A new directory would start a new attempt. The journal is for cooperative local processes. It cannot prevent a separate host from submitting the same request.

Use `--ollama` only for a new `--request`. Counter exercises, team dispatch and paid providers have separate entry points. This feature makes no claim about the quality of their work.
