# Resume interrupted work

Open the existing run. Reconcile expired work against the saved attempt. An expired builder needs a new ticket. An expired verification may reuse the recorded proposal with a new check token. Never resubmit a completed check as a code edit. Preserve earlier results and respect the retry limit. Continue other runnable jobs. Surface blocked branches with evidence and required action.

## Managed runs with worker pickup

1. Read `aura status RUN`. Check the mission, assigned builder, attempt, prerequisites, slot occupancy and lease. A submitted task retains its slot through verification. A task can be eligible and still waiting for capacity.
2. For a queue with several competing consumers, acknowledge the exact outbox ticket using `aura pickup RUN TASK --ticket TICKET --builder BUILDER --worker WORKER`. Use a distinct process label. If pickup is refused, stop that consumer. The optional `--seconds` shortens the original deadline and never renews it.
3. Submit a reviewed work product for inspection with `aura submit RUN TASK REPLY.json --worker WORKER`. Use the same worker label and include the original ticket in the reply. A reviewer inspects the bytes before authorising trusted execution. The worker cannot approve the mission.
4. Resume on the existing directory. Run `aura dispatch RUN` or `aura follow RUN --rounds 10 --interval 2` to reconcile and fill open slots. Never reuse an expired ticket, relabel old work as new, or repeat a completed sibling job. Stop stale consumers separately when safe.
5. If only the requirements lock survived an interrupted first launch and no dispatch occurred, the same confirmation on unchanged inputs can resume it. If the identity file or work artifacts exist but the database is missing, stop. Restore a consistent copy of the run. Never delete the identity marker to clear an error.
6. Inspect the combined suite decision. All component checks may pass while integration fails. Preserve failed evidence and the reason, refuse export, and send the issue to the quality lead. Never start a new ticket solely to hide a blocked integration.

## Single-attempt designs

Use `aura status RUN` first. Resume on the same host with the original files. If only the coordinator stopped, surviving workers can still produce receipts. Wait for them or for expiry. Calling `aura parallel RUN --profile NAME` again can start other eligible tickets. A previously picked-up ticket cannot spend a second request. Do not issue a manual pickup for a provider worker or reuse any reserved provider label.

An absent outbox packet can be restored from its active assignment with `aura follow RUN --rounds 1`. Preserve conflicting packets, incomplete evidence and failure receipts for review. If a worker died after pickup, escalate the ambiguous request. The reservation remains until expiry and the one-attempt contract forbids a retry. A cancelled mission accepts no late handoff or export. Verify unaffected work independently whenever it remains eligible.
