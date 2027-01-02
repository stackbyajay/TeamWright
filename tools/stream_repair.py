"""Run or reopen one reviewed, final-output-only offline exercise."""
import argparse
import json
from pathlib import Path

from aura.engineering import unique_object
from aura.stream_repair import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path, help='trusted JSON project with final output sequences')
    parser.add_argument('session', type=Path, help='new directory or exact original session')
    args = parser.parse_args()
    project = json.loads(args.project.read_bytes(), object_pairs_hook=unique_object)
    print(json.dumps(run(args.session, **project), sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
