# v0.8.41: compare the actual Noodle scheduler and worktrees

Reference [Noodle 82d2921](https://github.com/poteto/noodle/tree/82d2921c52370f23f29086de81ccfb600939c037), tree `9fccb6bb9d9173922a9f3be74100d738761b4688`. Its archive reconstructed the exact Git tree. The disposable official Go 1.25.11 linux-amd64 archive SHA-256 is `34f14304e856893f4ba30c2cacfe93906e9de7915c5f6aaaf3a81cdccd7ba30b`. Module digests verified against the pinned go.sum, using the Go checksum service for retrieval. Test execution ran without network, with an isolated HOME and local-only Git transport. No upstream repo or existing system installation changed.

## Actual observed comparison

Both arms used the same defective `a.py` and `b.py` toy functions returning zero. The scripted repairs are `x+1` and `x*2`. The combined receiver checks both at 3, 7 and 5. The Noodle arm uses its real Loop.Cycle, real local Git worktrees, a scripted upstream test runtime, no inference, and explicit disposable integration branch. The TeamWright arm uses its real SQLite Queue and verifier. No live provider, scheduling model or token parity is claimed.

| Scenario | Noodle observed | TeamWright observed |
|---|---|---|
| Active capacity 1, cancellation | One active cook, stop it; integration bytes unchanged | One claim, second refused; mission cancellation rejects late submit |
| Capacity 1 while pending review | One pending review, no extra cook yet, integration unchanged | Submitted A retains one slot; B admitted after A verifies |
| Capacity 2, reopen, review and merge | Two isolated worktrees, two pending reviews restored; internal schedule fixture dispatched, no user reissue; approve both and check exact files plus receiver results. Duplicate merge refused | Two submissions, reopen; no duplicate claims; both independently checked; one combined join; duplicate join refused |
| Overlapping file scopes | First worktree merges; second typed Git conflict, first integrated bytes and head preserved, conflicting checkout retained | Reject duplicate ownership at intake; refuse candidate outside its file scope |
| Dependent work | Second stage of one order waits for first stage approval/merge | Dependent DAG task waits for independent verification |

These are matched behavioral scenarios, not identical architectures: Noodle stops a cook rather than cancelling the whole mission in this probe, and orders chain stages rather than arbitrary DAG dependencies. The merge boundary differs; the reference's real Git worktree is not an OS sandbox. Reopening while no user workers are running tests durable review, not abrupt host failure. The comparison neither ranks throughput nor awards a quality advantage.

## Baseline and adverse controls

- Unmodified upstream `go test -json -count=1 -p=1 -parallel=1 ./loop ./worktree`: loop 297 passing test/subtest events; worktree 112 passing events and one failure, `TestIntegrationBranchAutoDiscovery`. Package worktree therefore failed. Git 2.56.1 fetched a disposable file remote advertising develop as HEAD but did not establish `refs/remotes/origin/HEAD`; Noodle fell back to main. Explicit `git remote set-head origin -a` established the ref during separate manual diagnosis. The upstream test was not fixed or skipped. The matched probe sets its intended integration branch explicitly.
- Initial matched probe: 1/3 passed. The restart test wrongly counted the documented injected schedule step as a user redispatch, and the toy project used a trailing-slash ignore pattern which Noodle changed before merge, leaving the root dirty. The corrected test confirms no user work was redispatched and commits the exact ignore rule before creating worktrees. No upstream application source changed. The initial report is retained.
- Corrected extended suite: five of five matched actual Noodle probes and five of five TeamWright probes pass. No full native Noodle qualification or cross-host recovery claim.

## Repeat

Use a clean trusted checkout of the exact Noodle tree. Obtain and independently verify Go and modules in a disposable environment. Review dependencies and the [original probe](../tools/noodle841/probes_test.go) before executing. Copy the probe to `loop/teamwright841_test.go` only in the disposable reference checkout. Run the unmodified baseline before adding the probe. Start each run with a fresh isolated HOME, no credentials, local-only Git, network disabled and one scheduler at a time. Execute:

```sh
GOPROXY=off GOTOOLCHAIN=local GOFLAGS=-mod=readonly go test -json -count=1 -p=1 -parallel=1 -run '^TestTeamWright841' ./loop
python3 -BS -m unittest -v tests.test_noodle841
```

Run the second command in TeamWright; run its full G1 qualification separately. Retain the exact raw result, source-tree pin, probe hash, dependency checks and adverse history outside GitHub. Do not treat passing matched probes as passing upstream's failed default-branch test.
