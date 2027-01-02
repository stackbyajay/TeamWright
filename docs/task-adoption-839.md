# One-task model overrides and scoped delegation

This iteration adapts Paperclip's task model override and delegated access scenarios to the existing TeamWright local scheduler. No provider API access is necessary for its offline regression tests. Source references are pinned in the [adoption checklist](adoption-checklist.md). The previous capabilities and architecture score remain unchanged.

## Owner-reviewed local override

In a routed design, add exactly one module name under the existing routing object:

```json
"overrides": {
  "build_log": {
    "profile": "specific",
    "output_tokens": 200,
    "seconds": 90,
    "max_micro_usd": 0,
    "not_before": 0
  }
}
```

The named profile must already exist, qualify or have explicit trial permission, and be an Ollama profile. Selection cannot bypass skills, workforce admission, capacity or the accepted mission. The caps cannot increase the mission limits. The timestamp is Unix seconds; zero is immediately eligible. Before the not-before boundary, the queue leaves the task unclaimed and may continue independent work. At pickup the existing provider gate verifies the pinned configuration, a literal loopback chat path and no key. Use a trusted local Ollama daemon with cloud access disabled; the configuration check cannot attest to the daemon's own configuration. Paid models and unbounded custom adapters are excluded from this override.

Only one ordinary proposal call is permitted for that task. A failed transport, including a rate-limited response, consumes its reserved attempt. There is no automatic retry or default-profile fallback for that failed task. Other tasks keep their own ordinary planned assignments. For model-specific budgets in a capacity plan the override constrains that task's capacity assessment. This is a bounded local effort policy; provider-specific paid reasoning options have not been enabled.

## Local delegated operations

Use a fresh accepted local mission and an operator-owned private run directory. The trusted operator issues and revokes time-limited capabilities. A bearer token may view one assigned task's state or, only if explicitly allowed, request dispatch of that same task. The existing dependency, queue and approval checks still apply. No approval, pickup, submit, review, integration, cancel, secret or sibling visibility is granted. The full operator report is never returned on this path.

```sh
python3 -BS -m aura.scoped RUN issue engineering-1 a --allow-dispatch --seconds 300 --token-file PRIVATE_TOKEN
python3 -BS -m aura.scoped RUN view a --token-file PRIVATE_TOKEN
python3 -BS -m aura.scoped RUN dispatch a --token-file PRIVATE_TOKEN
python3 -BS -m aura.scoped RUN revoke --token-file PRIVATE_TOKEN
```

These commands are for the trusted operator or an operator-mediated call boundary. The grant store keeps only a token hash. It serializes revocation and authorized calls, checks mission identity and rejects a revoked, expired, wrong-task or wrong-action token. Never publish a token, the run database or the grant store. An existing authorized action may finish before revocation commits.

The existing operator CLI and run files remain trusted local interfaces. The capability does not isolate mutually untrusted OS users with filesystem access and does not implement a network broker or authentication. Do not expose owner/direct commands to teammates. The local PC2 qualification tests separate isolated clients, with distinct capabilities and operator mediation. Distinct host-user and managed-service isolation remain a deployment gap; the tests do not establish either.

## Validate

```sh
python3 -BS -m unittest -v tests.test_task_adoption839
python3 -BS -m tools.adoption --base HEAD
```

The test transport substitutes known local fixture responses and checks real queue dispatch, budget/receipt binding, no fallback, independent verification and scoped delegation. Revision 2 also exercises two separate isolated clients, denial of direct operator/sibling file visibility, and the token-file lifecycle across CLI processes. It is not live inference, paid/provider qualification or a multi-user service security qualification.
