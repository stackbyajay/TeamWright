# From a team plan to a working command

A working set of individual functions can still produce a broken command. TeamWright 0.8.29 checks the application at the same boundary its user will see. This first version supports Python applications with one input file and one output file.

## Replay a PCM period report

Use a trusted Linux x86-64 host with Python 3.12, util-linux, bubblewrap, libseccomp and unprivileged user and network namespaces. Run from the repository root with fresh paths.

```sh
python3 -BS -m aura design examples/period_report/design.json
python3 -BS -m tools.period_demo runs/periods periods.zip --trusted-code
python3 -m zipfile -e periods.zip review-periods
cd review-periods
python3 -BS period_report.py sample.in report.out
cmp expected.out report.out
python3 -BS check_delivery.py
```

The sample contains two interleaved streams. The receiver skips two sequence numbers at wrap and the transmitter skips three. A duplicate and a late packet leave the total at five. These are gaps in the observed trace. They cannot by themselves identify an audio driver or hardware fault.

The [example project](../examples/period_report/design.json) assigns parsing and counting to separate workers. The command receives both interfaces only after their checks pass. The demo uses simulated consent and replays the reviewed implementations in `solution/`. It does not generate new code, request a provider or exercise a live customer session. The demo prepares a disposable project under `runs/periods/example`. Its second set of checks uses only the published success examples in the design. Treat this as a public replay. Separate evaluation cases are excluded from the repository and the ZIP.

## Apply the check to another project

Prepare a [design with a single deliverable](deliverables.md) and an `application` object. Every field below is public and ships with the application. Keep private examples, credentials and operator data out.

```json
{
  "entrypoint": "summarise.py",
  "usage": "Read a decimal integer and write its square followed by a newline.",
  "cases": [
    {"name": "square", "input": "7\n", "output": "49\n"},
    {"name": "reject", "input": "unknown\n", "output": null}
  ]
}
```

- The module that produces the requested deliverable must own the entrypoint. Use flat Python filenames. The package reserves `check_delivery.py`.
- Provide 2 to 16 distinct UTF-8 examples, including a success and a rejection. Each input and expected output may use up to 65,536 bytes. Use a unique lowercase identifier per example.
- A successful command must exit zero, print nothing, and write exactly the expected bytes. A rejection must exit 2, write a diagnostic to standard error and leave any previous output intact. In both cases preserve the input and leave no extra files.
- Use a starter for each helper that can still produce a valid but distinguishable output. A crashing control cannot prove that a helper contributes. If no case distinguishes a helper, inspect its consumer and add a meaningful example before seeking fresh confirmation.

After the normal confirmation, component checks, integration and export, run the following from the checkout. Supply the actual run directory and original project. Choose an unused archive path outside the run.

```sh
python3 -BS -m aura deliver RUN PROJECT application.zip --trusted-code
```

On an existing example run you can replace `RUN PROJECT` with `runs/periods runs/periods/example`. No assignment is reissued. The archive contains submitted source, public examples, a sample with its expected output, a README, a standalone checker and a manifest. Review the source before running it. Existing archives are never overwritten.

## Reading the evidence

The host audit reruns trusted component and integration code before the isolated command checks. Only use this workflow with reviewed project files, tests and candidate code. Every command check runs in a disposable directory with networking disabled. An unavailable runner, a timeout, a mismatched packet or a failed check stops delivery. The standalone checker in the ZIP runs directly on the recipient's host.

A witness identifies a public input for which replacing one helper with its starter changed the result while the command still succeeded. This is evidence of observable influence on that input. It cannot establish correctness for all inputs, all uses of an interface, or every dependency edge. The manifest lists checksums to detect accidental changes. It is unsigned. Keep the separately reported archive hash if you need to compare copies.
