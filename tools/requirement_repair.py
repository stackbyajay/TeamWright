"""Try a single offline counter repair from a reviewed public JSON project."""
import argparse
import json
from pathlib import Path

from aura.engineering import unique_object
from aura.requirement_repair import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('session', type=Path)
    options = parser.parse_args()
    project = json.loads(options.project.read_bytes(), object_pairs_hook=unique_object)
    print(json.dumps(run(options.session, **project), sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
