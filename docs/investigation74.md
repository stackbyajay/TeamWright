# Does investigation improve repair?

This local trial compares two ways to spend an allowance of two new observations. Each starts with the same broken predicate, six labeled examples and one unlabeled input for diagnosis. Four new functions exercise the last nonempty data chunk, a signed residue, reserved ring capacity and a scanner that reverses at each end.

## Investigation and control

A bounded public edit search proposes up to 2,048 alternatives per task. The original five highest-ranked expressions stay fixed. The shared observation service runs their predictions on the permitted input grid, excluding the original seven inputs. It only receives the two requested labels per policy. Both policies use the same grid and prediction table.

- Fixed takes the first two inputs in a reproducible hash order.
- Targeted first collapses equivalent prediction vectors. It maximizes pairwise disagreement between distinct behaviors with the highest current public match count, then across the whole menu. Ties follow the same hash order. It rescales the scores after the first measurement and omits that input from the second selection. Repeated separation of a pair can occur.

The model gives a provisional defect choice and prediction. Each policy independently receives that exact answer, its own two measurements and one chance to reconsider. A correct cause and predicted Boolean are both mandatory. Only then may a model write an expression or choose one menu entry. Deterministic repair independently ranks the updated menu using public matches, losses, depth, node count, length and text. It receives no diagnosis. The AI writer never sees candidate source. All methods use the same upstream investigation service, including its deterministic predictions.

Each model arm has one provisional and one revised diagnosis plus one repair at most. All calls use the same local model, 512 generated tokens per call, 4,096 context tokens and 300 seconds. Charging includes shared calls in full. The allowance cannot transfer between tasks. Each arm can submit one repair. No retry, second selection or fallback is available. A failed diagnosis prevents model submission and leaves deterministic work eligible.

For every task the six submissions close before private grades become available. All approaches share a holdout which excludes the union of inputs exposed under either policy. Complete checks cover every legal input. An incomplete or regressive change stays out of integration and out of the reusable catalog. Independent QA repeats the queue checks before integration and human review.

## Reproduction

From the source directory in the private release archive, run these offline commands.

```sh
python3 -B -m unittest tests.test_investigation74
python3 -B -m tools.trial74 ../evidence
python3 -B -m tools.catalog74 ../evidence
python3 -B -m tools.lookup74 ../reuse/catalog.json scan 45 24 1
python3 -B -m tools.alignment ..
```

The full supplied replay also checks original queue tickets, model meters and two independent reviews. Archived records are needed for these commands apart from unit tests. The controlled study uses short formulas with known defect families. It cannot estimate project-scale repair quality or prove the identity of different workers behind a single local model.
