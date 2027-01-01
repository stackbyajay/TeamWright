"""Grade only the independently released and inspected paired repair records."""
import json
from pathlib import Path
from tools import repair69 as run, judge68


def prepare(home):
    approval=run.permit(home)
    return judge68.prepare(home,approval,run=run,task=run.t)


def audit(home):
    return judge68.audit(home,run=run,task=run.t)


if __name__ == '__main__':
    import sys
    print(json.dumps(audit(Path(sys.argv[1])),indent=2,sort_keys=True))
