# Controlled recovery mission

These are fixed, inspectable worker outputs for an offline recovery exercise.
The parser (A) and report renderer (C) can start together. The status
calculation (B) waits for independent verification of A. All three modules
work in isolation. Only the final suite connects them.

`base/` contains deliberately broken starters. The parser leaves whitespace
intact, the status calculation treats missing results as success and the
renderer omits the skipped count. Use `reference/` for the successful run.
Neither the reference files nor the negative control belong in worker packets.

For the negative control change only C's proposed source to
`negative/build_report.py`. It counts skipped checks as executed when
deriving a verdict. The component tests cover an empty log and a mix of
executed and skipped checks, but only the combined suite passes a skipped-only
summary to the renderer. The expected failure is
`test_integrated.BuildReport.test_skipped_only`. A successful recovery can
therefore still produce a blocked mission. Keep that failure visible.

Run `python3 -B -m unittest tests.test_recovery_fixture -v` from the repository
root to check both sets of outputs using the existing verifier and integrator.
