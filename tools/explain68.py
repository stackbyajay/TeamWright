"""Offline counterexamples only. No edits to scores, routing decisions or candidate code."""
import json
from pathlib import Path

from aura.cause68 import explain
from tools import handoff68 as run


def results(home):
    plan = run.frozen(home)
    decisions, _ = run.verified(home)
    return {k:explain(plan['cases'][k], decision['raw']['cause'])
            for k,decision in decisions.items() if 'answer' in decision}


if __name__ == '__main__':
    import sys
    print(json.dumps(results(Path(sys.argv[1])), sort_keys=True, indent=2))
