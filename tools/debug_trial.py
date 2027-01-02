"""Diagnose a small trusted threshold function, then independently replay a decision."""
import argparse
import json
from pathlib import Path

from aura import repair_cycle, threshold_repair as worker
from aura.engineering import digest, require, unique_object


def read(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 262144,
            'expected a small regular file')
    return path.read_bytes().decode('utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path, help='directory containing core.py and plan.json')
    parser.add_argument('trial', type=Path, help='private directory outside the source tree')
    parser.add_argument('--trusted-code', required=True, action='store_true')
    parser.add_argument('--lesson', type=Path, help='earlier accepted review.json')
    parser.add_argument('--lesson-pin', help='independently retained lesson digest')
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('attempt')
    decision = sub.add_parser('review')
    decision.add_argument('--reviewer', required=True)
    decision.add_argument('--expected', required=True, help='result digest from the attempt')
    decision.add_argument('--decision', choices=['ACCEPT', 'REJECT'], required=True)
    decision.add_argument('--note', required=True, help='review finding or reusable advice')
    args = parser.parse_args(argv)
    try:
        require(not args.trial.resolve().is_relative_to(args.job.resolve()),
                'keep the trial outside the job')
        plan = json.loads(read(args.job / 'plan.json'), object_pairs_hook=unique_object)
        files = {'core.py': read(args.job / 'core.py')}
        require(all(type(case['expected']) is bool
                    for group in ('public', 'probe', 'private') for case in plan[group].values()),
                'threshold cases require boolean expectations')
        lesson = None
        if args.lesson:
            prior = json.loads(read(args.lesson), object_pairs_hook=unique_object)
            require(prior['decision'] == 'ACCEPT', 'unaccepted lesson')
            lesson = prior['lesson']
        options = dict(trusted=args.trusted_code, lesson=lesson, lesson_pin=args.lesson_pin)
        if args.action == 'attempt':
            report = repair_cycle.attempt(args.trial, plan, files, worker.observe,
                                          worker.diagnose, worker.repair, **options)
            print(json.dumps(dict(report=report, result_digest=digest(report)), indent=2))
            return 0 if report['status'] == 'READY_FOR_REVIEW' else 2
        vote = repair_cycle.review(args.trial, plan, files, worker.observe,
                                   reviewer=args.reviewer, expected=args.expected,
                                   decision=args.decision, note=args.note, **options)
        print(json.dumps(vote, indent=2))
        return 0 if vote['decision'] == 'ACCEPT' else 2
    except (SyntaxError, ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError,
            RecursionError, OSError) as exc:
        parser.exit(2, f'Trial stopped ({type(exc).__name__}). Check the inputs and local records.\n')


if __name__ == '__main__':
    raise SystemExit(main())
