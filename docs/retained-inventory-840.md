# Retain the preceding qualification

The Correct skill from the inspected pstack revision motivated a persistent rule with executable enforcement and controls. The 0.4.5 [adversarial reviews](review-0.4.5.md#adversarial-reviews) documented two distinct problems: invalid test counts accepted by an accounting helper and a partial public replay discovered after hidden testing started. Those fixes remain intact. Their common verification problem is relying on incomplete or inconsistent evidence. At the release boundary, a new test replacing an earlier method can also leave the total unchanged.

The earlier incidents are documented behavior, and the new tests reconstruct their classes using synthetic inputs. They do not reproduce the exact old packets. The new guard stops before delivery if a prior passing method is missing, even when the current suite has more successes.

## Required adoption qualification

Obtain a trusted full Linux qualification of the exact first parent, including its report and actual passing inventory. Independently pin the report SHA-256. The runner checks the parent Git IDs, full-run scope, canonical unique method IDs, inventory hash and exact count. Every previous passing ID must appear among the new actual successes. The report records retained and added counts plus the previous pins.

```sh
python3 -IBS tools/validate_host.py --trusted-code \
  --commit "$EXPECTED_COMMIT" --tree "$EXPECTED_TREE" \
  --prior-result "$PREVIOUS_RESULT" --prior-report-sha256 "$PREVIOUS_REPORT_SHA256" \
  --output ../next-result
```

Run the same command in any release validation environment. A standalone host check without the prior arguments stays available for existing workflows, but it does not meet G1's adoption gate. There is no hosted CI configured here. No change to native Mac checks, sandbox isolation or trust boundaries is required. Report pins establish consistency with the operator's independently obtained evidence, not authenticity of a host or the correctness of test bodies.

Run the focused controls with `python3 -BS -m unittest -v tests.test_validate_host`. They include missing and noninteger counts, partial and non-Linux scope, malformed or duplicate IDs, mismatched parent, tampered inventory, equal-count substitution and additive success. The release gate itself must be run using the actual previous qualification. No architecture credit is awarded for a guard alone.
