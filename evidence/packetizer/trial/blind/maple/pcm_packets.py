import sys


def packetize(chunks, frame_bytes, frames_per_packet, carry=b''):
    if not isinstance(chunks, list) or not all(isinstance(chunk, bytes) for chunk in chunks):
        raise ValueError('chunks must be a list of bytes objects')
    if not isinstance(frame_bytes, int) or not isinstance(frames_per_packet, int) or frame_bytes <= 0 or frames_per_packet <= 0:
        raise ValueError('frame_bytes and frames_per_packet must be positive integers')
    if not isinstance(carry, bytes) or len(carry) >= frame_bytes * frames_per_packet:
        raise ValueError('carry must be bytes shorter than one packet')

    packet_size = frame_bytes * frames_per_packet
    packets = []
    remaining = carry

    for chunk in chunks:
        remaining += chunk
        while len(remaining) >= packet_size:
            packets.append(remaining[:packet_size])
            remaining = remaining[packet_size:]

    return packets, remaining
