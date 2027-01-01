"""Save a capture in the original device layout."""
import io
import wave


def render(pcm, channels, sample_rate):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setnchannels(channels)
        stream.setsampwidth(4)
        stream.setframerate(sample_rate)
        stream.writeframes(pcm)
    return buffer.getvalue()
