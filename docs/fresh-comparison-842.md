# Fresh engineering transfer: hold (v0.8.42)

These studies use the same checksum-pinned local CPU model for both arms:
Qwen2.5-Coder-1.5B-Instruct Q4_K_M (revision
`f86cb2c1fa58255f8052cc32aeede1b7482d4361`, GGUF SHA-256
`cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046`),
llama.cpp b13917, isolated loopback, no hosted provider. Two fresh cohorts
each contain two weak drafts and one correct control. Public cases and
independent private checks were fixed before execution; every candidate was
graded under the existing sandbox with a restricted source shape. Each arm had
one inference, common 2048-token total ceiling, 384 generated-token ceiling,
temperature zero and 90-second limit; alternating order. No retry or hidden
test feedback. Extra diagnostic context counts in the treatment's token use.

| Study | Cohort A: direct / probe | Cohort B: direct / probe | Decision |
|---|---:|---:|---|
| First, verified public witness | 1/3 / 1/3 | 1/3 / 0/3 | Hold; treatment lost a correct control; five malformed probe outputs |
| Second, new cohorts, common JSON output schema and explicit verified diagnosis | 1/3 / 1/3 | 1/3 / 1/3 | Hold; formatting improved but weak drafts stayed wrong |

24 actual local model calls (5,909 prompt-plus-completion tokens), zero paid or
hosted calls. The second study addresses the first's output-format failure
without replacing the first result. Both miss the two-cohort improvement
requirement. No comparative superiority, model-general conclusion, or score
credit. The raw outputs, frozen exercises and evaluator evidence are retained
privately. A matched prospective human versus agent split (PS3) remains open;
the earlier human choice followed preliminary results. Do not treat an AI
partition as a human one.
