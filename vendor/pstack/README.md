# pstack source and use

The licence and TDD instructions in this directory are unmodified upstream files from [cursor/plugins](https://github.com/cursor/plugins/tree/3f7f415a493a0d5d42c8a178469f0146e8e7f6a1/pstack). Copyright © 2026 Lauren Tan. See LICENSE for the full MIT notice.

AURA selects workflow steps 1, 2 and 5 and the assertion guardrails from the pinned TDD instructions. The host runs the existing regression tests before and after each proposal. The model supplies its diagnosis and replacement module only. No Cursor runtime, hooks or remote services are invoked. To update this dependency, review upstream changes, update the content pin and repeat prompt and behaviour checks.

The unmodified `show-me-your-work/scripts/log.sh` and its TSV header template are from the same pinned revision. AURA runs the reviewed Bash utility on the host to record decisions. It is separate from the queue and model-facing request. JSON records remain authoritative.
