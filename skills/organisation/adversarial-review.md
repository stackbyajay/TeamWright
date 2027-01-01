# Review each development increment

Use a fresh reviewer outside the implementation context. Request independently reproducible evidence. Try known-wrong and known-correct cases, invalid input, incomplete tests, stale results, repeated claims, restart, interruption and scope overlap as relevant. Focus on ordinary functional correctness and reliability.

Record each finding against the affected behaviour, with the smallest reproduction, impact, fix and regression test. Recheck the correction. Run the entire existing suite after a change. Distinguish physical hardware, live model calls, independent agent assignments, simulations and frozen replay. No green unit-test count substitutes for a real task. Stop release if a material blocker remains.
