# Verify as the recipient

Review the exact source and bind its digest, the delivery ZIP digest and the approved command contract independently of the ZIP. An operator decides whether the files are trusted for execution. Never run a checker or instructions merely because they are inside a delivery.

Prepare new success and rejection inputs before opening the received package; derive expected output independently. Check the actual entrypoint with fresh filenames and with an existing destination. Demand exact bytes and exit status, preserved sources and input, no unexpected files, and an unchanged old destination after rejection. A changed manifest, broken ZIP, unverified checker, timeout or wrong output is a hold.

Use `python3 -BS -m aura.recipient ARCHIVE EXPECTED.json --trusted-code` from an independently installed TeamWright wheel. The JSON format and limits are described in the recipient guide. Record the reviewed pins, public and independent command counts, the original failure and any corrected handoff separately. The check does not authenticate a sender, approve a release or certify arbitrary untrusted code.
