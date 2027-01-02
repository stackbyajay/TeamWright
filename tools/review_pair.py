"""Review a three-stage JSON submission from the source checkout, offline."""
import argparse
import json
from pathlib import Path

from aura.delivery_review import review
from aura.engineering import require, unique_object
from aura.manager import dump


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('submission', type=Path, help='brief, arm, public examples and three stages')
    parser.add_argument('reference', type=Path, help='independently reviewed public core module')
    parser.add_argument('destination', type=Path, help='new private output directory')
    parser.add_argument('--trusted-code', action='store_true', required=True)
    args = parser.parse_args()
    for p in (args.submission, args.reference):
        require(p.is_file() and not p.is_symlink() and p.stat().st_size <= 1048576,
                'expected a regular input file of at most one MiB')
    job = json.loads(args.submission.read_bytes(), object_pairs_hook=unique_object)
    require(type(job) is dict and set(job) == {'brief', 'arm', 'prior', 'cases'},
            'invalid submission fields')
    args.destination.mkdir(mode=0o700)
    report, files = review(**job, reference=args.reference.read_bytes().decode(),
                           trusted=args.trusted_code)
    if files is not None:
        dump(args.destination / 'proposal.json', files)
    dump(args.destination / 'review.json', report)
    print(json.dumps(report, indent=2))
    return 0 if files is not None else 2


if __name__ == '__main__':
    raise SystemExit(main())
