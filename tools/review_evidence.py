"""Collect local observations from the trusted PCM or historical label fixture."""
import argparse
import json
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aura import evidence_review, investigate83, predict81, row810, wav_worker81
from aura.engineering import digest, require
from tools import demo80, measure82


def pcm():
    """Distinguish sample offsets from an incorrect fixed stereo stride."""
    files = {measure82.A: demo80.REFERENCE['channel_samples'],
             measure82.B: demo80.REFERENCE['rail_frames'],
             measure82.D: wav_worker81.FAULTY}
    samples = predict81.SAMPLES
    first = measure82.measure(files, samples, 2)
    width = investigate83.next_width(first)
    inputs = {'stereo': dict(samples=samples, channels=2),
              'contrast': dict(samples=samples, channels=width)}

    def observed(probe):
        rows = measure82.measure(files, **probe)['observed']
        return [value for c, values in enumerate(rows) for n in values for value in (c, n)]

    def positions(probe, fixed):
        # Independent reference, enumerate original samples with divmod.
        events = []
        for offset, sample in enumerate(probe['samples']):
            if sample in (-32768, 32767):
                frame, channel = divmod(offset, probe['channels'])
                events.append((channel, 2 * frame + channel if fixed else frame))
        return [value for pair in sorted(events) for value in pair]

    contract = ('For each full-scale PCM16 sample report its zero-based frame. '
                'Values are channel and position pairs in channel order. '
                'The rival always counts two samples per frame and adds the channel.')
    proof = evidence_review.measure('pcm', files[measure82.D], contract, inputs, observed,
                                    lambda p: positions(p, False), lambda p: positions(p, True))
    second = measure82.measure(files, samples, width)
    finding = investigate83.decide([first, second])
    require(finding['status'] == 'UNIQUE' and proof['separates'] == ['contrast'],
            'scan diagnosis still ambiguous')
    # Existing case, additional validation data kept out of probe selection.
    control = [0, 32767, 9, 0, -32768, 7, -32768, 5, 32767, 1]
    extra = measure82.measure(files, control, 5)
    require(investigate83.decide([extra]) == finding, 'independent width disagrees')
    return dict(evidence=proof, source_files=first['source_sha256'], finding=finding,
                confirmation=extra, decision='OWNER_REVIEW', permit_write=False)


def label():
    from tools.trial89 import rejection
    from tools.trial810 import ReviewTrial, verify_previous
    previous = rejection(ReviewTrial.archive)
    verify_previous(ReviewTrial.previous, previous)
    proof = row810.review_evidence(previous)
    return dict(evidence=proof, decision='OWNER_REVIEW', permit_write=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', choices=['pcm', 'label'])
    args = parser.parse_args()
    report = {'pcm': pcm, 'label': label}[args.case]()
    print(json.dumps(dict(report, evidence_sha256=digest(report['evidence'])),
                     indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
