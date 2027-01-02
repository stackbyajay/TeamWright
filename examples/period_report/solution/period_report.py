"""Build a PCM period loss report and publish it atomically."""

import json
import os
import stat
import sys
import tempfile


def _check_output(source, target):
    try:
        destination = os.stat(target)
    except FileNotFoundError:
        return

    # stat follows symlinks. Compare device and inode to catch hard links too.
    if os.path.samestat(os.fstat(source.fileno()), destination):
        raise ValueError("input and output refer to the same file")
    if not stat.S_ISREG(destination.st_mode):
        raise ValueError(f"output is not a regular file: {target!r}")


def _write_report(target, data):
    directory = os.path.realpath(os.path.dirname(target) or ".", strict=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as pending:
            temporary = pending.name
            pending.write(data)
            pending.flush()
            os.fsync(pending.fileno())
        os.replace(temporary, target)
        temporary = None
    finally:
        if temporary is not None:
            os.unlink(temporary)


def main(argv, parse, summarize):
    """Run the report command with the supplied parser and reducer."""
    try:
        if not isinstance(argv, (list, tuple)) or len(argv) != 2:
            raise ValueError("usage: period_report.py INPUT OUTPUT")
        source, target = map(os.fsdecode, argv)
        with open(source, "rb") as capture:
            _check_output(capture, target)
            # Avoid universal newline translation, especially for bare CR.
            text = capture.read().decode("utf-8")

        report = summarize(parse(text))
        payload = json.dumps(report, sort_keys=True, separators=(",", ":"))
        _write_report(target, (payload + "\n").encode("utf-8"))
    except Exception as error:
        message = " ".join(str(error).splitlines()) or type(error).__name__
        print(f"period_report.py: {message}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    from period_log import parse
    from period_stats import summarize

    sys.exit(main(sys.argv[1:], parse, summarize))
