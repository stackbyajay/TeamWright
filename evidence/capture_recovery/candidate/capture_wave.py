"""Save a capture in the original device layout."""
import io
import sys
import wave


_SAMPLE_BYTES = 3
_MAX_PCM_BYTES = 16 * 1024 * 1024


def render(pcm, channels, sample_rate):
    """Wrap complete interleaved little-endian 24-bit frames in a PCM WAV."""
    if type(channels) is not int or not 1 <= channels <= 8:
        raise ValueError("channels must be an integer from 1 to 8")
    if type(sample_rate) is not int or not 1 <= sample_rate <= 384000:
        raise ValueError("sample_rate must be an integer from 1 to 384000 Hz")
    if type(pcm) is not bytes or len(pcm) > _MAX_PCM_BYTES:
        raise ValueError("pcm must be bytes of at most 16 MiB")
    if len(pcm) % (channels * _SAMPLE_BYTES):
        raise ValueError("pcm must contain whole frames")

    # wave expects native-endian samples and converts them to little-endian.
    if sys.byteorder == "big":
        native = bytearray(pcm)
        native[::3], native[2::3] = pcm[2::3], pcm[::3]
        pcm = native

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setnchannels(channels)
        stream.setsampwidth(_SAMPLE_BYTES)
        stream.setframerate(sample_rate)
        stream.writeframes(pcm)
    return buffer.getvalue()
