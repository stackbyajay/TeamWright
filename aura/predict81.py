"""Bounded prediction check for the PCM16 WAV regression, using public data only."""
import json
from . import diagnosis65, pcm_trace80
from .engineering import digest, require

SAMPLES = [0, 32767, -32768, 0, 42, 32767]
MEASURED = [[2], [1, 5]]
PROBE = [0, 1, 2, -32768]
FIELDS = ('cause', 'block', 'local', 'expected', 'probe')


def assignment(obj):
    """Serialize only the worker's five fields, without inventing or fixing values."""
    require(type(obj) is dict and set(obj) == set(FIELDS) | {'prediction'},
            'expected five diagnosis fields and a prediction')
    body = {k: obj[k] for k in FIELDS}
    source = diagnosis65.PREFIX + json.dumps(body, sort_keys=True, separators=(',', ':')) + '\n'
    diagnosis65.parse(source)
    return source


def assess(obj):
    """Compare a prediction to both the claimed fault and the measured result.

    Hold back channel 1's faulty values even on correction. This is a
    consistency test on a previously used public example, not a blind trial.
    """
    source = assignment(obj)
    prediction = obj['prediction']
    require(type(prediction) is list and len(prediction) == 2 and
            all(type(r) is list and len(r) <= 3 and all(
                type(v) is int and 0 <= v < 2**63 for v in r) for r in prediction),
            'expected exactly two short lists of non-negative integer positions')
    result = pcm_trace80.assess_stereo(source, SAMPLES, MEASURED, PROBE)
    theory = pcm_trace80.assess_stereo(source, SAMPLES, prediction, PROBE)
    wrong = list(result['mismatches'])
    advice = []
    if 'cause' in wrong:
        for kind,example in result['counterexamples'].items():
            if example['channel'] == 0:
                label = {'skip_first':'skipping the first frame with original numbering',
                         'skip_and_rebase':'skipping the first frame and renumbering'}.get(kind,'your cause')
                text = (f"On channel 0 {label} predicts {example['predicted']} "
                        f"at event {example['event']}, but the scanner reports {example['observed']}.")
                if text not in advice:
                    advice.append(text)
        advice.append('Re-evaluate the exact expression in result.append for both channels.')
    if prediction != MEASURED:
        wrong.append('prediction')
        if prediction[0] != MEASURED[0]:
            advice.append('The first predicted channel must reproduce the observed list [2].')
        if prediction[1] != MEASURED[1]:
            advice.append('The second prediction disagrees. Trace every hit on channel 1.')
    if 'cause' in theory['mismatches']:
        wrong.append('cause_prediction')
        advice.append('Your prediction is inconsistent with your own fault description.')
    coords = [k for k in ('block','local','expected') if k in wrong]
    if coords:
        advice.append('Recheck '+', '.join(coords)+
                      ' against the first wrong row, starting at channel zero. Distinguish reported and required values.')
    if 'probe' in wrong:
        advice.append('Split the probe into pairs and count frame rows from zero.')
    passed = not wrong and result['status'] == theory['status'] == 'CONSISTENT'
    require(passed or advice, 'inconclusive public evidence')
    return dict(status='CONSISTENT' if passed else 'REJECT', mismatches=sorted(wrong),
                feedback=' '.join(advice), counterexamples=result['counterexamples'],
                answer_id=digest(obj), repair_authorized=False)


def preserved(prediction):
    hits = set()
    for channel, (got,want) in enumerate(zip(prediction,MEASURED,strict=True)):
        if len(got)==len(want):
            hits.add((channel,'length'))
        hits.update((channel,j) for j,(a,b) in enumerate(zip(got,want)) if a==b)
    return hits


def decide(first, second=None):
    """Describe public progress only. A separate verifier must still accept a match."""
    old = assess(first)
    if second is None:
        return 'INDEPENDENT_REVIEW' if old['status']=='CONSISTENT' else 'PUBLIC_CORRECTION'
    require(old['status']=='REJECT', 'a passing prediction cannot request correction')
    new = assess(second)
    if old['answer_id'] == new['answer_id']:
        return 'ESCALATE_NO_PROGRESS'
    if (set(new['mismatches']) - set(old['mismatches']) or
            preserved(first['prediction']) - preserved(second['prediction'])):
        return 'ESCALATE_REGRESSION'
    return 'INDEPENDENT_REVIEW' if new['status']=='CONSISTENT' else 'ESCALATE_EXHAUSTED'
