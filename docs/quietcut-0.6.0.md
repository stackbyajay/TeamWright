# QuietCut · targeted changes and complete rewrites

QuietCut is an offline PCM exercise. The first function finds quiet spans, bridging only short internal interruptions. The second converts them to safe, fully aligned mute regions after reserving both edges. The last check group runs both functions together. Inputs are valid Python values. This exercise does not access audio hardware.

## Design

The project has two [public contracts](../examples/quietcut), twelve public examples and a separate private pack with forty component examples and eighteen integration examples. Pin all expectations and the independent check suite before any inference. The worker sees only its brief for the initial implementation. The repair requests add the unchanged first submission, every published example for that module and its observed outcome. No one inserts a fault or substitutes a preferred failed draft.

The local collector fixes Qwen2.5-Coder 3B, Ollama 0.40.26, a 4,096-token context, temperature zero and seed 57. Each of the two initial requests has the same limits as a repair request. Report initial usage separately.

| Rule | Targeted repair | Full rewrite |
| --- | --- | --- |
| Calls for each failing module | One | One |
| Input allowance including cached tokens | 3,584 | 3,584 |
| Output allowance including diagnosis | 512 | 512 |
| Provider time limit | 300 s | 300 s |
| Previous draft and observed results | Identical | Identical |
| Output | Diagnosis and whole function | Diagnosis and whole function |
| Change permitted | Bounded edit | Whole body |

The first function gets the targeted request first. The second reverses that order. Each request is a new single-message conversation. Only one module is assigned per request. If a module passes all its public cases the collector preserves it on both sides. A project without a public failure cannot start the comparison. A malformed or length-limited reply uses its attempt. There is no retry. An incomplete transport or broken accounting stops collection. The collector reserves a conservative UTF-8 input allowance and checks the actual token counts. Budget ceilings can match while realized costs and prompt lengths differ.

### Measurements

A targeted edit must preserve the signature line and at least half the original nonblank, non-comment body lines in order. The grader computes a longest common subsequence, preserving indentation and ignoring trailing whitespace. It permits additions of at most half the original line count rounded up. Each replacement uses a deletion and an addition. The grader disallows packed statements and direct unreachable tails. Textual similarity cannot establish semantic locality. A rewritten function may retain familiar lines, so interpret the measured line counts alongside the requested policy.

The model must supply a nonempty diagnosis. Its correctness requires a separate human or independent evaluation. A syntax-tree repeat, invalid output, unsupported program or out-of-scope edit cannot replace the draft. Each proposed function must pass all its published examples. The raw score includes rejected complete proposals for diagnosis. In the selected score a rejected file leaves the previous file in place. A missing proposal leaves the raw whole-project score unavailable.

The verifier uses the restricted Linux child and requires exact lists, tuples and integers. It checks for input changes and direct aliasing. A component can pass a private example without making the entire project correct. The integrated score uses the real intermediate output, checks its shape and input handling, and grades the final mute intervals. Work that gains tests while losing a previous pass has regressed. Only a complete verified project qualifies for independent review. Extra independent checks remain separate.

### Operational limits

The supplied collector is specific to this exercise on one trusted Linux machine. It does not authenticate another host, predict general programming performance, guarantee complexity, or evaluate arbitrary source trees. Private data lives outside the worker inputs. Evidence hashes need a trusted external record. Preserve failed and stopped directories. No collection can resume after dispatch. Any future inference requires a new owner decision.

## Reproduce the completed run

Use an extracted private archive with CPython 3.11 or later and libseccomp on Linux. From its root run the following.

```sh
sha256sum -c --quiet SHA256SUMS
bash verify-local.sh
cd dev60/TeamWright
python3 -B -m unittest discover -v
make audit capture lab native
```

The first script only replays the recorded local replies. The **plan** command in aura.duel60 describes the next public workload. The **verify** command rechecks both receipts and the **grade** command also requires the frozen private data. The **collect** command contacts a local model. The closed evidence package is for offline reproduction only.

## Separate exploratory comparison

In the first paired run the rewrite worker could see the failed function and retained most of its lines. The additional [source-withheld collector](../tools/clean_rewrite60.py) was designed **after** observing that outcome. Each new request drops the failed-source section from the corresponding rewrite prompt, leaving the public inputs, expectations, actual results, instructions and limits intact. It processes blocks then runs. Its closure binds the two original collections and the supplemental script. It cannot reopen or alter either earlier record.

This is a third policy with its own budget. The original targeted result remains fixed. Report each policy separately and do not choose between the two rewrite samples for a combined score. Different source visibility, actual input usage and ordering limit causal interpretation.
