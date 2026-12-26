# Verify a proposed repair

A different reviewer must inspect the proposed source and the trusted tests before executing code locally. Reject changes that alter tests or reach outside the assigned modules. Compare the precise requested change to the proposed diff.

Use fresh temporary directories for the original and candidate runs. Run public and held-out tests. For this repair workflow the original must demonstrate a failing assertion and the new revision must pass all required tests. An empty test set, skip, timeout, unexpected failure of the runner or stale submission cannot pass. Repeat applicable suites after joining changes. Record test counts, output, candidate identity and reviewer. Attach the smallest reproducible defect when requesting rework.
