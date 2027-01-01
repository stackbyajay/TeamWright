"""CLI integration with explicitly scripted, local developer and reviewer adapters."""
from collections import Counter
import json
from pathlib import Path
from shutil import copytree
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest import TestCase

from aura import dialogue
from aura.engineering import ROOT
from aura.queue import Queue


# These programs use known answers solely to isolate the coordinator's behavior.
DEV = """
import json, sys
from pathlib import Path
request = json.load(sys.stdin)
packet = request['packet']
assert request['role'] == 'developer'
assert 'private' not in packet and 'history' not in packet
filename, = packet['files']
source = solutions[filename]
if request['task'] == 'position' and (repeat_bug or inject_bug and 'Check cumulative wraps' not in packet['brief']):
    source = source.replace('wraps * buffer_frames', '(wraps % 2) * buffer_frames')
print(json.dumps(dict(ticket=packet['ticket'], files={filename: source})))
"""

REVIEW = """
import json, sys
request = json.load(sys.stdin)
packet = request['packet']
assert request['role'] == 'reviewer'
assert request['agent'] == packet['reviewer'] == owner
assert request['task'] == packet['task']
assert not {'private', 'ticket', 'approved', 'history'} & packet.keys()
reply = {k: packet[k] for k in ('request_id', 'task', 'reviewer', 'handle')}
bad = 'wraps % 2' in packet['files'].get('dma_position.py', '')
if owner == 'audio-review' and (bad or veto_join and packet['task'] == '@integration'):
    reply.update(decision='REQUEST_CHANGES', note='Check cumulative wraps across a long gap.')
else:
    reply.update(decision='APPROVE', note='Scripted decision from ' + owner)
print(json.dumps(reply))
"""


class Execute(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.project = copytree(ROOT/'examples/pcm_progress', self.root/'project')
        self.run_dir = self.root/'mission'
        self.queue = Queue(self.run_dir/'run.db')
        self.config = self.root/'agents.json'
        self.spec = dict(
            developers=[dict(name='dev-a', tasks=['position', 'periods'], script='dev.py'),
                        dict(name='dev-b', tasks=['periods'], script='dev.py')],
            reviewers={'audio-review': 'audio.py', 'test-review': 'tests.py'},
            timeout_seconds=10)
        self.cli = [sys.executable, '-B', '-m', 'aura', 'execute', self.run_dir, '--agents', self.config]

    def start(self, *, inject_bug=False, repeat_bug=False, veto_join=False, prefix=''):
        solutions = {p.name: p.read_text() for p in (self.project/'candidate').glob('*.py')}
        setup = f'solutions={solutions!r}\ninject_bug={inject_bug!r}\nrepeat_bug={repeat_bug!r}\n'
        (self.root/'dev.py').write_text(setup + prefix + DEV)
        for owner, name in self.spec['reviewers'].items():
            (self.root/name).write_text(f'owner={owner!r}\nveto_join={veto_join!r}\n' + REVIEW)
        self.config.write_text(json.dumps(self.spec))
        dialogue.begin(self.run_dir, self.project)
        dialogue.respond(self.run_dir, 'yes', fixture=True, attempt_limit=2)

    def invoke(self, *, trusted=False, success=True, agents=True, steps=None):
        args = self.cli.copy()
        if agents:
            args.append('--trusted-agents')
        if trusted:
            args.append('--trusted-code')
        if steps is not None:
            args.extend(['--steps', str(steps)])
        proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode == 0, success, proc.stderr[-700:] + proc.stdout[-700:])
        if success:
            state = self.queue.snapshot()
            self.assertEqual(json.loads(proc.stdout)['state'], state['state'])
            return state
        self.assertNotIn('Traceback', proc.stderr)

    def records(self):
        from aura.adapter_runtime import records
        return records(self.queue.path)

    def status(self):
        return json.loads(subprocess.check_output(
            [sys.executable, '-B', '-m', 'aura', 'status', self.run_dir], cwd=ROOT, timeout=15))

    def assert_completed(self, state):
        self.assertEqual(state['state'], 'READY_FOR_REVIEW')
        self.assertEqual(state['joins'], 1)
        self.assertEqual(dialogue.read(self.run_dir/'evidence.json'), state)
        for p in (self.project/'candidate').glob('*.py'):
            self.assertEqual((self.run_dir/'candidate'/p.name).read_bytes(), p.read_bytes())
        actions = state['events']
        for task in ('position', 'periods', None):
            events = [e for e in actions if e.get('task') == task]
            start = next(i for i, e in enumerate(events) if e['action'] == ('CHECK' if task else 'JOIN'))
            approvals = [e for e in events if e['action'] == 'PEER_REVIEW']
            self.assertEqual({e['reviewer'] for e in approvals}, set(self.spec['reviewers']))
            self.assertEqual(len(approvals), 2)
            self.assertTrue(all(e['decision'] == 'APPROVE' and e in events[:start] for e in approvals))
            self.assertEqual(events[start]['reviewer'], 'quality')
        calls = self.records()
        self.assertEqual(len(calls), 8)
        self.assertEqual(len({c['key'] for c in calls}), 8)
        self.assertEqual({c['status'] for c in calls}, {'DONE'})
        self.assertEqual(Counter(c['role'] for c in calls), {'developer': 2, 'reviewer': 6})
        self.assertEqual({(c['task'], c['agent']) for c in calls if c['role'] == 'developer'},
                         {('position', 'dev-a'), ('periods', 'dev-b')})

    def test_trust_pause_and_completed_restart(self):
        self.start()
        self.invoke(trusted=True, agents=False, success=False)
        self.assertFalse(any(e['action'] == 'PICKUP' for e in self.queue.snapshot()['events']))
        paused = self.invoke()
        self.assertEqual(paused['state'], 'OPEN')
        self.assertTrue(any(e['action'] == 'SUBMIT' for e in paused['events']))
        self.assertFalse(any(e['action'] in ('CHECK', 'JOIN') for e in paused['events']))
        self.assertFalse((self.run_dir/'candidate').exists())
        completed = self.invoke(trusted=True)
        self.assert_completed(completed)
        calls = self.records()
        self.assertEqual(self.invoke(trusted=True), completed)
        self.assertEqual(self.records(), calls)

    def test_no_project_or_proposal_execution_without_trust(self):
        sentinel = self.root/'unexpected'
        marker = f"\nfrom pathlib import Path\nPath({str(sentinel)!r}).touch()\n"
        for folder in ('base', 'candidate'):
            path = self.project/folder/'dma_position.py'
            path.write_text(path.read_text() + marker)
        self.start()
        self.invoke()
        self.assertFalse(sentinel.exists())

    def test_role_collision_and_incomplete_panel_stop_before_pickup(self):
        self.start()
        invalid = dict(self.spec, reviewers={'audio-review': 'audio.py'})
        self.config.write_text(json.dumps(invalid))
        self.invoke(success=False)
        self.spec['developers'][0]['name'] = 'AUDIO-REVIEW'
        self.config.write_text(json.dumps(self.spec))
        self.invoke(success=False)
        self.assertFalse(any(e['action'] == 'PICKUP' for e in self.queue.snapshot()['events']))

    def test_adapter_changed_during_pause_blocks_further_work(self):
        self.start()
        before = self.invoke()
        calls = self.records()
        path = self.root/'tests.py'
        path.write_text(path.read_text() + '\n# changed\n')
        self.invoke(trusted=True, success=False)
        self.assertEqual(self.queue.snapshot(), before)
        self.assertEqual(self.records(), calls)

    def test_agent_failure_is_not_implicitly_retried(self):
        log = self.root/'invocations'
        self.start(prefix=f"with open({str(log)!r}, 'a') as f: f.write('started\\n')\nraise SystemExit(1)\n")
        self.invoke(success=False)
        starts = log.read_text()
        self.assertTrue(starts)
        self.invoke(success=False)
        self.assertEqual(log.read_text(), starts)
        snapshot = self.queue.snapshot()
        self.assertEqual(self.status()['execution']['hold']['stage'], 'DEVELOPER')
        self.assertFalse(any(t['state'] == 'BUILDING' for t in snapshot['tasks'].values()))
        self.assertTrue(all(t['attempt'] == 1 for t in snapshot['tasks'].values()))
        self.assertFalse(any(e['action'] == 'SUBMIT' for e in snapshot['events']))

    def test_passing_starter_fails_preflight_before_agent_calls(self):
        path = self.project/'base/dma_position.py'
        path.write_bytes((self.project/'candidate/dma_position.py').read_bytes())
        self.start()
        self.invoke(trusted=True, success=False)
        self.invoke(success=False)
        self.assertEqual(self.status()['execution']['hold']['stage'], 'PREFLIGHT')
        self.assertFalse(self.records())
        self.assertFalse(any(e['action'] == 'PICKUP' for e in self.queue.snapshot()['events']))

    def test_invalid_reviewer_answer_stops_before_any_more_calls(self):
        self.start()
        for path in self.spec['reviewers'].values():
            (self.root/path).write_text(f"# {path}\nprint('{{}}')\n")
        self.invoke(success=False)
        calls = self.records()
        self.assertEqual(sum(row['role'] == 'reviewer' for row in calls), 1)
        self.assertEqual(self.status()['execution']['hold']['stage'], 'REVIEWER')
        self.invoke(success=False)
        self.assertEqual(calls, self.records())
        self.assertFalse(any(e['action'] == 'PEER_REVIEW' for e in self.queue.snapshot()['events']))

    def test_missing_journal_record_stops_before_more_calls(self):
        self.start()
        self.invoke(steps=1)
        entries = self.records()
        self.assertEqual(len(entries), 2)
        with sqlite3.connect(self.queue.path) as con:
            con.execute('DELETE FROM agent_calls WHERE key=?', (entries[0]['key'],))
        con.close()
        self.invoke(success=False)
        self.assertEqual(self.records(), entries[1:])
        self.assertEqual(self.status()['execution']['hold']['stage'], 'JOURNAL')

    def test_damaged_saved_answer_stops_even_when_marked_done(self):
        self.start()
        self.invoke(steps=1)
        entries = self.records()
        with sqlite3.connect(self.queue.path) as con:
            con.execute("UPDATE agent_calls SET output=? WHERE key=?", (b'{}', entries[0]['key']))
        con.close()
        self.invoke(success=False)
        self.assertEqual(self.records(), entries)
        self.assertEqual(self.status()['execution']['hold']['stage'], 'JOURNAL')

    def test_single_developer_handles_one_ticket_per_step(self):
        self.spec['developers'] = self.spec['developers'][:1]
        self.start()
        for count in (1, 2):
            state = self.invoke(steps=1)
            self.assertEqual(sum(t['state'] == 'SUBMITTED' for t in state['tasks'].values()), count)
            self.assertEqual(len(self.records()), count)
        self.assertEqual({c['agent'] for c in self.records()}, {'dev-a'})
        self.assertEqual({c['task'] for c in self.records()}, {'position', 'periods'})

    def test_identical_correction_stops_before_a_second_submission(self):
        self.start(repeat_bug=True)
        self.invoke(success=False)
        calls = self.records()
        self.assertEqual(sum(c['role'] == 'developer' and c['task'] == 'position' for c in calls), 2)
        self.invoke(success=False)
        self.assertEqual(self.records(), calls)
        state = self.queue.snapshot()
        self.assertEqual(sum(e['action'] == 'SUBMIT' and e['task'] == 'position' for e in state['events']), 1)
        self.assertEqual(state['tasks']['position']['history'][0]['execution'], 'NOT_TESTED')

    def test_rejection_reaches_one_correction_with_new_approvals(self):
        self.start(inject_bug=True)
        state = self.invoke(trusted=True)
        self.assertEqual(state['state'], 'READY_FOR_REVIEW')
        first, second = state['tasks']['position']['history']
        self.assertEqual((first['status'], first['execution']), ('CHANGES_REQUESTED', 'NOT_TESTED'))
        self.assertEqual(second['status'], 'PASS')
        self.assertNotEqual(first['ticket'], second['ticket'])
        votes = [e for e in state['events'] if e['action'] == 'PEER_REVIEW' and e.get('task') == 'position']
        self.assertEqual(len({e['handle'] for e in votes}), 2)
        self.assertEqual({e['reviewer'] for e in votes if e['handle'] == votes[-1]['handle']
                          and e['decision'] == 'APPROVE'}, set(self.spec['reviewers']))
        self.assertEqual(Counter(c['task'] for c in self.records() if c['role'] == 'developer'),
                         {'position': 2, 'periods': 1})

    def test_integration_veto_stops_before_join_and_export(self):
        self.start(veto_join=True)
        self.invoke(trusted=True, success=False)
        state = self.queue.snapshot()
        self.assertEqual((state['state'], state['joins']), ('BLOCKED', 0))
        self.assertIn('integration_rejection', state)
        self.assertFalse((self.run_dir/'candidate').exists())

    def test_kill_coordinator_inside_developer_call_then_resume_once(self):
        log, release = self.root/'calls', self.root/'release'
        self.start(prefix=f"""
import time, pathlib
with open({str(log)!r}, 'a') as f:
    f.write('started\\n')
while not pathlib.Path({str(release)!r}).exists():
    time.sleep(.02)
""")
        proc = subprocess.Popen([*self.cli, '--trusted-agents', '--trusted-code'], cwd=ROOT,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 20
            while not log.exists() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertTrue(log.exists(), 'no adapter started')
            self.assertTrue(any(e['action'] == 'PICKUP' for e in self.queue.snapshot()['events']))
        finally:
            if proc.poll() is None:
                proc.kill()
            release.touch()
            proc.communicate(timeout=15)
        self.assertLess(proc.returncode, 0)
        state = self.invoke(trusted=True)
        self.assert_completed(state)
        self.assertEqual(log.read_text().splitlines(), ['started', 'started'])
        for action in ('CLAIM', 'PICKUP', 'SUBMIT'):
            self.assertEqual(sum(e['action'] == action for e in state['events']), 2)
