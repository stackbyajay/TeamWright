"""Preview or use one correction turn for an existing local 8B submission."""
import argparse
import json
import os
from pathlib import Path

from aura import engineering_trial, local_correction as repair
from aura.engineering import digest


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('discussion', type=Path)
    parser.add_argument('contract', type=Path)
    parser.add_argument('feedback', type=Path)
    parser.add_argument('--run-once', metavar='INPUT_SHA256')
    args = parser.parse_args()
    inputs = args.discussion, args.contract.read_text(), args.feedback.read_text()
    binding, body = repair.inspect(*inputs)
    if args.run_once is None:
        print(json.dumps(dict(input_sha256=digest(binding), binding=binding,
                              request=json.loads(body)), indent=2))
        return
    result = repair.correct(*inputs, args.run_once)
    candidate = repair.submission(result, binding)
    print(json.dumps(engineering_trial.inspect_submission(candidate), indent=2))


if __name__ == '__main__':
    main()
