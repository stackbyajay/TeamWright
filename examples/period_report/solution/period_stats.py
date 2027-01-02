"""Count missing PCM periods independently for each stream."""

_MODULUS = 1 << 16
_HALF_RANGE = _MODULUS // 2


def summarize(events):
    """Reduce ordered (stream, sequence) pairs in one pass."""
    streams = {}
    last_accepted = {}
    total_missing = 0

    for name, seq in events:
        if name not in streams:
            streams[name] = {"accepted": 1, "missing": 0, "duplicates": 0, "late": 0}
            last_accepted[name] = seq
            continue

        counts = streams[name]
        distance = (seq - last_accepted[name]) % _MODULUS
        if distance == 0:
            counts["duplicates"] += 1
        elif distance >= _HALF_RANGE:
            # The ambiguous half-range tie counts as late.
            counts["late"] += 1
        else:
            gap = distance - 1
            counts["accepted"] += 1
            counts["missing"] += gap
            total_missing += gap
            last_accepted[name] = seq

    return {"streams": streams, "total_missing": total_missing}
