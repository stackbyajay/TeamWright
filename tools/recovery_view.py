"""Check both closed recovery trials and render the offline report. Never run candidates."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys


STUDY = Path(__file__).resolve().parents[1] / 'evidence/recovery-study'
SCENARIOS = ('positive', 'negative')


def checked(folder):
    """Use the repository verifier, never a script supplied with the trial folder."""
    fixture = STUDY / 'fixture.json'
    paths = [folder / name / file for name in SCENARIOS for file in ('trace.json', 'evidence.json')]
    snapshots = {path: path.read_bytes() for path in [fixture, *paths]}
    command = [sys.executable, '-I', '-B', str(STUDY / 'qa/verify.py'), str(folder.resolve())]
    check = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                           check=True, timeout=30)
    report = json.loads(check.stdout)
    if report['consistency'] != 'PASS' or report['rerun'] != 'NOT_TESTED':
        raise ValueError('unexpected evidence check result')
    if any(path.read_bytes() != content for path, content in snapshots.items()):
        raise ValueError('display records changed during verification')
    records = {path: json.loads(content) for path, content in snapshots.items()}
    return report, records


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime('%Y-%m-%d %H:%M:%S.%f')


def describe(event, source):
    """Expose only fields checked for this specific action, never logs or raw source."""
    action = event['action']
    if action in ('CLAIM', 'PICKUP', 'REASSIGNED', 'STALE_REJECTED'):
        ticket = 'Ticket ' + event['ticket'][:10] + '…'
        if action == 'CLAIM':
            return event['builder'] + ' · ' + ticket
        if action == 'PICKUP':
            return event['worker'] + ' · ' + ticket
        if action == 'STALE_REJECTED':
            return ticket + ' · ' + event['reason']
        return ticket
    if action == 'CONFIRMED':
        return 'Simulated yes · demo_replay'
    if action == 'SUBMIT':
        return event['worker']
    if action in ('CHECK', 'JOIN'):
        return event['reviewer']
    if action == 'CHECKED':
        return event['status']
    if action == 'SECOND_JOIN_REJECTED':
        return 'Second integration refused'
    if action == 'EXPIRED':
        return 'First build lease expired'
    if action == 'CREATED':
        return 'Queue created'
    if action == 'JOINED':
        return event['status'] + (f" · PID {event['pid']}" if source == 'Process' else '')
    label = {'PRESENTED': 'No queue or packets', 'DISPATCHED': 'B waits for A',
             'WORKER_KILLED': 'SIGKILL', 'COORDINATOR_STOPPED': 'Coordinator stopped',
             'RESTARTED': 'Coordinator resumed', 'VERIFIED': 'Verifier',
             'WORKER_READY': 'Worker'}[action]
    return label + f" · PID {event['pid']}"


def scenario(state, trace, report):
    scope = state['plan']['scope']
    suites = state['integration']['suites']
    if (state['id'] != report['mission'] or state['state'] != report['state']
            or state['integration']['candidate'] != report['candidate']
            or state['integration']['status'] != report['integration']
            or state['joins'] != report['joins']
            or suites['integrated']['failed_ids'] != report['failures']
            or {k: t['attempt'] for k, t in state['tasks'].items()} != report['attempts']):
        raise ValueError('verifier and display records disagree')
    start = trace['steps'][0]['at']
    confirmation = datetime.fromisoformat(scope['agreement']['at']).timestamp()
    events = []
    for source, rows in [('Intake', [{'at': confirmation, 'action': 'CONFIRMED'}]),
                         ('Process', trace['steps']), ('Queue', state['events'])]:
        for row in rows:
            action = row['action']
            task = row['task'] if action in {
                'CLAIM', 'PICKUP', 'WORKER_READY', 'WORKER_KILLED', 'SUBMIT', 'CHECK',
                'CHECKED', 'VERIFIED', 'EXPIRED', 'REASSIGNED', 'STALE_REJECTED'} else ''
            attempt = row['attempt'] if task and action not in ('SUBMIT', 'CHECK', 'CHECKED') else None
            if task and attempt is None:
                attempt = report['attempts'][task]
            events.append(dict(source=source, action=action, task=task, attempt=attempt,
                               at=utc(row['at']), seconds=row['at'] - start, detail=describe(row, source)))
    events.sort(key=lambda e: e['seconds'])

    def time(action, task='', attempt=None):
        return next(e['seconds'] for e in events if e['action'] == action and e['task'] == task
                    and (attempt is None or e['attempt'] == attempt)
                    and (action != 'JOINED' or e['source'] == 'Queue'))

    def bar(kind, begin, end):
        return dict(kind=kind, begin=begin, end=end)

    killed, expired = time('WORKER_KILLED', 'a'), time('EXPIRED', 'a')
    verified, released = time('CHECKED', 'a'), time('CLAIM', 'b')
    if events[-1]['seconds'] <= 0:
        raise ValueError('invalid trial duration')
    lanes = {
        'a': [bar('assigned', time('CLAIM', 'a', 1), killed), bar('lease', killed, expired)],
        'b': [bar('waiting', time('CREATED'), verified)],
        'c': [],
        'join': [bar('passed' if report['integration'] == 'PASS' else 'failed', time('JOIN'), time('JOINED'))],
    }
    for key in 'abc':
        lanes[key].extend([
            bar('assigned', time('CLAIM', key, report['attempts'][key]), time('CHECK', key)),
            bar('passed', time('CHECK', key), time('CHECKED', key)),
        ])
    checks = [dict(suite=label, test=test, passed=test not in result['failed_ids'])
              for label, result in sorted(suites.items()) for test in result['ids']]
    return dict(**report, start=utc(start), events=events, checks=checks, lanes=lanes,
                work={key: {field: scope['work'][key][field] for field in ('files', 'builder', 'reviewer')}
                      for key in 'abc'},
                killed=killed, expired=expired, restarted=time('RESTARTED'), stale=time('STALE_REJECTED', 'a'),
                verified=verified, released=released, survived=time('CHECKED', 'c'),
                joined=time('JOINED'), end=time('SECOND_JOIN_REJECTED'),
                reviewer=state['integration']['reviewer'])


def results(folder):
    report, records = checked(folder)
    fixture = records[STUDY / 'fixture.json']
    data = dict(source=fixture['source'], scope=fixture['scope_id'])
    for name in SCENARIOS:
        trial = folder / name
        data[name] = scenario(records[trial / 'evidence.json'], records[trial / 'trace.json'], report[name])
    return data


def render(data):
    template = Path(__file__).with_suffix('.html').read_text(encoding='utf-8')
    payload = json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return template.replace('@@EVIDENCE@@', payload.replace('<', r'\u003c'))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder', type=Path)
    cli.add_argument('output', type=Path)
    args = cli.parse_args()
    try:
        page = render(results(args.folder))
        args.output.write_text(page, encoding='utf-8')
    except subprocess.CalledProcessError as exc:
        cli.error('evidence check failed. ' + exc.stderr.decode(errors='replace').strip())
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, subprocess.TimeoutExpired) as exc:
        cli.error(str(exc))


if __name__ == '__main__':
    main()
