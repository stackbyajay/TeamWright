"""Build a self-contained comparison viewer from replayed, reviewed results."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.trace_results import results


def render(data):
    body = Path(__file__).with_suffix('.html').read_text()
    # Data is rendered only through textContent. Escape markup in all embedded sources.
    return body.replace('@@EVIDENCE@@', json.dumps(data, separators=(',', ':')).replace('<', r'\u003c'))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder', type=Path)
    cli.add_argument('output', type=Path)
    cli.add_argument('--trusted-code', action='store_true')
    args = cli.parse_args()
    data = results(args.folder, trusted=args.trusted_code)
    args.output.write_text(render(data))
