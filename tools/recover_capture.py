"""Convert a line-oriented packet capture to PCM WAV and an erasure report."""
import argparse
import base64
import io
import json
from pathlib import Path
import random
import sys
import wave

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / 'evidence' / 'capture_recovery'
sys.path.insert(0, str(EVIDENCE / 'candidate'))
from capture_metrics import measure
from capture_restore import restore
from capture_wave import render


def record(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate JSON key')
    return result


def lines(stream):
    # A maximum packet contains 4096 frames x 8 channels x 3 bytes.
    while line := stream.readline(140001):
        if len(line) > 140000:
            raise ValueError('capture record over 140000 bytes')
        value = json.loads(line, object_pairs_hook=record)
        if not isinstance(value, dict):
            raise ValueError('expected one JSON object per line')
        yield value


def arrivals(records):
    for item in records:
        if set(item) != {'seq','data'} or not isinstance(item['data'], str):
            raise ValueError('provide seq and base64 data per packet')
        yield item['seq'], base64.b64decode(item['data'],validate=True)


def read_pcm(wav):
    """wave.readframes returns native byte order. Compare packed little-endian data."""
    audio = wav.readframes(wav.getnframes())
    if sys.byteorder == 'little':
        return audio
    little = bytearray(audio)
    little[::3], little[2::3] = audio[2::3], audio[::3]
    return bytes(little)


def recover(stream, max_gap):
    records = lines(stream)
    config = next(records, {})
    if set(config) != {'start','count','channels','frames_per_packet','sample_rate'}:
        raise ValueError('missing or unknown capture metadata')
    rate = config.pop('sample_rate')
    channels = config['channels']
    pcm, lost = restore(arrivals(records), max_gap=max_gap, **config)
    data = render(pcm,channels,rate)
    with wave.open(io.BytesIO(data),'rb') as wav:
        if (wav.getparams()[:4] != (channels, 3, rate, len(pcm)//(3*channels))
                or read_pcm(wav) != pcm):
            raise ValueError('WAV round trip failed')
    metrics = measure(pcm,channels,lost)
    return data, dict(sample_rate=rate, max_gap=max_gap, erased_intervals=lost, **metrics)


def demo_capture():
    # Low-amplitude synthetic test data. Fixed loss positions include wrap.
    source = dict(start=65000,count=2000,channels=4,frames_per_packet=48,sample_rate=48000)
    missing = {0,535,536,1999}
    rng = random.Random(42)
    arrivals, expected = [], bytearray()
    for i in range(source['count']):
        payload = b''.join(rng.randrange(-2048,2048).to_bytes(3,'little',signed=True)
                           for _ in range(4*48))
        if i in missing:
            expected.extend(bytes(len(payload)))
        else:
            arrivals.append(dict(seq=(65000+i)%65536,data=base64.b64encode(payload).decode()))
            expected.extend(payload)
    arrivals += arrivals[::101]
    rng.shuffle(arrivals)
    raw = b''.join((json.dumps(row)+'\n').encode() for row in [source,*arrivals])
    return raw, expected


def save(folder, audio, report, raw=None):
    folder.mkdir(parents=True,exist_ok=False)
    written = []
    files = {'recovered.wav':audio, 'metrics.json':(json.dumps(report,indent=2)+'\n').encode()}
    if raw is not None:
        files['packets.jsonl'] = raw
    try:
        for name,payload in files.items():
            path = folder/name
            with path.open('xb') as stream:
                written.append(path)
                stream.write(payload)
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        if not any(folder.iterdir()):
            folder.rmdir()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--input', type=Path, help='capture JSONL')
    group.add_argument('--demo', action='store_true', help='generate a shuffled four-channel recording')
    parser.add_argument('--max-gap', type=int, help='maximum consecutive missing packets, default from the approved demo')
    parser.add_argument('output',type=Path,help='new output directory')
    args = parser.parse_args()
    gap = args.max_gap
    if gap is None:
        saved = json.loads((EVIDENCE/'evidence.json').read_text())
        gap = int(saved['plan']['scope']['answers']['max_gap'])
    if args.demo:
        raw, reference = demo_capture()
        audio, report = recover(io.BytesIO(raw),gap)
        with wave.open(io.BytesIO(audio),'rb') as wav:
            if read_pcm(wav) != reference or report['valid_frames'] != 95808:
                raise ValueError('demo differs from the known input')
        report['demo_reference'] = 'PASS'
    else:
        with args.input.open('rb') as stream:
            audio, report = recover(stream,gap)
    save(args.output, audio, report, raw if args.demo else None)
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,RecursionError) as error:
        sys.exit(f'Capture stopped: {error}')
