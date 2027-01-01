"""Trusted positive control for the PCM packetizer exercise."""


def packetize(chunks, frame_bytes, frames_per_packet, carry=b''):
    """Return whole packets in stream order and the unconsumed suffix."""
    if type(frame_bytes) is not int or frame_bytes <= 0:
        raise ValueError('frame_bytes must be a positive integer')
    if type(frames_per_packet) is not int or frames_per_packet <= 0:
        raise ValueError('frames_per_packet must be a positive integer')
    width = frame_bytes * frames_per_packet
    if type(carry) is not bytes or len(carry) >= width:
        raise ValueError('carry must be bytes shorter than one packet')
    if type(chunks) is not list or any(type(chunk) is not bytes for chunk in chunks):
        raise ValueError('chunks must be a list of bytes')

    stream = carry + b''.join(chunks)
    stop = len(stream) - len(stream) % width
    packets = [stream[start:start + width] for start in range(0, stop, width)]
    return packets, stream[stop:]
