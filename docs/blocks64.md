# Replaying the block peak recovery

The 0.5.6 solo response at slot 26 contains two working helpers and one consumer that returns local offsets. The source, archive record and receipt are pinned by digest. The archived model ran on an engineering exercise. This study makes no production or deployment claim.

## Conditions and budget

Two fresh queue missions validate the same historical helpers before a single local Qwen2.5-Coder 7B session. The first diagnosis sees both sources and the incorrect public output. The second also sees each measured helper call on that input. Both must identify the cause, the first wrong block, the local position, the expected sample position and a prediction for a different input. They share no chat history. The fixed order and possible prompt caching preclude timing conclusions.

Each condition has one diagnosis capped at 3,072 input tokens, 256 output tokens and 300 seconds. A fully correct response unlocks one repair with caps of 3,072 input tokens, 512 output tokens and 600 seconds. No pooling or retries. The collector records exceeded limits and continues eligible work. The archived 0.6.3 packet is replay-only.

## Verification

In the private evidence bundle, run the following from the directory containing TeamWright and evidence.

```sh
python3 -IBS TeamWright/tools/judge64.py evidence "$(cat logs/7b.txt)" | cmp - evidence/grade.json
```

The replay verifies the collector, prescribed prompts, exact historical sources, ticket identities and proposal hashes. Each canceled ticket must have no imported code, integration or candidate export. The trusted queue imports are recorded as fixtures. The live calls happened through the separate local collector. Only previously inspected code with an independently approved digest may enter the ordinary Python runner.

The historical grade still covers 15 checks. A separate isolated child verifies one split on the original samples and one peak call per block in order. On blocks with more than one sample, the child changes one returned position at a time and checks the corresponding absolute result. These checks supplement the historical dependency test, which also rejects unused split results. A passing reference run must also pass the queue's integrated submission and audit.

## Observations

Both local replies chose the correct cause. The first got four of five fields right. The measured condition got one right. Both gave 1 for the second input, where its last block begins at sample 2 and the correct global index is 3. Neither earned a repair. The separate hand-written reference passed. The next experiment should distinguish a model choosing the wrong coordinate system from inability to implement an independently verified fix. Keep the held-out prediction and prohibit retries on this example.
