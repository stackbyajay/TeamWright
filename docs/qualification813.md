# Offline engineering qualification

The public v0.8.13 exercises demonstrate two groups of ten assignments, two independent review records, a single correction opportunity and an isolated comparison. Use the source checkout on Linux with Python 3.11 or later and libseccomp.so.2. Run the commands in a disposable environment without provider credentials.

```sh
python3 -B -m tools.research_register
python3 -B -m tools.qualify813
python3 -B -m tools.digest813_checks
python3 -B -m tools.dispatch813 preview
python3 -B -m unittest -v tests.test_dispatch813 tests.test_journal813 tests.test_signoff813 tests.test_lease_check813
```

## What the exercises measure

A diagnostic worker receives the contract, starter, public failure, two probe inputs and an alternative explanation. Its answer must identify the location, predict each observed and expected result, and distinguish the alternative. Two readers commit their judgments before either discloses a reading. The correction receives only the public problem. Earlier answers and reference calculations stay outside the correction input.

Check the inspected source against its digest, retain the original passing cases and require the independent controls to agree. The reviewer repeats the measurement before owner review. Report supplemental high-ID lease checks separately. If a supplemental case contradicts a passing result, withhold approval.

The dispatcher preserves a reservation before simulated transport. A pending response, missing receipt or changed journal blocks progress. The rehearsal cannot authorize a live run. A complete host rollback and independent authentication of an operator are outside this demonstration.

## Scope of the public data

These teaching examples are available to everyone. Scores on them cannot qualify a model on unseen work. The task bank, reference calculations and manifest in this checkout are for reproducible practice. They cannot be substituted for a separate evaluation. No private operator files, model credentials, approval records or production journals are required.

Run the [offline host checks](vps-validation.md) for a clean checkout. The historical archive utilities, including tools/journal813.py and tools/alignment.py, expect separate local archives. They are outside the public rehearsal.
