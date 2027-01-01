# Readiness reply queue

The v0.5.3 pilot records one manually verified reply per readiness request in a private local SQLite file. It lets a reviewer resume after a restart. The mail exchange, local queue, [Gemini evidence review](readiness.md) and any future approval are separate steps. The queue cannot read mail, contact the operator, call models, change workflow settings or approve work.

## Use a genuine reply

1. In the sending mailbox, check the original sent request. Pin the exact `tw-ready-…` job, mailbox thread ID, outbound message ID, expected bare sender and an independent reviewer. Use one ledger per mailbox, outside the repository. A pin is immutable. The outbound ID can equal the thread ID.
2. Inspect the original incoming message in the same mailbox. Check its sender, job reference, thread and relation to the sent request. Match the reply header to the outbound message or verify the exact job correlation in the original thread. Supply the mailbox ID of that verified outbound message as `parent`. Keep the incoming mailbox ID separate. If correlation is uncertain, leave the job waiting.
3. Hash the exact decoded plain-text reply with `hashlib.sha256(text.encode("utf-8")).hexdigest()`. Keep line endings, whitespace and quoting unchanged. Use that same representation on replay. Leave the job waiting if only a snippet, summary or truncated rendering is available. Pass only the digest into `receive`.
4. Give the pinned reviewer access to the original reply through the agreed private channel. The reviewer checks it independently and can repeat `receive` with independently computed metadata to confirm a matching `DUPLICATE` and `AWAITING_REVIEW`. Use the returned `evidence` for `acknowledge`. The acknowledgement only records review of that reply. A reply reporting a blocker can be acknowledged while Gemini remains on hold.

Use the Python interface for private inputs to avoid placing real mailbox metadata on a command line or in shell history. Variables below stand for checked values. The executor label defaults to `muse`.

```python
from aura import coordination

key = (job, thread, parent, sender)
coordination.pin(store, *key, reviewer)
coordination.receive(store, *key, reply_id, body_sha256)
coordination.pending(store)
# Separately, after independent review and a matching evidence check
coordination.acknowledge(store, job, reviewer, evidence)
```

The queue hashes mailbox IDs and the lowercased sender address. It retains the job and role labels, receipt digests and review state. Avoid personal information in labels. A local checksum can detect accidental edits to a row. Anyone controlling the file or claiming a role can misrepresent the record. The pilot assumes a cooperative host and trusted operator. It cannot authenticate people, establish mailbox provenance, detect deletion or rollback of the database, or verify claims in a reply.

## Replay with synthetic data

Run these commands in the project root. They simulate repeated delivery in separate processes. They provide no evidence of a live reply or automatic wake-up.

```sh
store="$(mktemp -d)/pilot.sqlite"
body=$(python3 -c 'import hashlib; print(hashlib.sha256(b"synthetic readiness\n").hexdigest())')
python3 -B -m aura.coordination pin "$store" tw-ready-example thread001 sent001 worker@example.org qa-lead
for delivery in 1 2
do
    python3 -B -m aura.coordination receive "$store" tw-ready-example thread001 sent001 worker@example.org reply001 "$body"
done
python3 -B -m aura.coordination pending "$store"
```

The first result is `QUEUED`. The second is `DUPLICATE`. After reviewing, use the exact `evidence` value in place of `EVIDENCE` in this synthetic example.

```sh
python3 -B -m aura.coordination ack "$store" tw-ready-example qa-lead EVIDENCE
python3 -B -m aura.coordination status "$store" tw-ready-example
```

## Handle exceptions

| Observation | Action |
|---|---|
| `AWAITING_REPLY` | Keep the original reservation. Check the mail thread in the next active session. |
| `AWAITING_REVIEW` | Have the assigned reviewer inspect the exact delivery. |
| `ACKNOWLEDGED` | No further review is pending for this evidence. Check the substance separately. |
| `CONFLICT` | Escalate. An additional message or changed digest freezes this job, even after acknowledgement. Preserve the original evidence and prior acknowledgement. A later replay cannot clear the hold. |
| Rejected metadata | Check the mailbox and pinned details independently. A wrong sender, thread, parent or job cannot update the reservation. |

Writes are serialised in one transaction. All accepted and conflicting message IDs remain reserved in the ledger. The CLI exits with 1 for a single job on conflict and 2 on invalid inputs or database errors. `pending` lists all unresolved jobs including conflicts. Always inspect the state, including on duplicate delivery.

## Minimum future automation

The missing step is a separately authorised wake-up for the reviewer when the expected sender replies in the pinned job thread. If the host supports it, use a narrow notification carrying a reference to the existing thread. The reviewing session would still need authorised access to the original message and the same durable ledger. Verify actual arrival, wake-up, review and duplicate handling independently before claiming automatic delivery. Until that path is demonstrated, use the next active session. The [coordination proposal](muse-coordination.md) discusses possible relays. This pilot enables none.
