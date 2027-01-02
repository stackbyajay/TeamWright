# Keep engineering knowledge when people or models change

TeamWright 0.5.0 · [Architecture and legends](../ARCHITECTURE.md) · [Project lessons](retrospective.md)

The organisation keeps a reviewed journal in its local workforce database. A record belongs to the whole organisation or one project. Engineers receive only the current public guidance selected for the project. Keep credentials, hidden checks and raw logs out of this database. Anyone with local access to the database can read its contents.

## Dated research observations

The [research register](TeamWright-Research-Register.md) links each entry to dated sources, project evidence, an accountable role and the next verification step. See [the intake and replay procedure](qualification813.md). Worker packets do not include these records.

## Record an engineering decision

Create the database once with `python3 -B -m aura workforce create team.sqlite` or use an existing workforce database. In the source directory, use the commands below with your database path. The commands never start a model. Each proposal returns an ID. Replace DECISION_ID with that ID after inspecting what the author supplied.

```sh
python3 -B -m aura knowledge propose team.sqlite audio sample_width decision \
  --author jay --source "Audio design review 12" \
  --text "Use 24-bit samples in the capture pipeline."
python3 -B -m aura knowledge history team.sqlite audio sample_width
python3 -B -m aura knowledge review team.sqlite DECISION_ID --reviewer priya
python3 -B -m aura knowledge show team.sqlite audio
```

The topic key `sample_width` identifies one evolving decision within the `audio` project. Use a quoted `'*'` instead of `audio` to propose an organisation-wide rule. Use `standard`, `architecture`, `decision`, `lesson` or `handoff` for the kind. An author cannot review their own record, even with different capitalisation. The operator supplies both identities. The journal records the names but cannot authenticate them.

A pending proposal has no effect on the worker brief. An independent reviewer reads the source and checks whether the text is accurate and safe for the intended audience. To decline a proposal, add `--reject` to the review command. Only an approved record can enter the current snapshot.

| Audience | How to select | What is visible |
|---|---|---|
| Project workers | Default public visibility | Active organisation-wide and matching project guidance. The source field is omitted. |
| Managers | Add `--visibility private` when proposing. Use `show team.sqlite audio --private` when inspecting. | Current manager notes, kept outside the public revision. |
| Historical review | Use `history` with the exact scope and key | Proposals, including their source, review decisions, replacements and retirements for that topic. |

A private note has no effect on the public revision. Teaching future engineers a lesson from a private review requires a separately written, reviewed public proposal. Project and organisation keys remain distinct journal records. Before issuing managed work, TeamWright checks their combined public text for conflicts.

## Resolve conflicting guidance

Run `python3 -B -m aura knowledge show team.sqlite audio`. If `conflicting_topics` is present, inspect the matching public records and their history in both the project and the organisation. For example, a rule requiring milliseconds and another requiring nanoseconds under the same topic would give the worker contradictory units.

- Topic matching ignores letter case. Active public records with the same topic must have exactly the same text, including letter case. Different wording means review is needed, even if the wording might be equivalent. Both records stay available to reviewers.
- A conflict holds the affected managed project because its brief is project-wide. Other projects remain eligible unless their own guidance conflicts. Private, pending, rejected, superseded and retired records do not enter this check.
- Resolve the intended unit with the owner. Have a different reviewer approve a replacement or retire an obsolete record with a reason. Review the resulting brief, refresh the exam and onboarding, then prepare a fresh plan. Never reuse a consumed attempt.
- The check runs for planning, admission and onboarding, including previously saved conflicting plans. A final admission check follows worker pickup. Changing guidance cannot recall a request already sent.

The guard detects topic collisions only. It cannot infer related meanings under different keys or judge free-form instructions outside the journal. The CLI displays public topic names in the hold reason. Source notes and private records stay outside the worker brief.

## Replace a decision and preserve its history

Use `--prior` with the current decision ID, keeping the same scope, key, kind and audience.

```sh
python3 -B -m aura knowledge propose team.sqlite audio sample_width decision \
  --author jay --source "Audio design review 15" --prior DECISION_ID \
  --text "Use 24-bit samples in 32-bit slots."
python3 -B -m aura knowledge review team.sqlite NEXT_ID --reviewer priya
```

The original decision stays current until the replacement is approved. If another reviewer already changed that topic, re-read the current version and prepare a fresh proposal. The earlier pending version cannot overwrite a newer approval. Use the command below when the topic itself is obsolete.

```sh
python3 -B -m aura knowledge retire team.sqlite NEXT_ID \
  --reviewer priya --reason "Capture pipeline retired."
```

Retirement closes the topic key. A later replacement belongs under a new key. The old text remains available through explicit history inspection. A reviewed handoff cannot satisfy a new departure after its own retirement.

## Hand work to a replacement

For the current employee `jay` in project `audio`, use the epoch of the active assignment. The example assumes epoch 1. Describe verified state, open work, references and the next check. Review the draft while that employee is still active.

```sh
python3 -B -m aura knowledge propose team.sqlite audio jay_transfer_1 handoff \
  --author jay --employee-id jay --epoch 1 --source "Build 21 and review 12" \
  --text "Stereo capture passed. Check interleaved four-channel ordering next."
python3 -B -m aura knowledge review team.sqlite HANDOFF_ID --reviewer priya
```

A handoff belongs to one employee, one project and one employment epoch. It must be public within that project. The existing author and epoch are checked when submitting and approving it. The incoming worker receives the reviewed text through the project snapshot. The outgoing worker’s skill evidence remains associated with the original provider profile.

## Limits and recovery

Each project snapshot can contain up to 12 public and 48 private entries including organisation-wide guidance. A proposal line, source or retirement reason must be printable and no longer than 512 characters. If an approval exceeds a limit, consolidate or retire an existing entry. The system never silently discards guidance.

The local journal checks sequence, linked event digests and the saved head on read. An interrupted update rolls back with the enclosing transaction. Keep backups of the full workforce database on a trusted host. Restore an intact backup if the journal is inconsistent. The integrity checks detect accidental drift. A party controlling the database can replace the records and their digests.
