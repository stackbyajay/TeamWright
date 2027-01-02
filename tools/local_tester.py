"""Preview or use one local test-writing turn. Output remains inert text."""
import argparse
import json
import os
from pathlib import Path

from aura import local_tester
from aura.engineering import digest


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('discussion', 'contract', 'interface', 'failure'):
        parser.add_argument(field, type=Path)
    parser.add_argument('--run-once', metavar='REVIEWED_INPUT_SHA256')
    args = parser.parse_args()
    inputs = args.discussion, args.contract.read_text(), args.interface.read_text(), args.failure.read_text()
    binding, body = local_tester.prepare(*inputs)
    if args.run_once is None:
        print(json.dumps(dict(input_sha256=digest(binding), binding=binding,
                              request=json.loads(body)), indent=2))
        return
    result = local_tester.collect(*inputs, args.run_once)
    print(result['response']['status'])


if __name__ == '__main__':
    main()
