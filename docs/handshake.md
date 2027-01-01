# Operator receipt exchange

The coordinator gives the operator the small connection kit and its prompt. Keep the private development archive and reviewer ledger on the review side. No project database, device logs, keys or model access are necessary. Use fresh ledgers for new transport tests. The command is a local JSON validator with a durable receipt. It has no delivery mechanism.

## What each step proves

| Step | Sender | Required evidence |
|---|---|---|
| OPEN | Reviewer | The original fixed operation, channel and unique job are stored locally. |
| ECHO | the operator | The original request was recorded once and produced a receipt. |
| DUPLICATE | the operator | A second delivery to the same ledger reused that receipt. |
| REVIEWED | Reviewer | Both messages match the open job and exact operation. |
| CONFIRMED | the operator | The same runner ledger processed the review acknowledgement. |
| TRANSCRIPT_MATCH | Reviewer | All messages match for one job. Identity, transport, access and permission remain separate decisions. |

## Run an isolated self-test

From the source checkout or a directory containing the extracted kit, run the following.

    python3 -B -m aura.handshake probe

The self-test uses two temporary ledgers that are discarded. It does not close the owner's pending exchange. An actual manual exchange retains both ledgers until the review finishes.

## Review the pending starter exchange

The private package contains an original ledger in the Initiator directory. Keep a working copy of that ledger. Do not give it to the operator. The public source package contains no such database. Run the following from the source root with the correct private paths. Save only the raw JSON objects as echo.json and duplicate.json.

    job=$(cat ../Initiator/job.txt)
    python3 -B -m aura.handshake review ../Initiator/reviewer.sqlite local "$job" echo.json duplicate.json > reviewed.json

For this manual pilot the coordinator relays reviewed.json to the operator. The operator runs confirm with its original ledger and returns confirmed.json. Finish from the same review workspace.

    python3 -B -m aura.handshake finish ../Initiator/reviewer.sqlite local "$job" confirmed.json

Inspect the command exit code before forwarding any file. If a reply is lost, repeat the read or review using the original ledger. The operator can retrieve the original ECHO with recover. A different nonce, missing ledger or different job needs reconciliation. Never fabricate the other party's message. Keep one independent ledger per role and retain the reviewer's updated copy for finish.

## Test a private transport separately

Only after the owner selects a private repository, checks both accounts and authorises a single test thread, create a fresh job with a new ID. The following example uses a placeholder repository. The CLI does not look up the project or send messages. Check visibility and account permissions independently. The public stackbyajay/TeamWright repository is excluded.

    channel='owner/private-ops#7'
    job=tw-dry-new-example
    python3 -B -m aura.handshake open review.sqlite "$channel" "$job" > request.json

Deliver that JSON through the approved thread twice. At the runner, keep the configured job and channel values separate from incoming messages. Use answer on both deliveries. Use the same review, confirm and finish steps as above with the fresh job, channel and ledgers. Preserve the author and issue identifiers for each direction. A copied message or manually started session tests a manual route only.

A full automatic trial must show a real event waking the operator, a second delivery producing no second execution, evidence reaching the reviewer without owner intervention and the final acknowledgement reaching the original runner. If the reviewer cannot wake, record AWAITING_REVIEW until an authorised session checks the job. Route notifications to a narrowly scoped n8n workflow only if needed. A transport should fetch the fixed job record and validate the actor and state before changing it. Never run instructions taken from an issue comment.

## Boundaries and stopping points

A receipt is a consistency check on a cooperative host. It does not authenticate the sender or establish a continuously monitored connection. No error or timeout permits inference. This protocol only supports echoing 41 with zero model calls, spending, publication and deployment. Use the [coordination proposal](muse-coordination.md) for future work orders. Before the separate Gemini test, agree the model ID, the three synthetic inputs, the maximum total spend, the data destination and independent review. Keep the provider key on the VPS.
