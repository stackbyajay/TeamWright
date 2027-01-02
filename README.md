# TeamWright

By **Ajay Kumar Nandam** ([@stackbyajay](https://github.com/stackbyajay)), assisted by OpenAI.

TeamWright helps a lead decide how much engineering work can happen in parallel and when a change is ready for human review. It turns a goal into a proposed team, asks for explicit approval, issues bounded assignments and tests the combined result.

The Python package and CLI retain their existing `aura` name. This project is a single-host pilot for trusted Python exercises. It also includes a separate C17 checker.

## v0.8.43 · Reproduce failing examples and verify repairs

[Guided repair](docs/guided-repair-843.md) reproduces an integer-function failure, checks the proposed solution and can search for one unambiguous operator edit. A separate verification step checks the selected source on hidden inputs. See the [adoption checklist and roadmap](docs/adoption-checklist.md) for the original 13 items and the next five milestones.

## v0.8.42 · Verify the delivered application independently

The [recipient workflow](docs/recipient-verification-842.md) verifies an approved, pinned delivery using a separately installed checker and independent fresh cases. Two packages passed and a producer-passing broken package held. [Fresh transfer trials](docs/fresh-comparison-842.md) did not establish an engineering gain.

## v0.8.41 · Compare the local queue with Noodle

[Matched offline probes](docs/noodle-comparison-841.md) exercised the real pinned Noodle scheduler and Git worktrees alongside the local queue. Both use scripted worker transport; a failed upstream default-branch discovery test remains visible.

## v0.8.40 · Retain the earlier passing test inventory

The [adoption release gate](docs/retained-inventory-840.md) binds a full previous result to the first parent and rejects any lost passing method, even when the total rises. Standalone host validation remains separate.

## v0.8.39 · Scope one local model override and delegated task

[Task overrides and delegation](docs/task-adoption-839.md) bind an explicit zero-hosted-budget local profile and bounded effort to one planned module. The ordinary confirmation, queue and independent verification gates remain in force. An owner-issued local capability exposes a single task and limited action. Real cross-user host/service isolation remains unverified.

## v0.8.38 · Compare solo, split and cross-reviewed work

The [offline comparison](docs/arena.md) records who wrote each function, includes discarded proposals and reviews in the budget, and checks the final application. The first pilot stayed on hold after one invalid submission. Track the remaining evidence in the [adoption checklist](docs/adoption-checklist.md).

```sh
python3 -BS -m unittest -v tests.test_arena.ArenaCli
```

## v0.8.37 · Test a reviewer's prediction before changing code

Use the [adoption checklist](docs/adoption-checklist.md) for every iteration and revision. [Record an executable test](docs/review-study.md#test-a-prediction-before-editing-v0837) before asking for a repair. Reproduce the finding, flag control disagreements and preserve the original score.

```sh
python3 -BS -m tools.adoption
python3 -BS -m unittest tests.test_pstack_contracts tests.test_noodle_contracts tests.test_paperclip_contracts
python3 -BS -m aura review-study probe --help
```

## v0.8.36 · Measure what independent review changes

[Replay a historical defect](docs/review-study.md) against its original and fixed revisions. Preserve a first attempt and compare self-review, independent review and a review with advice. The report separates new fixes from regressions and checks whether a peer wins on both problem sets.

```sh
python3 -BS -m aura review-study --help
```

## v0.8.35 · Diagnose and review a multi-file repair

[Investigate a failing project](docs/debug-project.md) using per-test line coverage. Save the diagnosis, hand it to an engineer and check which edits are needed. An independent reviewer can replay the proposed fix, export a tested ZIP and share one reviewed principle with another project.

```sh
python3 -BS -m aura debug-project --help
```

## v0.8.34 · Choose staffing and check progress

[Choose a plan](docs/decisions.md) using a target duration and the measured times of previous local jobs. TeamWright can ask for missing information, hold work that cannot fit or present an eligible design for approval. Compare the saved forecast with the subsequent run. A separate offline scorer compares independent review with self-review under the same source and time limits.

```sh
python3 -BS -m aura decide examples/requirements/capture.txt --answer rounding=floor --window 4100
```

## v0.8.33 · Turn requirements into a proposed team

[Plan from a structured brief](docs/requirement-planning.md). Name the inputs, required outputs and acceptance checks. TeamWright asks for missing choices, compares possible module boundaries and shows which downstream work changes when you revise a requirement. The plan stays offline until you review it.

```sh
python3 -BS -m aura design --requirements examples/requirements/capture.txt --answer rounding=floor
```

## v0.8.32 · Predict a failure before proposing a repair

[Run an offline debugging trial](docs/repair-cycle.md). The worker identifies an executed operation and predicts the next failure before it can edit a module. TeamWright checks the original and proposed code twice, keeps earlier passes visible and requires a separate review. The included worker handles integer threshold comparisons.

```sh
python3 -BS -m tools.debug_trial examples/threshold ../buffer-trial --trusted-code attempt
```

## v0.8.31 · Check a paired application before review

[Reproduce a JSON parsing failure](docs/paired-review.md) and inspect a separate repair proposal. The offline review checks handoff sizes, Python syntax and test expectations against a reviewed public reference. It preserves the original files and repeats the submitted suite. A human reviewer decides whether to accept the result.

## v0.8.30 · Recover an interrupted application repair

[Run the debugging and recovery exercise](docs/debug-recovery.md) to diagnose three seeded faults in the PCM application and check the delivered ZIP after three coordinator interruptions. The workers search a bounded set of operator edits using public tests. No model service is required. The exercise runs trusted code on a Linux host and needs a fresh output directory.

```sh
python3 -BS -m tools.qualify830 --trusted-code ../period-trial
```

## v0.8.29 · Deliver a runnable multi-file application

Try the [PCM period report](docs/application-delivery.md). A parser and a sequence analyser can work in parallel. The command-line task waits for both to pass. The new `aura deliver` command checks an exported application on fresh inputs, exercises error handling and looks for a case where replacing each helper with its starter changes the output. A successful run creates a ZIP with the reviewed source, a working example, instructions, checks and a manifest.

On a trusted Linux x86-64 checkout with Python 3.12, bubblewrap, util-linux, libseccomp and unprivileged user and network namespaces, replay the included example with the following command. Use fresh paths. The demo runs reviewed Python code and tests on your host and uses no provider.

```sh
python3 -BS -m tools.period_demo runs/periods periods.zip --trusted-code
```

## v0.8.28 · Check the task split against the requested outputs

In a project’s `design.json`, add a top-level field such as `"deliverables": ["report"]`. The planner traces each required result back to its inputs. A missing report or a helper whose output never reaches the report now stops the plan before approval. Each worker sees which results it must supply, who needs them and which checks apply to upstream inputs. Existing designs can leave the field out.

[Try the field report example](docs/deliverables.md) or replay the planning and queue checks with `python3 -B -m unittest tests.test_deliverables tests.test_delivery_queue`.

## v0.8.27 · From a request to a reviewed proposal

Start with a [customer discussion](docs/discussion.md). Try giving the lead two conflicting instructions about the same file. It asks which one you want, updates the recap and waits for a separate confirmation. The reader handles simple clock times and percentage thresholds. Review the recap carefully when a request contains aliases, time zones or conditions.

This release brings together the development work since v0.8.13. The [practice checks](docs/qualification813.md) cover additional boundary cases, including elapsed time that crosses midnight. The [knowledge journal](docs/knowledge.md) tracks changes to worker guidance. The [repair exercises](docs/repair-session.md) demonstrate rollback and independent checks. The optional [local proposal](docs/local-delivery.md) and [correction](docs/local-correction.md) tools keep generated source separate from the checkout.

For a short offline check on Linux x86-64 with Python 3.12, run the following from the repository root.

```bash
python3 -B -m unittest tests.test_conversation tests.test_paired_delivery
python3 -B -m aura brief "Show a warning when the battery drops below 20%."
```

The paired delivery helper builds separate developer, tester and integration requests. The team tester sees the contract alone. The final handoff retains the submitted tests. This checks file ownership and visibility. It does not measure model ability or grant permission to run a provider or deploy a project.

## v0.8.25-dev · Independent regression tests

Use `python3 -BS -m tools.local_tester DISCUSSION CONTRACT INTERFACE FAILURE` to preview a test-only request for an existing, confirmed local 8B proposal. CONTRACT is the original public specification. INTERFACE describes how the test can call the program. FAILURE is the observed input, result and requirement. Check the preview for source leaks or private data. Only with approval, append `--run-once` and the displayed fingerprint. Keep the same discussion directory on recovery. The request stores test source as text in `proposal/tester.json`. Follow [the independent review steps](ARCHITECTURE.md#one-correction-and-an-independent-test-writer) before accepting anything.

## v0.8.24-dev · One local correction

[Review a failed proposal](docs/local-correction.md) and request one local 8B correction. TeamWright keeps the original source and checks runner availability before spending a new attempt.

## v0.8.23-dev · Test a local engineering proposal

[Prepare a local proposal](docs/local-delivery.md) from a confirmed discussion. The program stores a plan, source and tests separately and checks the submission before review. Nothing is applied to your project.

## v0.8.22-dev · Ask before preparing a brief

[Read a customer request with a local model](docs/discussion.md#optional-local-ollama-reading). The lead can use one local Ollama response to help read a request. It asks for missing details and waits for a separate confirmation. The default reader still runs without a model.

## v0.8.21-dev · Confirm the task before starting

[Talk through a request](docs/discussion.md) with the offline team lead. It asks about gaps, restates the work and waits for confirmation. Try `python3 -B -m aura discuss runs/paper --exercise examples/intake21/stationery.json --chat` on a trusted host.

## v0.8.20-dev · Reading counter requirements

The [counter exercise](docs/counter-repair.md) checks what a device must remember when its display rolls over. It can reject an edit that looks correct on screen but loses the running total.

## v0.8.19-dev · Stateful repair from final outputs

The [offline stream exercise](docs/stream-repair.md) traces a rolling state across events and searches for a single consistent change without intermediate answer tables. A tie preserves the original source and identifies where surviving explanations first diverge, when observable in the supplied sequences.

## v0.8.18-dev · Targeted integer repairs

Run `python3 -B -m tools.stage_repair examples/stage18/playback.json /tmp/playback-practice` on a trusted development host. The [targeted repair guide](docs/stage-repair.md) explains the bounded edit search, independent checks and recovery. The public command makes no provider requests.

## v0.8.17-dev · Offline repair practice

Run `python3 -B -m tools.repair_demo` to reproduce the earlier label-printer failure, test rollback and inspect the synthetic control. The [repair session guide](docs/repair-session.md) describes recovery, evidence and the limits of repeat detection. This opt-in path has no model or queue integration.

## v0.8.13 · Engineering repeatability

This public checkout includes the engineering workbench, local workers, review gates, interruption checks and example verification data. The [offline qualification guide](docs/qualification813.md) explains how to run the 20 public practice assignments. Their inputs and reference answers are separate from the private assessment. The public v0.8.13 dispatcher refuses live issuance.

The [research register](docs/TeamWright-Research-Register.md) tracks strengths, gaps and follow-up checks. A test passing on a fixture establishes code behavior on that fixture only.

## PCM reference assessment

[See the 0.8.12 protocol](docs/reference812.md) for the completed historical gain-ramp pilot, public trace, two-stage assessment and spending controls. Run `python3 -B -m aura.reference_run preview` to inspect the proposed requests offline.

## Engineering qualification

[Read the evaluation plan](docs/engineering-qualification.md) for the diagnosis check, single permitted repair, regression measurements and later cost comparison. Review and coding capability are measured separately.

## Run the local team automatically

Run `python3 -IBS tools/clock_demo.py --interrupt` on Linux to watch a PCM timing error trigger a correction and exercise coordinator recovery. The example uses deterministic Python agents. [Read the execution guide](docs/automatic-execution.md) for the trust settings, agent contract and recovery limits.

## Route independent reviews from files

Run `python3 -B -m aura handoffs RUN` on a confirmed mission with required peer reviews. It publishes pending requests, reads reviewer decisions and releases eligible work. [Review the file format and restart behavior](docs/handoffs.md). The verifier still controls trusted execution.

## Separate code review from verification

Run `python3 -IBS tools/peer_demo.py` for a two-developer PCM trace exercise. The queue rejects a wrap-count bug, requires fresh approvals for the correction, runs trusted tests, then hands the combined files to a human. All role inputs in this command are scripted. No model is called.

[Set up independent reviews](docs/peer-review.md) or [check a captured DMA trace](examples/pcm_progress/README.md).

## Persistent local review

The [local review runner](docs/durable-reviews.md) journals streamed answers, monitors separate worker and model deadlines and resumes interrupted workers without resending a spent request.

## Offline assessment after 0.8.10

[Measure a failure before review](docs/row810.md) with a PCM scanner or the archived label task. The offline experiment has no model dispatch, publishing or release permissions.

## 0.8.3 · Verified hybrid repair

[Hybrid WAV investigation](docs/hybrid83.md) chooses an additional measurement to distinguish competing explanations. Independent validation on a separate input must pass before the model can propose a repair.

## 0.8.2 · Measure the faulty scanner

[Measured PCM16 diagnosis](docs/measured82.md) records the verified helpers and original scanner during the same execution. A worker must predict withheld positions, supply a matching arithmetic rule and pass an independent check before any repair.

## 0.8.1 · Check a fault prediction before repair

[PCM16 prediction and correction](docs/prediction81.md) tests a proposed cause against a measured trace, returns a public counterexample and checks the correction for regressions. A separate verifier must approve the prediction before scanner work is released.

## 0.8.0 · One complete local audio repair

The [PCM16 project](docs/wav80.md) runs two helper repairs, a verified diagnosis and a dependent scanner through one ordinary workforce queue. The WAV reader reports full-scale samples in frame units. Use the offline control to exercise the same workflow without model calls.

## 0.7.9 · Investigate the failure before repair

The [evidence comparison](docs/evidence79.md) gives two repair workers equal allowances and the same typed output format. One sees fixed measurements. The other receives examples selected after running additional boundary checks. The evaluator rejects a regression against either earlier implementation.

## 0.7.8 · Reuse verified tools and reconstruct from measurements

The [reconstruction study](docs/reconstruction78.md) rechecks a matching tool first. New repair work compares two local workers who receive identical failure measurements. Only one can see the broken source. The grader detects repeated behavior even when an expression changes.

## 0.7.7 · Test a draft before submitting it

The [self-test workflow](docs/selftest77.md) gives the local worker one opportunity to correct a visible failure. It preserves the original draft, keeps private checks separate and compares direct reconsideration, exact failure feedback and deterministic test feedback under the same limits.

## 0.7.6 · Repair beyond a supplied menu

The [local comparison](docs/independent76.md) tests whether a worker can cite the observation behind a changed diagnosis, create a repair when all supplied programs are wrong, or abstain. The full verification and architecture review procedures are retained.

## 0.7.5 · Link investigation, diagnosis and repair

The [queue experiment](docs/investigation75.md) selects observations that distinguish competing interpretations and requires concrete counterexamples for changes. The archive preserves the original study, the citation correction, its separate first-repair check and the architecture review.

## 0.7.4 · Investigate before repairing

The [paired investigation](docs/investigation74.md) compares two fixed observations with two disagreement-based observations for each of three repair methods. Every release now has a documented [architecture review](docs/architecture-review.md) and an offline alignment check.

## 0.7.3 · Compare three repair methods

The [repair comparison](docs/hybrid73.md) uses a shared diagnosis for two model workers, a public search for two candidate selectors and independent verification before integration. The release includes a reusable catalog and an offline replay.

## 0.7.2 · Compare feedback and reject regressions

The [paired feedback trial](docs/repair72.md) compares six errors with three errors and three behaviors to preserve. It blocks regressions per input, checks stored tools again before reuse and evaluates a separate deterministic repair search.

## 0.7.1 · Coach a rejected diagnostic and transfer a verified tool

The [feedback trial](docs/feedback71.md) compares model corrections with and without independent counterexamples. A second task creates a circular sensor rule and tests reuse in an overnight schedule. The queue and verifier gate each handoff.

## 0.7.0 · Verify proposed tools before releasing repairs

The [diagnostic trial](docs/tools70.md) tests a model-proposed rule, a separately verified recovery and reuse across three small programs. The SQLite queue holds dependent work when a checker fails. A targeted edit, a full function rewrite and a deterministic adjustment share the same acceptance checks.

## 0.6.9 · Choose and verify PCM diagnostics

The [diagnostic selector](docs/diagnostics69.md) compares measurements, asks for further evidence where necessary and proposes bounded arithmetic tools for previously unregistered patterns. An independent review controls admission to a reusable library. The paired repair study compares a constrained expression edit with a full function rewrite after a separate diagnosis check.

## 0.6.8 · Preserve the verified rule across a repair handoff

The [paired repair comparison](docs/handoff68.md) binds a diagnosis to the original receipts and gives both workers the same verified correction. One can replace only the nonnegative hit expression and the other can rewrite the consumer. An offline checker shows where an explanation conflicts with the measurements.

## 0.6.7 · Verify an arithmetic rule proposed by a local worker

The [calculator comparison](docs/trace67.md) keeps the per-period trace and compares direct numerical answers with a model-proposed rule. The calculator checks the rule on both recordings. An independent answer key and a separate formula check protect the repair decision. Run the offline regressions with `python3 -B -m unittest tests.test_trace67`.

## 0.6.6 · Compare two views of the same evidence

The [local PCM trace comparison](docs/trace66.md) checks two ways to present per-period measurements. Before allowing a repair, it requires the first disagreement and a correct prediction on a separate recording. Use the offline replay to inspect the four recorded diagnoses.

## 0.6.5 development · Local repair with a separate diagnosis

The [local queue rehearsal](docs/local-recovery65.md) makes a verified explanation an ordinary prerequisite of the repair ticket. Both producer tasks and the diagnosis must pass before the repair task can run. Run the offline rehearsal from a source checkout with `python3 -B -m tools.local_recovery65`. It cannot request inference and provides no evidence of autonomous repair.

The [clipped audio assignment](docs/clip65.md) adds two producer tasks, a separate diagnosis and a repair checked against the actual results of both helpers. Run the offline control with `python3 -B -m tools.clip65`.

## 0.6.4 · Recover an archived audio project

The [audio recovery study](docs/blocks64.md) reuses two verified producer submissions and reopens their consumer. A local 7B model must explain a measured error and predict the correct index for another recording before the queue can accept a repair. The study keeps imported reference code separate from model responses.

## 0.6.3 · Verify the first wrong internal state

The [state diagnosis study](docs/state63.md) runs additional examples and compares predictions with and without their output evidence. Each model must locate the faulty statement, choose its cause and predict the first incorrect state and its correct value. Only a verified diagnosis can release a repair. The study is local to Ollama.

## 0.6.2 · Does a measured trace help?

The [paired trace study](docs/trace62.md) compares diagnosis with and without measured outputs on three controlled failures. A correct diagnosis must identify the faulty statement, its cause and a second input that exposes the same fault. Each accepted diagnosis unlocks one repair. The offline judge checks every replacement against the original examples and withheld cases.

## 0.6.1 · Diagnose before repairing

The [diagnosis study](docs/diagnosis-0.6.1.md) compares models on the same three failing functions. A worker has to identify the first wrong output, both values, the cause and a matching source line before it can submit a repair. The verifier keeps the original source unless a replacement passes the entire suite.

[Limit handling](docs/limit-handling.md) for new diagnosis jobs flags a reached allowance, records any excess and continues eligible projects without retries. Operators can replay the reasons and cost breakdown. Historical studies remain frozen.

## 0.6.0 · Compare repair strategies on the same failure

[QuietCut](docs/quietcut-0.6.0.md) starts with fresh local model output for two PCM functions. TeamWright reproduces public failures and gives each policy the original code and measured evidence. It compares limited edits with complete rewrites under equal allowances, keeps every rejected reply, and checks the integrated result after closing the collection.

## 0.5.9 · Recover a failed project

[Autonomous recovery](docs/recovery-0.5.9.md) starts with the exact final submissions of an archived, blocked sensor pipeline. A separate local job rechecks the public failures, requests replacements and preserves rejected attempts. After closure the verifier reruns every original component and integration test and names any lost passes. The old job stays blocked.

## 0.5.8 · Diagnose one failed component

[Public diagnosis and local repair](docs/repair-0.5.8.md) can prepare a separate correction for a blocked consumer while preserving the original queue and its approved helpers. The same runner accepts standalone exercises. It checks repeated drafts, requires fresh verification and records private regressions by row.

## 0.5.7 · Verify the combined answer

Approved local workforce jobs can now pass verified helper source directly into a worker's read-only context. Opted-in integration suites check whether the answer uses both results. A separate matched exercise runner preserves the first draft and permits one correction based on public evidence. The [operator guide](docs/live-0.5.7.md) covers approval, offline preparation, collection limits and replay.

## 0.5.6 · Pass verified work to an integrator

An integration worker can now receive the two actual helper implementations after a public check of each one. The [four-way comparison](docs/collaboration-0.5.6.md) measures this alongside a solo coder, a fixed team and the same dynamic team working from contracts alone. A separate local queue command can assemble a read-only view of verified direct dependencies for an active, approved assignment.

For the 0.5.6 offline controls, use `python3 -B -m unittest discover -v -p 'test_*56.py'` on Linux with libseccomp. The distribution includes the complete record and a second, independent audit in `Evidence/collaboration`. The tests use fixtures. Replaying a saved result spends no model calls.

[Architecture](ARCHITECTURE.md#056--verified-work-between-roles) · [Independent findings](docs/review-0.5.6.md) · [Operator checklist](skills/organisation/collaboration.md)

## 0.5.5 · Compare solo, fixed and dynamic assignments

[Inspect the protocol](docs/comparison-0.5.5.md) to see how three original Python assignments are distributed to a single coder, a fixed team and a team matched to declared skills. The coordinator reserves equal budgets and keeps hidden checks out of all requests. All three methods use the same local model. A separate verifier scores the saved output. Run `python3 -B -m unittest discover -v -p 'test_*55.py'` for the offline controls.

[Architecture and legend](ARCHITECTURE.md#055--three-way-engineering-comparison) · [Findings and corrections](docs/review-0.5.5.md) · [Operator checklist](skills/organisation/comparison.md)

## 0.5.4 · Route and delegate engineering work

[Prepare a team](docs/allocation.md) from the current workforce, skill coverage, availability and reviewed outcomes. The lead can check how a local configuration performed on the same class of work, compare capacity and estimated costs, and show who could take over. [Delegate ready assignments](docs/delegate.md) within the owner's confirmed scope. A withdrawn employee or conflicting file leaves its ticket unspent and independent work can proceed.

Try the two-worker recovery example with `python3 -B -m tools.delegation_study54`. It uses trusted local fixtures. Run `python3 -B -m unittest discover -v -p 'test_*54.py'` for the 36 new checks. No hosted inference or unattended service is enabled.

[Architecture and legend](ARCHITECTURE.md#054--routing-and-autonomous-delegation) · [Review findings](docs/review-0.5.4.md) · [Operator checklist](skills/organisation/delegation.md)

## 0.5.3 · Prepare a model change

The lead can now [look up evidence by task](docs/model-advice.md), [queue a verified reply](docs/coordination.md) and [check Gemini quota and estimated cost](docs/readiness.md) before presenting a scope for approval. The [LARK rehearsal](docs/gemini-pilot.md) checks the original handoff, a missing-information control, recall and practical application. A failed recall blocks the final attempt.

Try the offline checks with `python3 -B -m unittest discover -v -p 'test_*53.py'`. To see the input required before pricing a pilot, use `python3 -B -m aura.readiness --template`. The new commands cannot contact providers or send email. A hosted run and automatic mail delivery remain separate work.

[Architecture and legend](ARCHITECTURE.md#053--provider-readiness-and-independent-review) · [Reviewer findings](docs/review-0.5.3.md) · [Operator checklist](skills/organisation/provider-readiness.md)

## 0.5.2 · Practical qualification and review planning

A replacement employee must recall the reviewed facts and apply them to a concrete input. A previous recall pass remains auditable. The lead can consult verified historical observations and propose one or two additional reviewers alongside the verifier. The offline Muse check exchanges a fixed value twice without running engineering work.

[Practical exams](docs/practical-qualification.md) · [Review plan](docs/review-plan.md) · [Capability registry](docs/model-registry.md) · [Muse exchange](docs/handshake.md) · [Independent checks](docs/review-0.5.2.md)

From the extracted source root, run these offline examples with Python 3.11 or newer. The restricted benchmark replay needs Linux with libseccomp.

    python3 -B -m aura scope examples/pcm
    python3 -B -m aura design tests/fixtures/summary/design.json
    python3 -B -m aura.handshake probe
    python3 -B -m unittest discover -v -p 'test_*52.py'

## 0.5.1 · Switching the model behind an employee

Keep a project identity and independently reviewed handoff when the model changes. Require fresh onboarding and trial evidence. The technical lead can configure different providers for different employees. The main coding queue accepts Python modules and has a separate C17 checker.

The local trials test a 3B-to-7B transition and 25 separate coding tasks. They distinguish recall from application, and raw output formatting from functional correctness. To run the new offline controls use `python3 -B -m unittest discover -v -p 'test_*51.py'`. The restricted coding tests require Linux with libseccomp.

[Model changes](docs/model-change.md) · [Local benchmark](docs/benchmark-0.5.1.md) · [Independent review](docs/review-0.5.1.md) · [Proposed coordination with Muse](docs/muse-coordination.md)

## 0.5.0 · Keep project knowledge across model changes

Register a core engineer or temporary specialist, publish reviewed decisions, check the worker's understanding and prepare a staffing offer. Changing models keeps the project brief and original audit trail. The replacement must earn fresh evidence.

Try `python3 -B -m unittest tests.test_workforce50 tests.test_benchmark50` for an offline walk through replacement, handoff, replay and the one-attempt runner. The benchmark guide separates the five custom audio exercises from the first ten public OpenAI HumanEval tasks. Linux with libseccomp is required to execute the restricted HumanEval checks.

[Team operation](docs/workforce.md) · [Benchmark handoff](docs/benchmark.md) · [Architecture and legends](ARCHITECTURE.md) · [Verification](docs/review-0.5.0.md)

## 0.4.9 · Plan around the task and the people available

Give the lead a named roster. The lead studies the work, proposes which core members and specialists to use, and highlights missing skills. A slow historical request becomes a warning in this workflow. Only the agreed operational limits can stop the request. The programme manager compares observed work with the original range and keeps reviewed lessons for the next offer.

```sh
python3 -B -m aura staff docs/capacity/vibration.json docs/team/vibration-roster.json
python3 -I -B tools/check_team49.py
```

The first command produces an unapproved draft. The second runs a five-module rail freight simulation, including a failed validator, an early finish and a fresh integrated control. It uses local fixture code. No provider or API key is needed.

[How the team works](docs/team.md) · [Timing and lessons](docs/retrospective.md) · [Sharing resources](docs/resources.md) · [Architecture and legends](ARCHITECTURE.md) · [Independent review](docs/review-0.4.9.md)

## 0.4.8 · Capacity and recovery

A routed plan can now use measured or estimated startup, prompt and generation rates. The lead compares demand with each profile's time and output limits, reserves the remaining jobs' budget and presents only affordable assignments for approval. Managers can distinguish a timeout from a code defect, identify unaffected work and suggest a replacement for a new decision.

Try `python3 -B -m aura design docs/capacity/vibration.json` for a deliberately blocked planning scenario. Run `python3 -I -B tools/check_capacity48.py` to see independent work, a failed handoff and a separately approved simulated recovery. Neither command contacts a live model.

[Operating guide](docs/capacity.md) · [Architecture and legends](ARCHITECTURE.md) · [Verification record](docs/review-0.4.8.md)

## 0.4.7 · Supervising a team

A lead can now match modules to approved provider profiles, distinguish trial assignments from prior evidence and stop when coverage is missing. The programme manager shows each failed dependency, the work that can continue and the owner responsible for recovery. Publication remains an owner decision.

Run `python3 -I -B tools/check_supervision47.py` for the six-module offline exercise. It uses previously reviewed examples and simulated engineers. See the [operating guide](docs/supervision.md), [architecture and legend](ARCHITECTURE.md) and [qualification record](docs/review-0.4.7.md).

## 0.4.6 · One targeted repair

The lead can give a local engineer a numbered draft and one symptom for each failing public test. The engineer proposes line edits within the remaining budget. The verifier inspects the rebuilt code before testing it. A missing response can be recorded and closed without issuing a second request.

Run `python3 -I -B tools/targeted46.py preview` for an offline preview. See the [operator guide](docs/targeted.md), [architecture and legend](ARCHITECTURE.md) and [trial results](docs/review-0.4.6.md).

## 0.4.5 · Public tests and one bounded correction

An engineer can now receive the measured failure of its own inspected draft, explain the cause and make one correction within the original budget. Independent grading waits until generation closes. A passing public example never triggers an extra repair.

See the [operator guide](docs/feedback.md), [architecture and legend](ARCHITECTURE.md) and [verification record](docs/review-0.4.5.md). Run `python3 -I -B tools/feedback45.py preview` to inspect the task without making a model call.

## 0.4.4 · Solo and manager-guided engineering

Does a brief manager intervention help an engineer solve the same problem under a fixed total budget? The comparison uses one DMA planning assignment, identical public inputs and a separately reviewed test inventory. Both attempts pay for all their own model requests. The verifier inspects anonymous submissions before testing them.

Use `python3 -I -B tools/compare44.py preview` to inspect the contract without making a model request. See the [comparison guide](docs/paired.md), [architecture and legends](ARCHITECTURE.md) and [results and limitations](docs/review-0.4.4.md).

## 0.4.3 · Manager advice and corrective delegation

A direct manager can ask an engineer a question, break a module into steps linked to acceptance checks, assess a handoff and propose a correction. A failed ticket stays closed. The owner reviews the new plan and confirms it before any new engineering work starts.

Run `python3 -I -B tools/check_coaching.py` to replay a six-module PCM assignment with reviewed teaching code. It exercises a real verification failure, a separate corrective mission and an independent replay. The manager and engineers use scripted adapters and simulated approval. The [review record](docs/review-0.4.3.md) covers the separate local model previews and their limitations.

[Manager commands](docs/coaching.md) · [Architecture and legends](ARCHITECTURE.md) · [Recorded results](docs/qualification/0.4.3/checks.json)

## 0.4.2 · Hierarchical delegation

The lead can inspect teams and cross-team handoffs before approval. Domain managers can release eligible work within their branch. The programme manager tracks deadline risk and directs failed work to its owner. A blocked mission can produce a revised proposal that requires fresh confirmation.

Try `python3 -I -B tools/check_delegation42.py` from a trusted checkout. It checks a six-module stereo PCM report, then deliberately admits a Boolean where an integer is required. The independent verifier rejects the faulty module and the queue preserves unaffected work. The exercise uses simulated consent and reviewed teaching code.

[PCM walkthrough](docs/TeamWright-Delegation-0.4.2.html) · [Operator guide](docs/delegation.md) · [Architecture and legends](ARCHITECTURE.md) · [Review and evidence](docs/review-0.4.2.md)

## 0.4.1 · Parallel orchestration

Two engineers can propose changes concurrently. The programme manager tracks their assignments, reports blocked work and stops for human inspection. In the build summary example, the final report waits until the count and target have both passed independent verification.

Run `python3 -I -B tools/check_parallel.py` from a trusted source checkout to test concurrent work, cancellation and coordinator restart. It uses fixed teaching solutions and simulated approval. It makes no model calls.

[Operator guide](docs/parallel.md) · [Architecture and legend](ARCHITECTURE.md) · [Verification and limits](docs/review-0.4.1.md)

## Try it without a provider

Use Python 3.11 or later on Linux or another POSIX host. From the repository root, run the following three commands. No account, model download or service is needed.

```sh
python3 -B -m aura design examples/fieldlog/design.json
python3 -B -m aura demo runs/first-demo
python3 -B -m aura audit runs/first-demo examples/pcm --rerun-trusted-code
```

The first command compares worker limits for a board telemetry report. A parser and a window merger can run independently. A summary requires verified results from both. These estimates include one independent reviewer and a final integration check.

| Engineering slots | Low estimate | High estimate | Implication |
|---|---:|---:|---|
| 1 | 36 min | 72 min | The two independent jobs run in sequence |
| 2 | 28 min | 56 min | Both jobs start together |
| 3 | 28 min | 56 min | The third slot is idle while the summary waits |

These are planning scenarios. Actual time depends on model speed, the time needed for review and available resources. The example includes the public planning contract. Its held-out grading materials stay outside this repository.

The second and third commands exercise the scheduler and verifier with reviewed PCM teaching files. The demo uses a simulated confirmation and stored source code. It makes no model request. Choose a fresh run directory for each demonstration.

## Work with a real assignment

1. Start with `python3 -B -m aura design --goal "Describe the required result"`. The default interview is offline. With an explicit `--profile`, the selected provider can propose contracts for review.
2. For an executable exercise, a trusted project author supplies matching briefs, starter modules, public checks, private checks and an integration suite. See [the project guide](docs/team-design.md).
3. Present the plan with `python3 -B -m aura new runs/job path/to/project`. Review ownership, missing decisions, staffing, costs and deadlines. Only an explicit yes to the current offer releases tickets. No pauses the job. A correction requires another presentation.
4. Use the selected worker or ask the configured model for an inspectable proposal. A designed job allows one engineering proposal request per assignment. Optional manager calls have separate bounds. Expired or conflicting results are rejected.
5. Review the proposed source before executing it. Require independent component checks, then integration, then the owner's release decision. Keep incomplete, failed and untested outcomes visible.

## Architecture

```mermaid
flowchart TD
    G["Goal and requirements"] --> P["Lead compares team sizes"]
    P --> A{"Owner decision"}
    A -->|Revise| P
    A -->|Pause| H["No dispatch"]
    A -->|Approve| Q["Local queue"]
    Q --> W["Eligible worker"]
    W --> V{"Independent checks"}
    W -->|Expired| B{"Attempt left?"}
    B -->|Yes| Q
    B -->|No| X["Escalate"]
    V -->|Failed| X
    V -->|Release dependent work| Q
    V -->|All verified| J{"Integration"}
    J -->|Failed| X
    J -->|Passed| R["Owner review"]
```

**Legend** — Rectangles show work or recorded states. Diamonds show decisions. Arrows indicate the next permitted transition. A failed prerequisite blocks its dependants. Other eligible work can continue.

## Configuration and verification

- [Architecture and recovery diagrams](ARCHITECTURE.md) show the current workflow, proposed integrations and review checklist.
- [Team design and approval](docs/team-design.md) describes data contracts, roles and planning limits.
- [Local profile examples](docs/local-comparison.toml) and [hosted provider examples](docs/hosted-profiles.toml) use explicit selection. They contain no API keys.
- [VPS validation](docs/vps-validation.md) separates offline qualification from an optional hosted call.
- [Third-party notices](vendor/pstack/README.md) document the pinned pstack material.

Use `python3 -B -m unittest discover -v` to run the included regression suite. A C17 compiler and Make are needed for native exercises. Run `python3 -B -m aura --help` for all commands.

**Execution boundary** — The Python test runner uses temporary directories on the current machine. It does not isolate untrusted code from host resources. Inspect code and use an appropriate separate environment before executing external submissions. Keep credentials, working databases, private fixtures and raw conversations outside commits. A successful run permits human review only. TeamWright never publishes a release automatically.
