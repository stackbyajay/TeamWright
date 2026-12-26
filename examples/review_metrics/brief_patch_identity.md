# Match a provider result to the exact requested patch

Repair `same_patch(requested, reported)` in `patch_identity.py`. A provider
result must belong to the same email, revision and position in the series.
Each identity must be a built-in tuple of exactly four fields in this order.

- A bare Message-ID as a built-in string, containing exactly one @ with
  nonempty text on both sides, no whitespace and no angle brackets.
- Revision as a positive built-in integer.
- Position as a positive built-in integer, at most the series length.
- Series length as a positive built-in integer.

Return the boolean `True` only for two valid identities matching exactly on
every field, including case. Reject booleans as numbers. Return `False` for
all mismatches and malformed records, even two identical malformed records.
Do not strip or normalise values. This deliberately narrow exercise assumes
a separate email parser has already extracted the bare ID.

Keep the function name and parameters. Edit only `patch_identity.py`. Use only
the Python standard library and remain independent of other project modules.
