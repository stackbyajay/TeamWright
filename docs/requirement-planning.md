# Plan work from a structured brief

Use this path when you know the outputs and acceptance checks and want TeamWright to propose module boundaries. It runs locally without a model, project directory or queue. For an open conversation, start with [discussion](discussion.md). For a specific ownership map, use [design contracts](team-design.md).

## Try an audio capture report

Run from a checkout. Use fresh output names. Keep the full JSON response private because it includes the original brief and decisions.

```sh
python3 -BS -m aura design --requirements examples/requirements/capture.txt
python3 -BS -m aura design --requirements examples/requirements/capture.txt \
  --answer rounding=floor --write ../design.json > ../first.json
python3 -BS -m aura design ../design.json
python3 -BS -m aura design --requirements examples/requirements/capture.txt \
  --answer rounding=ceiling --previous ../first.json > ../second.json
```

The first command asks how to round fractional microseconds. The second considers seven legal ways to group the work. The selected split uses three modules and two handoffs between modules. Separate ownership of all five outputs would need five handoffs. The high estimates are 68 and 72 minutes respectively. These are estimates under the same scheduling assumptions. They exclude waiting for approval and extra peer reviews.

The final command changes the check for `delay`. The plan traces the effect to `report` and leaves the unrelated gap calculation alone. The original file stays unchanged. Repeat all applicable answers each time. Use `--cap` for one to four concurrent builders and `--budget` for a positive planning deadline in minutes. `aura plan` is an alias for `aura design`.

## Write a brief

Start with the [example](../examples/requirements/capture.txt). Use UTF-8 text, one statement per line. Use spaces for indentation. Blank lines and lines beginning with `#` after trimming are ignored.

| Statement | Meaning |
| --- | --- |
| `Goal: ...` | State what the work should accomplish. |
| `Outcome: ...` | Describe the observable finished result. |
| `Constraint: ...` | Give one or more separate constraints. |
| `Inputs: raw, rate` | Declare every external input. Use `none` when empty. |
| `Deliver: result` | Name one or more final outputs, separated by commas. |
| `Ask rounding: How to round? \| floor \| ceiling` | Optional decision with two to 32 distinct choices. |
| `Produce delay from raw, rate \| Round using {rounding}. \| elevated` | Declare each output once, its inputs and a check. Risk defaults to `standard`. Use `from none` for a constant. |

Names start with a lowercase ASCII letter and contain up to 64 lowercase letters, digits or underscores. Reserve `none` for empty input lists. Use placeholders in goals, outcomes, constraints and checks only. A choice cannot change the dependency graph. Edit the brief itself to change a dependency. Separate fields with literal pipes. Braces are reserved for decisions. Keep each text field within 4,096 characters after substitution and the brief within 512 lines and 65,536 characters. The same character limit applies to the combined prose after substitution.

The parser checks declarations and known placeholders. It cannot determine whether arbitrary prose is complete, whether two English sentences contradict each other or whether a test is sufficient. State alternatives as explicit decisions. A human must still assess the requirements and fixtures.

## Inspect the result

Read the JSON `status` even when the command exits successfully.

- `NEEDS_INPUT` lists unanswered decisions in `questions`. No contract is exported.
- `NEEDS_REVISION` identifies issues, such as an unsupported line, a duplicate producer, missing dependency, cyclic work, unused input, lost output or infeasible deadline. Line zero denotes a whole-brief issue. A blocked schedule can still show estimates. No contract is exported.
- `DRAFT` includes an ordinary `design`, task assignments, source lines in `trace`, checks and paths to the final outputs. Only a draft can create a new file through `--write`. No status approves work or calls a provider.

TeamWright enumerates connected groups of up to three outputs over one to seven products. A direct or internal dependency must link each group. Elevated outputs always have their own owner. A split that creates a cycle between owners is discarded. Each remaining split goes through the existing design estimator with three workers by default, 1,024 output tokens per call, 12,288 total and 60 seconds per call. These are planning limits. This command does no inference.

Feasible splits come first. The tie breakers in order are lower high and low scenario times, fewer distinct producer-to-consumer module pairs, fewer calls, fewer concurrent slots and lexical group order. The estimator chooses the slot count within each split. When a deadline is specified it prefers the fewest slots meeting the conservative ceiling. See `search` for the selected option, up to three alternatives and the one-module-per-output comparison. These rankings apply only to the declared grouping rules and scheduling model.

## Revisit a decision

Pass the full JSON of an earlier draft to `--previous`. The planner checks its digest and reconstructs the earlier plan from its source, answers and limits. The digest detects accidental changes. Anyone with write access can replace the entire record. Keep a trusted copy if provenance matters.

`revision.changed` names added, removed and directly edited products. `affected` includes dependent products across the prior and new graphs. Global scope changes conservatively affect everything. `reassigned` tracks changes in module membership. Limits are compared separately. A held brief defers comparison until a new draft exists. The planner compares one earlier draft and does not establish a chain of authenticated approvals.

For an actual mission, place the reviewed design in a project as `design.json`. Supply each generated module's starter, written brief, public tests and independent private tests, plus an integration test. Inspect the new scope and confirm it through the ordinary intake flow. Editing a source brief alone leaves an exported design unchanged. Regenerate the design and present the updated project for review. A changed design invalidates the earlier offer.
