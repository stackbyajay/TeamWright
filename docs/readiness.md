# Gemini pilot readiness

This is a local review of operator-supplied evidence for the [proposed transfer pilot](muse-coordination.md). It reads one JSON file. No credential, network connection, model call or registration is required. Keep provider keys, project identifiers, logs, private messages and screenshots out of this file.

## Prepare a record

From the project root, choose a new private file outside the checkout.

    record=$(mktemp)
    python3 -B -m aura.readiness --template > "$record"
    python3 -B -m aura.readiness "$record"

The template starts on `HOLD`. Fill only fields supported by the same project, model, service, billing tier and standard text request type. Use JSON `null`, omit the field or enter `"UNKNOWN"` for unavailable evidence. The operator must check the source privately. This command cannot authenticate a source, resolve an alias or query an account.

| Field | Evidence needed for review |
|---|---|
| `service`, `source` | `gemini-developer-api` and `configuration` after checking the intended deployment. Vertex AI and other services require their own review. |
| `model`, `model_status` | Exact configured versioned ID and `exact`. Mark an alias as `alias`. An ID containing a `latest` segment is held even if marked exact. |
| `tier` | `paid` or `free` as confirmed for the project. |
| `observed_at` | Timestamp of the configuration and quota snapshot with seconds and a UTC offset, such as `2026-12-28T16:17:00+05:30`. Use the oldest observation if they differ. |
| `quota.source` | `project` for measured account evidence. Public tier tables alone are insufficient. |
| `quota.limits`, `quota.remaining` | Each needs integer `rpm`, `input_tpm` and `rpd` values. Enter account ceilings and measured remaining requests per minute, input tokens per minute and requests per day separately. Never copy a ceiling into remaining capacity without evidence. |
| `quota.other_caps` | `clear` only after checking other applicable project limits, including shared or daily token limits. |
| `pricing.source`, `pricing.as_of` | `official` or `account` for applicable rates checked on the UTC date given as YYYY-MM-DD. |
| `pricing.input_per_million_usd`, `pricing.output_per_million_usd` | Decimal strings in USD per million tokens with up to six whole and nine fractional digits. Paid rates must both be positive. Explicitly verified free rates must both be zero. |
| `pricing.reasoning` | `disabled` if no reasoning tokens accrue, or `within-output-cap` if the output limit includes all billable generation at the stated rate. Unknown or separately billed reasoning requires a hold. |

Leave prices unknown if other charges apply, the input size changes the applicable rate, or the request cannot be bounded as specified. The local freshness policy requires observations at most five minutes old and rates checked today in UTC. These are conservative review thresholds. Quota may change immediately. Refresh before any separately authorised execution.

## Interpret the decision

The plan includes three independent text requests, with no retries, tools, caching or additional services. Each allows up to 1,024 total input tokens, including instructions and context, and 256 generated tokens. For review, assume all three could fall within one minute. Both account limits and measured headroom must cover 3 RPM, 3,072 input TPM and 3 RPD. Compare `required` with the reported `project_quota.limits` and `project_quota.remaining` at `observed_at`. This snapshot cannot reserve capacity or promise future availability.

The planning estimate in USD is `(3072 × input rate + 768 × output rate) / 1000000`. It uses decimal arithmetic. The report can show a conditional estimate while quota is on hold. A null estimate means the model, configuration, freshness or pricing evidence is insufficient. The estimate neither measures a bill nor enforces a spending ceiling. The command never sends the three requests.

| Exit | Meaning |
|---|---|
| 0 | Template printed or evidence `ELIGIBLE_FOR_OWNER_REVIEW`. No permission to run. |
| 1 | `HOLD`. Resolve the listed issues and reassess. |
| 2 | Invalid command or unreadable, malformed, duplicate-field or unexpected-field evidence. Keep on hold. |

Even on a free tier, give the owner the exact model, current quotas and headroom, dated rates, request limits, and cost estimate. Agree a separate maximum spend, destination, reviewed inputs, verification plan and explicit approval before execution. No approval, credential or execution path is part of this checker.
