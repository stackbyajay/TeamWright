# One local engineering proposal

This pilot uses a confirmed TeamWright discussion and an operator-supplied technical contract. It solicits a plan and a separate implementation from the same local model, in two fresh chats. It does not edit a checkout, execute the result, dispatch a team or approve a release.

## Start with a confirmed request

Run on a private Linux machine with Python 3.12 and the existing local Ollama server on port 11434. Disable cloud access. Use a private folder and keep the original journal. The program never installs a model or uses an API key. It accepts the two local model digests in `aura/engineering_trial.py`.

```bash
umask 077
python3 -B -m aura discuss runs/export --request "Export the list when I click Save. Keep the row order." --chat
```

Answer the question about an example. Read the recap, correct it if needed and give a separate confirmation. Until then there is no approved brief.

## Review the technical details

Prepare a UTF-8 file such as `export.txt` containing the interface, expected behavior and any relevant original source. Keep secrets and private tests out of it. The tool displays the approved recap, the proposed contract and a fingerprint without contacting Ollama.

```bash
python3 -B -m tools.local_delivery runs/export export.txt --model qwen3:8b
```

Check the interface and the files to be returned. For an actual local attempt, add `--run-once` followed by the displayed fingerprint. Use the same folder on restart. The fingerprint includes the brief, the contract, model digest and planning policy. Keep input within the model context. The 8,192-token context includes the response.

By default an incomplete plan stops the run. With `--allow-brief` included in both commands, a plan cut off at its length limit leaves the one unused implementation turn available. Only the confirmed terms and contract go to that developer. No partial plan is forwarded. A provider failure or malformed plan does not trigger this option.

## Read the result

The discussion's `proposal` folder contains one intent and SQLite journal per stage, separate JSON responses and the combined record. If the plan was cut short, the initial record stays in place and a direct attempt uses `direct.json`. Do not delete an old journal to issue another request. Never use a fresh folder to recover the same run.

A completed model response is only a transport result. The source inspection blocks plain filenames, prose that breaks Python syntax and missing tests. It never approves code. Check the returned implementation in an isolated copy, exercise the public interface independently and run earlier working cases too. Passing the developer's own tests is insufficient.

`aura/trial_sandbox.py` provides a Linux x86-64 test runner for a disposable copy. It requires bubblewrap, unprivileged user and network namespaces, util-linux and libseccomp. The HTTP test uses a private loopback interface. Other tests run with sockets disabled. The caller must verify the isolation checks on the target host and keep unrelated files out of the disposable folder. Budget limits are per process and per file. This is a local testing aid for reviewed pilot inputs. It is not a public code execution service.

The local journal guards against duplicate attempts on an intact single host. It does not protect against an administrator replacing the journal or a second machine issuing another request.
