def packetize(chunks, frame_bytes, frames_per_packet, carry=b''):
    if type(chunks) is not list or any(type(c) is not bytes for c in chunks):
        raise ValueError
    if any(type(n) is not int or n <= 0 for n in (frame_bytes, frames_per_packet)):
        raise ValueError
    width = frame_bytes * frames_per_packet
    if type(carry) is not bytes or len(carry) >= width:
        raise ValueError
    packets = []
    tail = carry
    for i, chunk in enumerate(chunks):
        block = carry + chunk if i == 0 else chunk
        size = len(block) // width * width
        packets.extend(block[j:j + width] for j in range(0, size, width))
        tail = block[size:]
    return packets, tail
