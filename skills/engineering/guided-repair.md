# Reproduce a failing integer example before editing

Use the offline guided repair command for a reviewed, bounded integer
function. Agree on the public behavior. Calculate expected answers separately
and sweep near threshold values, zero, signs and legal endpoints. Keep private
cases disjoint and with a separate verifier.

Run `python3 -BS -m aura.guided_repair packet.json --trusted-code` after review.
Preserve the original, the proposal, the smallest observed counterexample and
all attempted edits. Check whether the draft already passes before changing it.
An exception, a wrong output and an unavailable sandbox need distinct diagnoses.
Escalate a hold. Never broaden the search on the basis of a private failure.

The verifier independently binds the receipt and precommitted hidden cases,
then runs the command with `--verify RECEIPT RECEIPT_ID HIDDEN HIDDEN_ID`.
A public pass alone cannot authorize a delivery. Keep the full decision and
test results even when the final check fails. See docs/guided-repair-843.md
in the matching source revision for a complete example.
