# Route peer reviews from files

Use this command with a confirmed local mission that [requires peer review](peer-review.md). The lead starts each agent separately. TeamWright moves the public inputs, records explicit decisions and identifies the next person who can act. The command has no model configuration and never executes submissions.

## Coordinator

Run one pass or watch for changes. Both commands use the same SQLite queue as dispatch, verification and export.

```sh
python3 -B -m aura handoffs RUN
python3 -B -m aura handoffs RUN --rounds 60 --interval 2
```

The output is one JSON object per changed state. The first pass always prints a report. A watch stops for verification, an inspection, a clarification, an issue, a closed mission or the polling limit. Inspect `state` and the pending lists. Exit code 0 can mean work is still pending. Invalid replies or conflicting artifacts give exit code 2. Keep the original directory when resuming.

| Field | Action |
| --- | --- |
| developers | Deliver the named outbox packet if the worker is unassigned. An existing worker already holds the ticket. |
| reviews | Deliver only the listed request to the assigned reviewer. Old request files remain for evidence. |
| verification | The assigned verifier may inspect the exact handle. Perform checks one at a time, only after independent approval to run trusted code. |
| inspections and clarifications | Use the existing status command to resolve a provider proposal or open question. |
| issues | Inspect the listed files or failed task. Resolve an invalid reply outside the replies directory before resuming. |
| superseded | An earlier veto closed a sibling request. Its reply cannot count on this or a new attempt. |
| recorded_reviews | Number of committed peer decisions across the mission, including objections. |

Developers follow the existing pickup and submit procedure. A first assignment or an explicit change request with remaining budget can open during a pass. A lost work packet is regenerated with its current ticket. An expired worker, transport failure or failing check requires the lead to inspect the failure before using explicit dispatch. The coordinator never retries an inference call.

## Reviewer

Read the request under `RUN/reviews/requests/`. It contains the public brief, test examples, original source, submitted files and your focus. Component packets omit sibling proposals. The combined packet covers all modules. Packets omit private tests, earlier votes and provider credentials. Review without executing submitted code. Give a specific public observation. The developer sees the note if you request a change.

Copy the four identifying fields exactly. Write the six fields below as UTF-8 JSON under the path in the packet's `reply` field, relative to RUN. Use a temporary file without a .json suffix, then publish it atomically without replacing any existing response.

```json
{
  "request_id": "<copy from request>",
  "task": "<copy from request>",
  "reviewer": "<copy from request>",
  "handle": "<copy from request>",
  "decision": "REQUEST_CHANGES",
  "note": "With two wraps between observations, the returned distance is zero."
}
```

Use APPROVE or REQUEST_CHANGES and a non-empty note up to 2,048 characters. The file limit is 32 KiB. An altered or missing request with a reply cannot authorize a vote. Replaying a matching receipt is harmless. A conflicting decision cannot replace a committed vote. Each decision commits separately. A bad file does not roll back a valid sibling decision.

## Verifier and owner

Use `inspect` and review the actual sources and tests before `verify` or `join`. Peer votes do not grant permission to run code. Run handoffs again after verification to release dependencies and after all components pass to publish a fresh pair of integration requests for a two-person panel. A combined objection blocks the mission. A successful trusted join leaves the owner in control of export and release.

The files and role names assume a cooperative local workspace. Restrict access to the run directory and send each agent only its own packet. The command does not authenticate agents, install a background service, contact a provider or post messages.
