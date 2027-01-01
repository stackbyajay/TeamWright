# Running a persistent project team

An employee is a project identifier, a stable name and a recorded history. A model supplies inference for that employee. A lead can keep a small core team, add a specialist for a specific skill and close that assignment after a reviewed handoff. The software can select registered people and identify missing coverage. The owner controls staffing changes, provider access and budget.

## What follows a replacement

| Item | After a switch | Reason |
|---|---|---|
| Employee name, project, role and history | Kept | A new generation records a new assignment under the same name. |
| Reviewed standards and project decisions | Reissued | TeamWright reconstructs the public brief from the database for the new worker. |
| Private reviewer records and answers | Withheld | Only the local reviewer needs them. |
| Prior skill evidence, onboarding result and active tickets | Unavailable to the replacement | Evidence refers to a particular binding. Check understanding and issue a fresh approved offer. |
| Earlier mission results | Attributed to the original binding | A later switch, departure or rehire cannot change a historical decision. |

The system does not copy model weights or prior chat context. A returning worker knows only what the team recorded, reviewed and supplied. Unknown facts remain unknown. Record decisions before replacing a provider. A replaced deployment behind an unchanged API alias may be indistinguishable to the generic profile system. Prefer immutable model identifiers and explicitly re-enrol on an alias change. The local benchmark additionally records Ollama's model digest.

## Start from a trusted project

Run from the source root. Use an existing provider configuration, a project design containing contracts and a routing.needs entry for each module, and private objective questions. Select a profile name such as eva that matches the employee. Use a new database for a new organisation. Keep it outside the repository.

```sh
export AURA_WORKFORCE="$HOME/company.sqlite"
python3 -B -m aura workforce create "$AURA_WORKFORCE"
python3 -B -m aura workforce enrol "$AURA_WORKFORCE" audio eva --config providers.toml --role core --trial-skill pcm
python3 -B -m aura workforce history "$AURA_WORKFORCE" audio
```

Use the [knowledge guide](knowledge.md) with this database to publish reviewed project facts. A global note alone cannot establish project readiness. Use the [onboarding guide](onboarding.md) to review a question set and authorise a bounded check. An unanswered question, expired record or failure holds the employee. A new exam is needed after a public change, even if someone later withdraws the change.

```sh
python3 -B -m aura onboard status "$AURA_WORKFORCE" audio eva
python3 -B -m aura workforce prepare "$AURA_WORKFORCE" audio source-design.json --write prepared.json
```

Inspect the proposed team, skills, risks and elapsed range. Review the public brief for completeness and confidentiality. Put the prepared design in the project as design.json before the normal [agreement and delivery flow](team.md). Retain the selected database for proposal, approval, claim, pickup and live supervision. During open work the board distinguishes the frozen approval from current admission. A held employee may require fresh onboarding and a new plan. Unaffected members can continue. Historical audit uses the frozen records.

## Close and renew

```sh
python3 -B -m aura accountability capture "$AURA_WORKFORCE" RUN
python3 -B -m aura accountability show "$AURA_WORKFORCE" audio
python3 -B -m aura workforce certify "$AURA_WORKFORCE" PROJECT_DIRECTORY RUN --trusted-code
python3 -B -m aura workforce backup "$AURA_WORKFORCE" new-backup.sqlite
```

Capture records closed delivery outcomes. Certification is separate and runs code. Inspect the source, candidates and test harness before permitting replay in a trusted environment. Only a successfully verified export qualifies. A benchmark score never grants a production skill. Metrics and their denominators are documented in [accountability](accountability.md).

On a model switch, repeat enrol with the changed profile, intended trial skills and `--previous BINDING_ID` from history. Omit the role to preserve the current one. For departure, publish a public handoff for the active epoch and obtain independent review. Then run `python3 -B -m aura workforce leave "$AURA_WORKFORCE" audio eva --previous BINDING_ID`. Rehire uses the latest inactive record ID. Review the staffing gap and start a new offer.

Back up the database before significant changes. Verify the destination, then test restoration on a separate copy and compare the latest IDs to your external record. Keep project trees, closed run folders and provider configuration separately. SQLite provides transactional storage on a trusted local host. Operator names are assertions. Local integrity checks detect inconsistencies within a snapshot. A complete older snapshot can still look valid. Keep one authoritative copy and avoid concurrent divergent restores.
