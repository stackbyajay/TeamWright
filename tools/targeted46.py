"""One bounded line-edit repair using the shared inspection and grading workflow."""
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from tools.feedback45 import main
    raise SystemExit(main(targeted=True))
