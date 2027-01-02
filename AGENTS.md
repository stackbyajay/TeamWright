# TeamWright changes

For every development iteration and same-version revision, update [the adoption checklist](docs/adoption-checklist.md). Retain its history, append the decision and evidence, and record any untested or conflicting outcomes. Check the working copy with `python3 -BS -m tools.adoption --base HEAD` before committing. Follow the [architecture review](docs/architecture-review.md) and keep private exercises and operator records outside the repository. Keep the 120-point scale comparable across versions.

## Recurring mistakes

| Rule | Historical evidence and enforcement |
|---|---|
| G1. Never advance an adoption revision on a count alone. Require exact retained passing method identities from the independently pinned first-parent full result. | Separate accounting and partial-replay findings in [0.4.5](docs/review-0.4.5.md#adversarial-reviews). Run the [release gate](docs/retained-inventory-840.md); [negative controls](tests/test_validate_host.py) reject partial, wrong-parent and equal-count substitute inventories. |
