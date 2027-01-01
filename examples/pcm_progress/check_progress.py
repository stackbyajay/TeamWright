"""Report PCM period boundaries from one continuous DMA capture."""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from .candidate.dma_position import absolute_frame
    from .candidate.pcm_periods import period_progress
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from candidate.dma_position import absolute_frame
    from candidate.pcm_periods import period_progress


def unique_keys(items):
    result = dict(items)
    if len(items) != len(result):
        raise ValueError("duplicate JSON key")
    return result


def analyze(trace):
    if not isinstance(trace, dict) or set(trace) != {"buffer_frames", "period_frames", "snapshots"}:
        raise ValueError("expected buffer_frames, period_frames and snapshots")
    buffer, period = trace["buffer_frames"], trace["period_frames"]
    if (type(buffer) is not int or type(period) is not int or
            buffer <= 0 or period <= 0 or buffer % period):
        raise ValueError("expected positive frame counts and whole periods per ring")
    snapshots = trace["snapshots"]
    if not isinstance(snapshots, list) or len(snapshots) < 2:
        raise ValueError("expected at least two snapshots")
    intervals = []
    previous = None
    for index, row in enumerate(snapshots, 1):
        if not isinstance(row, dict) or set(row) != {"wraps", "offset_frames"}:
            raise ValueError(f"snapshot {index} requires wraps and offset_frames")
        try:
            current = absolute_frame(row["wraps"], row["offset_frames"], buffer)
            if previous is not None:
                crossed, remaining = period_progress(previous, current, period)
                intervals.append(dict(to_snapshot=index, frames_advanced=current - previous,
                                      periods_crossed=crossed, frames_until_next=remaining))
        except ValueError as error:
            raise ValueError(f"snapshot {index} has invalid progress ({error})") from error
        previous = current
    return dict(frames_advanced=sum(row["frames_advanced"] for row in intervals),
                periods_crossed=sum(row["periods_crossed"] for row in intervals),
                intervals=intervals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", help="JSON trace file or - for standard input")
    args = parser.parse_args()
    try:
        text = sys.stdin.read() if args.trace == "-" else Path(args.trace).read_text(encoding="utf-8")
        result = analyze(json.loads(text, object_pairs_hook=unique_keys))
        print(json.dumps(result, indent=2))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
