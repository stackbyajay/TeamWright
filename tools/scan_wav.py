"""Report signed 16-bit PCM full-scale samples by channel and frame, read-only."""
import argparse
from array import array
import json
from pathlib import Path
import struct
import sys

LIMIT = 16 * 1024 * 1024


def decode(raw):
    if len(raw) < 12 or len(raw) > LIMIT:
        raise ValueError("expected a WAV file up to 16 MiB")
    magic, size, kind = struct.unpack_from("<4sI4s", raw)
    if magic != b"RIFF" or kind != b"WAVE" or size + 8 != len(raw):
        raise ValueError("invalid WAV header or file length")
    fmt = data = None
    pos = 12
    while pos < len(raw):
        if pos + 8 > len(raw):
            raise ValueError("incomplete chunk header")
        tag, n = struct.unpack_from("<4sI", raw, pos)
        start = pos + 8
        end = start + n
        pos = end + n % 2
        if pos > len(raw):
            raise ValueError("truncated chunk or missing padding")
        if tag == b"fmt ":
            if fmt is not None or n not in (16, 18) or (n == 18 and raw[end-2:end] != b"\0\0"):
                raise ValueError("unsupported or repeated format chunk")
            fmt = struct.unpack_from("<HHIIHH", raw, start)
        if tag == b"data":
            if fmt is None or data is not None:
                raise ValueError("expected exactly one data chunk after format")
            data = memoryview(raw)[start:end]
    if fmt is None or data is None:
        raise ValueError("missing format or data")
    tag, channels, hz, byte_rate, align, bits = fmt
    if tag != 1 or bits != 16 or not 1 <= channels <= 32 or not 1 <= hz <= 384000:
        raise ValueError("expected PCM16, 1 to 32 channels, 1 to 384000 Hz")
    if align != 2 * channels or byte_rate != hz * align or len(data) % align:
        raise ValueError("inconsistent audio format or incomplete frame")
    pcm = array('h')
    if pcm.itemsize != 2:
        raise ValueError("16-bit shorts required")
    pcm.frombytes(data)
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm, channels, hz


def analyse(path):
    import channel_samples
    import rail_frames
    import scan_rails
    scan_rails.channel_samples = channel_samples.channel_samples
    scan_rails.rail_frames = rail_frames.rail_frames
    if not path.is_file():
        raise ValueError("expected a regular WAV file")
    with path.open("rb") as stream:
        pcm, channels, rate = decode(stream.read(LIMIT + 1))
    # Supply bounded lists of whole frames to the reviewed worker modules.
    hits = [[] for _ in range(channels)]
    step = 4096 * channels
    for start in range(0, len(pcm), step):
        chunk = pcm[start:start+step].tolist()
        count = len(chunk)//channels
        rows = scan_rails.scan_rails(chunk, channels)
        if type(rows) is not list or len(rows) != channels:
            raise ValueError("invalid channel count from scanner")
        for dest, row in zip(hits, rows, strict=True):
            if type(row) is not list:
                raise ValueError("invalid index list from scanner")
            last = -1
            for i in row:
                if type(i) is not int or not last < i < count:
                    raise ValueError("invalid frame number from scanner")
                dest.append(start // channels + i)
                last = i
    return dict(frames=len(pcm)//channels, channels=channels, sample_rate=rate, rail_frames=hits)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("wav", type=Path)
    try:
        report = analyse(cli.parse_args().wav)
    except (OSError, ValueError) as error:
        cli.exit(2, f"WAV error: {error}\n")
    json.dump(report, sys.stdout, separators=(",", ":"))
    print()
