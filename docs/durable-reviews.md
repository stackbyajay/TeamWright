# Persistent local review

This opt-in runner handles one approved batch of read-only, five-field diagnostic reviews on a single Linux host. It does not change the other TeamWright commands. Use a private local filesystem, Python 3.11 or newer and a preflighted loopback Ollama server with cloud disabled. Confirm model name, digest and available resources before dispatch. The CLI assumes the operator has done this.

## Start and inspect a batch

Run from the repository root. Supply one approved public Ollama chat request per JSON file in a trusted directory. Each file must use a local model, streaming, messages and a positive generation limit below the context size. Keep private answers out of the input. Filenames give the job IDs and determine order. Use a new state directory only for genuinely new work. Preserve that directory throughout recovery.

```sh
state="$HOME/.local/state/teamwright/batch1"
mkdir -p "$(dirname "$state")"
python3 -B -m aura.durable init "$state" /path/to/approved-requests --port 11434
python3 -B -m aura.durable start "$state"
python3 -B -m aura.durable status "$state"
```

The start command returns a detached supervisor PID. Read status for actual progress. The supervisor exits when the batch finishes or the timeout circuit opens. Check each job, its most recent heartbeat, cursor and received count. FINISHED means scheduling has ended. COMPLETED means a complete answer passed structure checks. Independent grading is still required. The runner never sends a developer request.

For automatic supervisor restarts use the optional Linux user service in `ops/teamwright-review@.service`. Its foreground command is `python3 -B -m aura.durable run "$state"`. Adjust the checkout path in the unit if needed. After initialization, use the service instead of starting a separate detached supervisor. Ensure Ollama and persistent storage are available before the unit starts.

```sh
mkdir -p "$HOME/.config/systemd/user"
cp ops/teamwright-review@.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now teamwright-review@batch1.service
```

This template requires a running user service manager. Automatic execution after a reboot depends on the host's user-manager startup policy. The detached process alone cannot survive loss of the machine or its execution environment.

## Recovery rules

* The dispatcher runs one job at a time. SQLite commits the unique attempt before any network I/O. Guard files serialize the service, worker and transport. The guarantee applies within the same intact journal. Copying, rolling back or recreating it can defeat the guarantee.
* A separate transport owns the single chat connection. Each frame is recorded with a sequence number. Only public content, progress flags and final usage are retained. The worker commits assembled text and its cursor together. A dead worker gets up to two replacements within the original deadlines. A replacement supervisor can attach to surviving processes.
* Losing the transport after reservation leaves the attempt spent even if the server might never have received it. An uncertain request becomes INTERRUPTED or a terminal transport error. A fully buffered answer can be assembled after the connection closes. On boot change an unfinished RUNNING job is interrupted. Never repeat a spent job to reconstruct missing text.
* The worker records a heartbeat every 15 seconds. Stale heartbeat at 45 seconds, no initial frame by 90 seconds, a 30-second stream gap, no answer text by 300 seconds or a total duration of 420 seconds each stop the job. Whichever expires first wins. Two consecutive timed-out jobs pause further dispatch. A restart cannot bypass this pause.
* Frozen startup and buffered-worker locks have 90- and 45-second waits. A busy database writer has a five-second SQLite wait. On monitor failure the service records an error outside SQLite in `service-failure.json` and exits unsuccessfully. Inspect it and `service.log` or the host journal. The next successful supervisor exit clears the marker. The unit watches the dispatcher independently with a 60-second timeout and limits starts to three per hour.
* When the service is down, restart it against the existing directory. Previously completed work stays closed. For a lost connection, a wrong result or an open circuit, inspect the evidence before authorizing any new assignments.

These deadlines are appropriate for the bounded assessment. They do not measure answer quality. Test with the local loopback fixtures before changing them.

## Single-source responses

For controlled engineering qualification, the same local transport can recognize one returned Python source string when the caller explicitly supplies the exact `SOURCE_FORMAT` schema from `aura.ollama_stream`. The controlled launcher enforces a verified diagnosis before making a separate developer request. The general transport alone cannot make that decision. A completed source response only passes the structural check. Source inspection and separate tests are still needed.
