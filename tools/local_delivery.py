"""Request one local proposal for an already confirmed TeamWright discussion."""
import argparse
import json
import os
from pathlib import Path

from aura import conversation, engineering_trial as trial
from aura.engineering import digest, require
from aura.manager import dump


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('discussion',type=Path)
    parser.add_argument('contract',type=Path,help='Trusted technical requirements in plain text')
    parser.add_argument('--model',required=True,choices=tuple(trial.WEIGHTS))
    parser.add_argument('--allow-brief',action='store_true',
                        help='Allow the one unused coding turn if the plan is truncated')
    parser.add_argument('--run-once',metavar='INPUT_SHA256',help='Bind this run to the reviewed inputs')
    args = parser.parse_args(argv)
    brief = conversation.confirmed(args.discussion)
    spec = args.contract.read_text(encoding='utf-8')
    require(0 < len(spec.strip()) <= 12000, 'Provide a short technical spec.')
    spec_id = digest([brief,spec,args.model,trial.WEIGHTS[args.model],args.allow_brief])
    if args.run_once is None:
        print(json.dumps(dict(brief=brief['outcome'], contract=spec, model=args.model,
                              allow_brief=args.allow_brief,input_sha256=spec_id), indent=2))
        return
    require(args.run_once==spec_id, 'Review the current inputs before requesting a proposal.')
    result = trial.propose(args.discussion, spec, allow_brief=args.allow_brief,model=args.model)
    submission = trial.verify_record(result,brief,spec)
    report = trial.inspect_submission(submission)
    report['receipt'] = digest(result)
    dump(args.discussion/'proposal'/(report['receipt']+'.review.json'),report)
    print(json.dumps(report,indent=2))
    return int(report['status']!='NEEDS_INDEPENDENT_TESTS')


if __name__=='__main__':
    raise SystemExit(main())
