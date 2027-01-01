"""Restore a fixed window of interleaved, packed 24-bit PCM packets."""


def _check_int(name, value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer in [{low}, {high}]")


def restore(packets, *, start, count, channels, frames_per_packet, max_gap):
    """Return PCM bytes and half-open frame ranges for concealed packet runs."""
    _check_int("start", start, 0, 65535)
    _check_int("count", count, 1, 32768)
    _check_int("channels", channels, 1, 8)
    _check_int("frames_per_packet", frames_per_packet, 1, 4096)
    _check_int("max_gap", max_gap, 0, 32768)
    packet_size = 3 * channels * frames_per_packet
    if count * packet_size > 16 * 1024 * 1024:
        raise ValueError("decoded capture exceeds 16 MiB")

    # None distinguishes an absent slot from an observed silent packet.
    slots = [None] * count
    try:
        for packet in packets:
            if (type(packet) is not tuple and type(packet) is not list) or len(packet) != 2:
                raise ValueError("expected a sequence number and payload pair")
            sequence, payload = packet
            _check_int("sequence", sequence, 0, 65535)
            if type(payload) is not bytes or len(payload) != packet_size:
                raise ValueError("expected one packet of PCM bytes")

            slot = (sequence - start) % 65536
            if slot >= count:
                raise ValueError("packet outside capture window")
            if slots[slot] is not None and slots[slot] != payload:
                raise ValueError("conflicting duplicate packet")
            slots[slot] = payload
    except TypeError as error:
        raise ValueError("packets must be iterable") from error

    erasures = []
    silence = bytes(packet_size)
    i = 0
    while i < count:
        if slots[i] is not None:
            i += 1
            continue
        first = i
        while i < count and slots[i] is None:
            if i - first >= max_gap:
                raise ValueError("missing packet run exceeds max_gap")
            slots[i] = silence
            i += 1
        erasures.append((first * frames_per_packet, i * frames_per_packet))

    return b"".join(slots), erasures
