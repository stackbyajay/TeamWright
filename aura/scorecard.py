"""Grade a saved one-shot benchmark offline. No provider calls or automatic retries.

Audio points follow the frozen five-check rubric. HumanEval grants ten points for
a verified pass. A failed attempt remains in the planned denominator. A missing
or ungradable answer has no individual score. Rates use the entire recorded work
window, excluding onboarding and subsequent offline evaluation.
"""
from argparse import ArgumentParser
from collections import Counter
import json
import math
from pathlib import Path

from . import bench_audio, human_eval, providers
from .dialogue import read
from .engineering import digest, require
from .routing import _hex


_HUMAN = 'humaneval-0-9'
_CALLS = ('RETURNED', 'ERROR', 'TIMEOUT', 'BLOCKED')


def _seconds(value):
    return type(value) in (float, int) and 0 <= value < 1e13 and math.isfinite(value)


def _validate(folder, teaching, dataset):
    """Reconcile all inputs before invoking any evaluator, even on the first row."""
    lock = read(folder / 'lock.json')
    calls = read(folder / 'calls.json')
    require(isinstance(lock, dict) and isinstance(lock.get('plan'), dict)
            and isinstance(calls, dict) and digest(lock['plan']) == lock.get('id') == calls.get('lock'),
            'plan or call lock changed')
    plan = lock['plan']
    model = plan.get('model')
    require(isinstance(model, dict) and providers._model_name(model.get('name'))
            and _hex(model.get('digest')), 'missing model identity')
    suite = plan.get('suite')
    require(suite in (bench_audio.VERSION, _HUMAN), 'unsupported benchmark')
    if suite == _HUMAN:
        require(dataset is not None, 'provide the original HumanEval dataset with --dataset')
        names = list(human_eval.tasks(dataset))
    else:
        names = list(bench_audio.TASKS)
    tasks, rows = plan.get('tasks'), calls.get('rows')
    require(isinstance(tasks, list) and isinstance(rows, list)
            and len(rows) == len(tasks) == len(names) > 0, 'expected every planned task exactly once')
    teaching_text = None
    for name, task, row in zip(names, tasks, rows):
        require(isinstance(task, dict) and isinstance(row, dict)
                and name == task.get('task') == row.get('task')
                and isinstance(task.get('body'), dict) and task['body'].get('model') == model['name'],
                'wrong task order, request or identity')
        require(row.get('status') in _CALLS and _seconds(row.get('seconds'))
                and 'reply' in row and (row['reply'] is None or isinstance(row['reply'], dict)),
                'invalid call status, timing or reply')
        if row['status'] == 'RETURNED':
            reply = row['reply']
            require(isinstance(reply, dict) and isinstance(reply.get('message'), dict)
                    and reply['message'].get('role') == 'assistant'
                    and 'tool_calls' not in reply['message'] and 'tool_calls' not in reply
                    and isinstance(reply['message'].get('content'), str)
                    and reply.get('done') is True and reply.get('done_reason') in ('stop', 'length'),
                    'expected a finished assistant response without tool calls')
            require(reply.get('model') == model['name'], 'response model differs from the approved model')
            providers._reported_model(reply, dict(kind='ollama', model=model['name']), None)
            if name == 'teach':
                teaching_text = reply['message']['content']
        elif row['status'] == 'BLOCKED':
            require(row['reply'] is None, 'blocked work cannot have a response')
    seconds = calls.get('seconds')
    require(_seconds(seconds) and math.fsum(r['seconds'] for r in rows) <= seconds + 1e-6,
            'invalid serial work duration')
    if teaching_text is not None:
        require(isinstance(teaching, list) and len(teaching) == 5 and all(type(v) is bool for v in teaching),
                'provide five independent teaching decisions with --teaching')
        words = teaching_text.split()
        require(words or not any(teaching), 'empty teaching response cannot earn credit')
        require(not teaching[4] or len(words) <= 60, 'teaching response exceeds the 60-word limit')
    else:
        require(teaching is None, 'no returned teaching task to grade')
    return plan, calls


def _positive(value):
    return value if type(value) is int and 0 < value <= 2**63 - 1 else None


def _rate(count, duration):
    return count * 1_000_000_000 / duration if count and duration else None


def _grade(row, suite, teaching, dataset):
    name, status = row['task'], row['status']
    result = dict(task=name, status=status, verdict=status, reason=row.get('reason', status),
                  checks=None, score=None, seconds=row['seconds'], eval_count=None, eval_duration=None,
                  tokens_per_second=None)
    # Late replies and provider errors can retain diagnostic bytes. Never grade them.
    if status != 'RETURNED':
        return result
    reply = row['reply']
    count, duration = _positive(reply.get('eval_count')), _positive(reply.get('eval_duration'))
    result.update(eval_count=count, eval_duration=duration, tokens_per_second=_rate(count, duration))
    raw = reply['message']['content']
    if suite == _HUMAN:
        grade = human_eval.grade(dataset, name, raw)
        verdict = grade['status']
        require(verdict in ('PASS', 'FAIL', 'ERROR'), 'unexpected HumanEval verdict')
        result.update(verdict=verdict, reason=grade['reason'],
                      score={'PASS':10, 'FAIL':0, 'ERROR':None}[verdict])
    else:
        manual = name == 'teach'
        checks = teaching.copy() if manual else bench_audio.grade(name, raw)
        result.update(verdict='PASS' if all(checks) else 'FAIL', checks=checks,
                      score=2*sum(checks), reason='INDEPENDENT_REVIEW' if manual else 'RUBRIC')
    return result


def score(folder, *, teaching, dataset=None):
    """Return individual decisions, planned totals and coverage-aware throughput."""
    plan, calls = _validate(Path(folder), teaching, dataset)
    suite, seconds = plan['suite'], calls['seconds']
    rows = [_grade(r, suite, teaching, dataset) for r in calls['rows']]
    n = len(rows)
    verdicts = Counter(r['verdict'] for r in rows)
    completed = sum(r['status'] == 'RETURNED' for r in rows)
    graded = verdicts['PASS'] + verdicts['FAIL']
    measured = sum(r['tokens_per_second'] is not None for r in rows)
    counts = dict(planned=n, completed=completed, graded=graded, solved=verdicts['PASS'],
                  failed=verdicts['FAIL'], errors=verdicts['ERROR'], timeouts=verdicts['TIMEOUT'],
                  blocked=verdicts['BLOCKED'], measured=measured)
    points = sum(r['score'] for r in rows if r['score'] is not None) if graded else None
    # A speed averaged over just the replies with telemetry is a different metric.
    tokens = sum(r['eval_count'] for r in rows) if measured == n else None
    duration = sum(r['eval_duration'] for r in rows) if measured == n else None
    timed = seconds > 0 and not counts['blocked'] and all(r['seconds'] > 0 for r in rows)
    return dict(suite=suite, lock=calls['lock'], model=plan['model'], rows=rows, counts=counts,
                seconds=seconds, points=points, possible=10*n, score_out_of_10=points/n if graded else None,
                eval_count=tokens, eval_duration=duration, tokens_per_second=_rate(tokens, duration),
                completed_per_minute=60*completed/seconds if timed else None,
                solved_per_minute=60*counts['solved']/seconds if timed and graded else None)


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--teaching', metavar='10101', help='five rubric decisions in order')
    parser.add_argument('--dataset', type=Path)
    args = parser.parse_args(argv)
    bits = args.teaching
    if bits is not None and (len(bits) != 5 or set(bits) - {'0','1'}):
        parser.error('expected exactly five binary teaching decisions')
    try:
        result = score(args.folder, teaching=[v == '1' for v in bits] if bits else None,
                       dataset=args.dataset)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
