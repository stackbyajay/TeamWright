"""Durable, single-host admission and escalation for the reviewed row trial."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

from aura import label84, providers, repair, row810, row89
from aura.engineering import digest, require
from tools.trial84 import put

# The recorded draft lost output. Never use it to lower the preservation floor.
REGRESSION = '3b3f76582d99ba4e44a5699ba8c54d20cf3e64ac4248dda00c8bc459d52d4cda'
HISTORY = (('0.8.8', row89.SOURCE), ('0.8.9', row89.SOURCE), ('0.8.10', REGRESSION))


def initialize_controls(directory):
    """Explicitly provision one isolated fixture store, never during dispatch."""
    path = Path(directory).resolve()
    path.mkdir(parents=True, exist_ok=False)
    put(path/'history.json', label84.compact(dict(mode='SCRIPTED', drafts=HISTORY)).encode())


def experiment():
    """A falsifiable contrast, independent of trial name and prompt wording."""
    return dict(baseline=row89.SOURCE,
                hypothesis='The reviewer can locate the controlling branch and predict '
                           'which calls depend on row content after order changes.',
                observations=dict(rows=row810.PROBE, pack_return=row810.MARKER),
                criterion='Exact branch, per-row call counts and changed outputs before coding')


class Campaign:
    """Keep one exclusive claim outside the run. An interrupted claim is spent."""
    def __init__(self, directory, run):
        self.directory = Path(directory).resolve()
        self.run = Path(run).resolve()
        require(not self.directory.is_relative_to(self.run), 'store must outlive run')
        self.claim = None

    def history(self):
        history = providers._decode((self.directory/'history.json').read_bytes())
        require(digest(history) == digest(dict(mode='SCRIPTED', drafts=HISTORY)),
                'missing or changed campaign history')
        return history

    def start(self, plan):
        history = self.history()
        require(digest(plan) == digest(experiment()), 'unregistered experiment')
        # The same contract and intervention cannot be retried under a new version.
        key = digest([row89.SOURCE, plan['observations']])
        path = self.directory / key
        record = dict(trial=self.run.name, history=digest(history), plan=plan)
        try:
            put(path/'reserved.json', label84.compact(record).encode())
        except FileExistsError as exc:
            raise ValueError('experiment already attempted, escalate') from exc
        self.claim = path
        self.claim_hash = digest(record)

    def check(self):
        self.history()
        require(self.claim is not None and
                digest(providers._decode((self.claim/'reserved.json').read_bytes())) == self.claim_hash
                and not (self.claim/'outcome.json').exists(), 'invalid or closed experiment')

    def finish(self, report):
        if self.claim is None:
            return
        self.check()
        require(report['mode'] == 'SCRIPTED' and report['usage']['calls'] == 0,
                'unexpected live credit')
        last = report['rows'][-1] if report['rows'] else {}
        entry = dict(attempt=self.claim_hash, result=digest(report),
                     decision=last.get('decision', 'PREFLIGHT_REJECT'),
                     diagnosis=report['rows'][0].get('diagnosis_sha256') if report['rows'] else None,
                     behavior=last.get('behavior_sha256'), reason=report['reason'],
                     requests=report['usage']['requests'], status=report['status'],
                     mode=report['mode'], qualified=False,
                     next_action='ESCALATE' if report['status'] != 'PASS' else 'FIXTURE_ONLY')
        put(self.claim/'outcome.json', label84.compact(entry).encode())


def screen(previous, proposed):
    """Run inspected source in the same child-process model as the public trace."""
    names = [sha256(s.encode()).hexdigest() for s in (previous, proposed)]
    require(names[0] == row89.SOURCE, 'weakened comparison baseline')
    cmd = [sys.executable, '-IBS', str(Path(__file__).with_name('row_behavior.py'))]
    body = label84.compact(dict(previous=previous, proposed=proposed)).encode()
    proc = subprocess.run(cmd, input=body, capture_output=True, env={}, timeout=15)
    require(proc.returncode == 0 and not proc.stderr, 'behavior check unavailable')
    data = providers._decode(proc.stdout)
    before, after = data['baseline'], data['candidate']
    require([before['source'], after['source']] == names
            and type(data['repeat']) is bool and type(data['complete']) is bool
            and all(type(x) is int and x >= 0 for x in
                    [data['lost'], data['restored'], data['probes'], before['total'], after['total'],
                     before['passed'], after['passed'], before['failed_traces'], after['failed_traces']])
            and before['total'] == after['total'] >= data['probes'] >= 510
            and before['passed'] < before['total'] and before['failed_traces'] > 0
            and after['passed'] == before['passed'] + data['restored'] - data['lost']
            and after['passed'] <= after['total']
            and data['complete'] == (after['passed'] == after['total'])
            and (not data['complete'] or not after['failed_traces']),
            'invalid behavior comparison')
    for metrics in (before, after):
        require(all(type(metrics[k]) is int and metrics[k] >= 0
                    for k in ('probes_passed','wrong_outputs','wrong_direct','missed_calls','mutations'))
                and metrics['wrong_direct'] <= metrics['wrong_outputs'] <= data['probes']
                and metrics['probes_passed'] <= data['probes']
                and (metrics['passed'] == metrics['total']) == (metrics['probes_passed'] == data['probes'])
                and (metrics['passed'] < metrics['total'] or not any(
                    metrics[k] for k in ('failed_traces','wrong_outputs','missed_calls','mutations'))),
                'inconsistent per-probe evidence')
    if data['lost']:
        outcome = 'REGRESSION'
    elif data['repeat'] or not data['restored']:
        outcome = 'NO_PROGRESS'
    elif not data['complete']:
        outcome = 'PARTIAL'
    else:
        outcome = 'PUBLIC_PASS'
    return dict(data, outcome=outcome, action=repair.choose({'outcome': outcome}, remaining=0))
