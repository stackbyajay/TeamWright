"""Offline, post-trial debugging of the two frozen starters on public inputs only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura.dialogue import read
from aura.engineering import digest, require, run_suite
from aura.repair import observe
from tools.verified_repair import TASKS, assignment, fixtures


def trace(task):
    fixtures(task)
    _, _, job, _ = assignment(task)
    return capture(task, job)


def capture(task, job, *, provenance='Post-trial offline execution. Never included in the live prompts.'):
    """Collect bounded line events from an inspected public starter only."""
    files = job['files']
    public = run_suite(files, job['public'])
    witness = observe(job, dict(files=files, public=public))
    module, = files
    lines = files[module].splitlines()
    name = witness['call'].partition('(')[0]
    # The function and its literal invocation are extracted from the frozen public test.
    # No user-supplied code, model output or line-number guesses are interpolated.
    probe = f"""import json, sys, unittest
from {module[:-3]} import {name}

class Execution(unittest.TestCase):
    def test_steps(self):
        history, previous = [], {{}}
        def record(frame, event, arg):
            if frame.f_code is not {name}.__code__:
                return None
            if event in ('line', 'return', 'exception'):
                self.assertLess(len(history), 48)
                state = {{k: [type(v).__name__, repr(v)] for k,v in frame.f_locals.items()}}
                changes = {{k:v for k,v in state.items() if previous.get(k) != v}}
                history.append([frame.f_lineno, event, changes])
                previous.clear()
                previous.update(state)
            return record
        sys.settrace(record)
        try:
            result = repr({witness['call']})
        finally:
            sys.settrace(None)
        print('PUBLIC_STEPS=' + json.dumps([history, result]))
"""
    row = run_suite(files, {'test_public_execution.py': probe})
    markers = re.findall(r'^PUBLIC_STEPS=(.+)$', row['log'], re.M)
    require(row['status'] == 'PASS' and len(markers) == 1, 'missing or incomplete public trace')
    history, result = json.loads(markers[0])
    require(history and history[-1][1] == 'return' and result == witness['observed'],
            'trace did not reproduce')
    steps = [dict(line=n, event=event, code=lines[n-1].strip(), changed_locals=changes)
             for n, event, changes in history]
    return dict(task=task, module=module, input_digest=digest(files), public=witness, steps=steps,
                timing='Local values are sampled just before the displayed line or on return.',
                provenance=provenance)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('task', choices=TASKS)
    cli.add_argument('--check', action='store_true')
    args = cli.parse_args()
    result = trace(args.task)
    if args.check:
        saved = read(ROOT/'evidence/verified-repair'/(args.task+'-steps.json'))
        require(result == saved, 'trace changed')
        print(args.task, 'matched', len(result['steps']), 'recorded steps')
    else:
        print(json.dumps(result, indent=2))
