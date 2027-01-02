# Architecture review for every version

After testing each version and before reporting completion, reconcile the release with the original eight-page architecture and this repository's engineering record. Keep the trusted local workflow, human decision authority and the separation of reporting, scheduling and verification explicit.

1. For every release or same-version revision update the [adoption checklist](adoption-checklist.md), including adverse evidence. Run `python3 -BS -m tools.adoption --base HEAD` on the working tree before committing. Start with the previous release's exact checkpoint ledger. Freeze any proposed scoring changes before inference. Record the comparison design, budgets, provider restrictions, test gates and allowed actions.
2. Review every original page. Classify each as aligned, partial, deferred or deviated. State what changed, cite a checked release artifact and record the remaining gap. Preserve the distinction between current design, proposed service and historical example.
3. Compare every section of ARCHITECTURE.md with the versioned section map. Review new or changed text and update the affected checkpoint links. A change without an updated map fails review. A matching file digest establishes coverage only. An accountable reviewer still assesses the evidence.
4. Independently replay submissions and budget records. Have two separate adversarial reviews challenge the accounting and the technical outcome. Preserve original failures and control results. Document any unfinished work. Award only the checkpoint changes supported by the declared gates. Decrease ratings when evidence is invalidated.
5. Run the alignment command below from the source root in the release archive. Include its output in the release replay. Report architecture alignment, open deviations, percentage changes, evidence and next action in the owner summary. An open deviation needs an explicit disposition before release. Deferred scale-up remains outside local qualification.

```sh
python3 -B -m tools.alignment ..
```

The release root holds the original documents under alignment, the previous and current ledgers under evidence, and a release-specific alignment/review.json. Each reviewed item names a local evidence file. The comparison checks exact page and section coverage, all 30 scores and their arithmetic. The versioned map and report make this procedure repeatable. It runs during the supplied local replay. There is no hosted release enforcement.
