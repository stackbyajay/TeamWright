# Check understanding before assigning work

TeamWright 0.5.2 · [Architecture](../ARCHITECTURE.md) · [Shared knowledge](knowledge.md)

A returning employee, a replacement model and a specialist all use the same project decisions. A model change keeps those decisions and invalidates the former model's onboarding result. For a replacement or returning employee on a new binding, include both a factual check and a [worked application with its own input](practical-qualification.md). The engineer still needs a permitted trial or independent skill evidence and an explicitly approved assignment.

## Prepare a check

1. Select an existing workforce database and project. Register the named member with its exact provider configuration. Publish and independently review the public facts the worker needs.
2. Have a trainer prepare 1–12 short, objective questions. Have a different reviewer check that every question is relevant, unambiguous and answerable from the approved public facts. Both names must differ from the employee taking the check. These are operator-supplied identities on a trusted local host.
3. Keep the question file and answer key private. Store question and answer strings in a JSON array. Each question allows 5–512 characters. Answers allow up to 128 characters. For a first enrolment, an audio exercise might specify a 24-bit word and little-endian byte order. A replacement needs a worked item too.

```json
[
  {"question":"How many bits are in the sample word?", "answer":"24"},
  {"question":"Which byte order applies?", "answer":"little endian"}
]
```

These illustrative values must be replaced with the reviewed answers for the actual project. Keep real keys outside source control and worker packets. The answer key is stored in the local SQLite database. Protect it and its backups.

```sh
aura onboard exam company.sqlite audio questions.json --author trainer --reviewer verifier
aura onboard status company.sqlite audio eva
```

These two commands do not contact a model. The first records the exam against the current public revision. A new exam replaces the earlier one even when its wording is identical. The second reports whether a current proof exists.

## Authorise one provider request

The next command can incur provider charges. Run it only after approving the exact profile, project facts and single request. It looks up the named employee in the specified provider configuration. If the device is shared, use the same resource name and slot count as other work on the device.

```sh
aura onboard check company.sqlite audio eva --config providers.toml --approve-call --resource lab_gpu --slots 1
aura onboard status company.sqlite audio eva
```

The check uses the configured timeout with a 120-second ceiling and a default of 60 seconds. It limits the requested response to the smaller of the profile's maximum and 512 tokens. The normal worker admission rules apply to the named member. Device sharing requires the optional resource and slots arguments together. The call has no automatic retry. A client timeout cannot ensure that work has stopped on a remote server.

The provider sees only approved organisation and project text and the ordered questions. It receives neither the answer key nor other projects, private manager notes, authors, references or engineer test suites. The expected response is a JSON object containing only an `answers` array. Each answer must be a short string in order. Matching preserves letter case and collapses whitespace. Punctuation, ordering, units and other wording matter. One wrong or missing answer fails the entire check.

## Interpret a result

| Observation | Follow-up |
|---|---|
| `PASS` and `READY` | A matching proof exists. Continue with the staffing and owner review process. |
| `FAIL` | Review the public facts, question clarity, selected profile and request conditions. No raw reply or individual answer feedback is published. |
| `REQUIRED` | Check whether the member is active, the exam matches current facts and this exact member binding has passed. |
| `STALE` | The exam, member or public knowledge changed while the provider was responding. A new decision is needed. |

A started check supersedes prior success even if the worker crashes or the latest reply fails. A busy slot prevents the call from starting. A new model, profile setting, employment generation, exam or applicable public knowledge revision needs fresh proof. Unrelated projects and manager-only notes do not invalidate a proof. Every check uses the local database before and after the call. The database transaction closes while waiting for the model.

A passing result demonstrates the tested facts and any supplied worked examples only. It cannot establish general reasoning ability, authorship, long-term memory or code correctness. Custom adapters run trusted local code, and their checks remain marked `FIXTURE`. The software checks binding data and reported model names where available. It cannot verify a remote provider's internal model weights.
