# Verify the actual delivery as its recipient (v0.8.42)

The producer's READY_FOR_REVIEW label is not a recipient acceptance. Adapt the
pstack Create Verification Skill pattern into a separate installed-client check:
use the actual documented command with a fresh file and with an existing
destination. Keep independent expectations outside the package.

```sh
python3 -BS -m aura.recipient delivery.zip expected.json --trusted-code
```

Use an independently installed wheel. The operator must review the exact source
and decide whether it is trusted to execute; the flag is not an authentication
mechanism. The expected JSON has exactly these fields:

- `archive_sha256`: independently retained full ZIP SHA-256.
- `source`: approved candidate source digest from the reviewed handoff.
- `contract`: the approved command's `entrypoint`, `usage` and named
  `cases` (each has `name`, `input` and `output`; null denotes rejection).
- `recipient_cases`: separately prepared, distinct cases in the same case
  format, including both an accepted input and a rejected input.

The checker bounds the expanded archive to two MiB, rejects non-flat or duplicate
members, encrypted files and symlinks, verifies manifest and source identity,
and compares the bundled checker and handoff bytes with its installed canonical
writer. It uses the existing application sandbox, not the delivered instructions,
and verifies outputs and exit behavior, including destination preservation on
rejection. Success prints archive, source and contract identifiers and command
run counts. Evidence mismatch or failed execution holds with exit 2.

## Clean-install qualification

Two new toy projects (PCM byte-count arithmetic and byte summary) went through
the real local producer workflow: scoped intake, confirmation, queue, independent
review, join, export and application packaging, with fixed fixture responses.
In a separate wheel installation outside the source directory, each passed four
public and six independent recipient command runs. A third deliberately broken
PCM package passed the same producer workflow but failed a large independent
recipient case, returning exit 2 before acceptance. Six focused controls also
passed. Private inputs, pins, package bytes and first results were retained.
No hosted provider or payment; no claim of a real external recipient, arbitrary
untrusted-code safety, deployment or universal application support.
