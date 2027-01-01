"""Exercise trusted local PCM clock adapters and optionally interrupt one coordinator."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT/'examples/pcm_clock'
AGENTS = ROOT/'tools/clock_agents'
sys.path.insert(0, str(ROOT))
from aura import adapter_runtime, dialogue, manager
from aura.engineering import digest, require

OPTIONS = dict(cwd=ROOT, env={'PATH': os.defpath}, stdin=subprocess.DEVNULL, text=True)


def instrument(folder, marker, ticket):
    """Record each invocation on the first ticket, allowing time to observe a heartbeat."""
    shutil.copytree(AGENTS, folder)
    script = folder/'develop.py'
    source = script.read_text(encoding='utf-8')
    anchor = "    packet = json.load(sys.stdin)['packet']"
    require(source.count(anchor) == 1, 'developer entry point changed')
    delay = f"""
    if packet['ticket'] == {ticket!r}:
        import time
        with open({str(marker)!r}, 'a', encoding='ascii') as log:
            print(packet['ticket'], file=log)
        time.sleep(2)
"""
    script.write_text(source.replace(anchor, anchor + delay), encoding='utf-8')


def interrupt(supervisor, run, roster, marker, ticket):
    """Signal only the exact coordinator spawned by this supervisor, using a stable pidfd."""
    deadline = monotonic() + 30
    while monotonic() < deadline and supervisor.poll() is None:
        if marker.is_file() and marker.stat().st_size:
            calls = adapter_runtime.records(run/'run.db')
            require(len(calls) == 1 and calls[0]['status'] == 'RUNNING', 'missed first live call')
            first = calls[0]
            if first['heartbeat'] > first['started']:
                break
        sleep(.02)
    else:
        raise ValueError('no heartbeat from the held boundary call')
    require(first['role'] == 'developer' and first['task'] == 'boundary'
            and marker.read_text().splitlines() == [ticket], 'unexpected first call')

    def parent(pid):
        entry, = (line for line in Path(f'/proc/{pid}/status').read_text().splitlines()
                  if line.startswith('PPid:'))
        return int(entry.split()[1])

    pid = parent(first['pid'])
    expected = [sys.executable, '-BS', '-m', 'aura', 'execute', run, '--agents', roster,
                '--trusted-agents', '--steps', '192', '--trusted-code']
    fd = os.pidfd_open(pid)
    try:
        require(Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')[:-1] == list(map(os.fsencode, expected))
                and supervisor.poll() is None and parent(pid) == supervisor.pid
                and parent(first['pid']) == pid, 'coordinator identity changed, aborting interruption')
        signal.pidfd_send_signal(fd, signal.SIGKILL)
    finally:
        os.close(fd)
    return first


def run_team(run, should_interrupt):
    ticket = dialogue.read(run/'outbox/boundary-1.json')['ticket']
    with TemporaryDirectory(prefix='tw-clock-control-') as tmp:
        folder = Path(tmp).resolve()
        marker = folder/'first-ticket.log'
        roster = AGENTS/'agents.json'
        first = None
        if should_interrupt:
            instrument(folder/'agents', marker, ticket)
            roster = folder/'agents/agents.json'
        command = [sys.executable, '-B', '-m', 'aura', 'execute', run, '--agents', roster,
                   '--trusted-agents', '--trusted-code', '--recover']
        with subprocess.Popen(command, **OPTIONS, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            if should_interrupt:
                first = interrupt(proc, run, roster, marker, ticket)
            out, err = proc.communicate(timeout=120)
            require(proc.returncode == 0, 'execution failed. ' + (err or out)[:300])
        report = json.loads(out)
        calls = adapter_runtime.records(run/'run.db')
        require(report['coordinator_restarts'] == int(should_interrupt), 'unexpected restart count')
        require(report['agent_calls'] == report['completed_calls'] == len(calls) == 11
                and len({c['key'] for c in calls}) == 11 and all(c['status'] == 'DONE' for c in calls),
                'duplicate or incomplete call')
        key = digest([report['mission'], 'developer', 'boundary', report['assignments']['boundary'], ticket])
        require(calls[0]['key'] == key, 'first call belongs to a different ticket')
        if first:
            require(marker.read_text().splitlines() == [ticket], 'first ticket executed more than once')
            require(all(calls[0][k] == first[k] for k in ('pid', 'key', 'started'))
                    and calls[0]['heartbeat'] > first['heartbeat'], 'original owner did not finish')
            report['interruption'] = dict(status='RECOVERED', signal='SIGKILL',
                                          first_ticket_invocations=1, owner_pid=first['pid'],
                                          call_key=first['key'], same_owner=True,
                                          heartbeat_observed=True)
        else:
            report['interruption'] = dict(status='NOT_REQUESTED')
        return report


def exercise(run, should_interrupt):
    start = monotonic()
    if should_interrupt:
        require(sys.platform == 'linux' and hasattr(os, 'pidfd_open') and
                hasattr(signal, 'pidfd_send_signal') and Path('/proc/self/task').is_dir(),
                'the interruption test requires Linux procfs and pidfds')
    run.mkdir(mode=0o700, parents=True, exist_ok=False)
    offer = dialogue.begin(run, PROJECT)
    require(offer['status'] == 'AWAITING_CONFIRMATION', 'unexpected clock intake')
    dialogue.respond(run, 'yes', fixture=True, attempt_limit=2)
    report = run_team(run, should_interrupt)
    saved = dialogue.read(run/'evidence.json')
    require(report['state'] == saved['state'] == 'READY_FOR_REVIEW' and saved['joins'] == 1
            and report['attempts'] == {'boundary': 2, 'packet': 1}, 'unexpected execution outcome')
    original, correction = saved['tasks']['boundary']['history']
    require(original['status'] == 'CHANGES_REQUESTED' and original['execution'] == 'NOT_TESTED'
            and correction['status'] == 'PASS', 'expected one unexecuted veto and one correction')
    votes = [e for e in saved['events'] if e['action'] == 'PEER_REVIEW']
    require(len(votes) == len({(e['handle'], e['reviewer']) for e in votes}) == 8
            and sum(e['decision'] == 'APPROVE' for e in votes) == 7,
            'missing or duplicated peer decisions')
    result = subprocess.run([sys.executable, '-B', '-m', 'aura', 'audit', run, PROJECT,
                             '--rerun-trusted-code'], **OPTIONS, capture_output=True, timeout=120)
    require(result.returncode == 0, 'fresh audit failed. ' + result.stderr[:300])
    audit = json.loads(result.stdout)
    require(audit['test_methods'] == 19 and audit['agreement_source'] == 'demo_replay'
            and audit['consistency'] == audit['baseline_replay'] == audit['rerun'] == 'PASS',
            'unexpected audit result')
    # Use the actual exported modules in a clean interpreter.
    sample = subprocess.run([sys.executable, '-IBS', '-c', """
import json, sys
sys.path.insert(0, sys.argv[1])
from pcm_boundary import frames_at
from pcm_packet import packet_bytes
sizes = [packet_bytes(t, 44100, 1000, 4) for t in range(1000)]
print(json.dumps(dict(first_ten_bytes=sizes[:10], bytes_per_second=sum(sizes),
                      frames_per_second=frames_at(1000, 44100, 1000))))
""", run/'candidate'], **OPTIONS, capture_output=True, timeout=10)
    require(sample.returncode == 0, 'exported sample failed. ' + sample.stderr[:300])
    audio = json.loads(sample.stdout)
    require(audio == dict(first_ten_bytes=[176]*9+[180], bytes_per_second=176400,
                          frames_per_second=44100), 'unexpected exported payload sizes')
    report.update(approvals=7, provider_calls=0, audit=audit, sample=audio,
                  elapsed_seconds=round(monotonic()-start, 3))
    manager.dump(run/'clock-demo.json', report)
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, help='Retain the queue, exports and clock-demo.json in a new directory')
    parser.add_argument('--interrupt', action='store_true', help='Stop the first coordinator during a live call')
    args = parser.parse_args()
    try:
        if args.run:
            result = exercise(args.run.resolve(), args.interrupt)
        else:
            with TemporaryDirectory(prefix='tw-clock-') as tmp:
                result = exercise(Path(tmp).resolve()/'run', args.interrupt)
    except (KeyError, ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        parser.exit(2, f'Clock demo stopped. {error}\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
