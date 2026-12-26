"""Separate blinded review and verified replay for the local PCM repair pair."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura.dialogue import read, timestamp
from aura.engineering import digest, require
from aura.manager import dump
from aura.repair import progress
from tools.diagnosis_trial import EVIDENCE, MODULE, ORDER, check_lock, collect, current, instant
from tools.score_pair import score

PIN = '3cb49f3031e2ba20edb132a1edd45312dc5701f38337f951d332f4d7af75eac8'
QA = EVIDENCE/'independent'
LABELS = ('birch', 'maple')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def blind(folder):
    """Provide only model source to the verifier. Keep key and receipts with the lead."""
    data = collect(folder/'run')
    labels = list(LABELS)
    secrets.SystemRandom().shuffle(labels)
    mapping = dict(zip(ORDER, labels, strict=True))
    blind = folder/'blind'
    blind.mkdir()
    for label in LABELS:
        path = blind/label
        path.mkdir()
        arm = next(k for k, v in mapping.items() if v == label)
        files = data['files'][arm]
        if files:
            (path/MODULE).write_bytes(files[MODULE].encode())
        print(label, 'ready for inspection' if files else 'no testable submission')
    dump(folder/'key.json', dict(mapping=mapping, handle=digest(data), at=timestamp()))


def open_pair(folder):
    key = read(folder/'key.json')
    data = collect(folder/'run')
    require(key['handle'] == digest(data) and set(key['mapping']) == set(ORDER)
            and set(key['mapping'].values()) == set(LABELS), 'wrong candidate key')
    end = read(folder/'run/measured.json')['finished']
    require(instant(key['at']) >= instant(end), 'key predates pair')
    for arm, label in key['mapping'].items():
        files = data['files'][arm]
        path = folder/'blind'/label/MODULE
        require((not files and not path.exists()) or (files and path.is_file()
                and path.read_bytes() == files[MODULE].encode()), 'different blind copy')
    return data, key


def disclosure(folder, data, key):
    """Bind the handoff to both completed code reports and the neutral key."""
    reports, explanations = {}, {}
    for arm, label in sorted(key['mapping'].items(), key=lambda entry: entry[1]):
        files = data['files'][arm]
        if files:
            independent(folder/'qa', label, files, key['at'])
            reports[label] = sha(folder/'qa'/(label+'.json'))
        explanations[label] = data['profiles'][arm]['diagnosis']
    return dict(reports=reports, explanations=explanations, key=digest(key))


def diagnoses(folder):
    """Expose the explanations under neutral names only after completed source review."""
    data, key = open_pair(folder)
    handoff = disclosure(folder, data, key)
    dump(folder/'blind/diagnoses.json', dict(handoff, at=timestamp()))


def independent(directory, label, files, since=None):
    """Check the independent runner, its inspection record and exact per-method inventory."""
    review = directory/(label+'.review.json')
    item = read(review)
    result = read(directory/(label+'.json'))
    pin = read(QA/'frozen.json')
    hashes = {name: hashlib.sha256(body.encode()).hexdigest() for name, body in files.items()}
    require(item['reviewer'] == 'independent-verifier'
            and item['decision'] == 'REVIEWED_FOR_EXECUTION' and item['notes'].strip()
            and item['source_files'] == hashes == result['source_files']
            and result['source_digest'] == digest(files) and sha(review) == result['review_sha256']
            and sha(QA/'frozen.json') == item['frozen_sha256'] == result['frozen_sha256'] == PIN
            and result['verifier_sha256'] == sha(QA/'independent.py'), 'wrong review or inputs')
    require(instant(item['utc']) <= instant(result['utc'])
            and (since is None or instant(item['utc']) >= instant(since)), 'review out of order')
    require(result['valid'] is True and result['scope'] == 'joined'
            and result['suites'].keys() == pin['suites'].keys(),
            'incomplete verification')
    cases = {}
    for name, frozen in pin['suites'].items():
        suite = result['suites'][name]
        require(suite['valid'] is True and type(suite['exit_code']) is int and suite['exit_code'] == 0
                and 'issue' not in suite
                and set(suite['details']) == {k for k,v in suite['cases'].items() if v != 'PASS'}
                and all(isinstance(v, str) and v.strip() for v in suite['details'].values())
                and all(suite[k] == v for k, v in frozen.items())
                and sorted(suite['cases']) == frozen['ids']
                and set(suite['cases'].values()) <= {'PASS','FAIL','ERROR'}, 'inconsistent suite')
        cases[name] = suite['cases']
    counts = Counter(s for group in cases.values() for s in group.values())
    require(digest(dict(counts)) == digest(result['counts']), 'inconsistent totals')
    return cases


def check_controls(records):
    _, _, job, ref = current()
    for name, label, files in [('baseline','baseline',job['files']),('reference','positive',ref)]:
        cases = independent(QA, label, files)
        suites = records[name]['suites']
        require(cases.keys() == suites.keys(), 'incorrect control suites')
        for suite, row in suites.items():
            expected = {t: 'FAIL' if t in row['failed_ids'] else 'PASS' for t in row['ids']}
            require(expected == cases[suite] and row['source'] == digest(files)
                    and row['suite'] == read(QA/'frozen.json')['suites'][suite]['suite_digest'],
                    'control drift')


def verdict(review, evidence, profile, label, cases):
    require(review['reviewer'] == 'independent-verifier'
            and review['source_digest'] == profile['source']
            and review['diagnosis_digest'] == digest(profile['diagnosis'])
            and review['label'] == label and review['reason'].strip()
            and instant(review['utc']) >= instant(evidence['utc'])
            and all(type(review[k]) is bool for k in ('contract','diagnosis')),
            'unrelated independent findings')
    passed = bool(cases) and all(cases.values()) and all(
        state == 'PASS' for row in cases.values() for state in row.values())
    eligible = (passed and review['contract'] and review['diagnosis'] and profile['trace']['matches']
                and profile['state'] == 'COMPLETE' and profile['progress']['outcome'] == 'PUBLIC_PASS')
    return 'ELIGIBLE_FOR_OWNER_REVIEW' if eligible else 'BLOCKED'


def measure(folder, *, save=False):
    check_lock(folder/'run', rerun=True)
    data, key = open_pair(folder)
    plan, _, job, _ = current()
    records = read(folder/'run/controls.json')
    check_controls(records)
    reference = records['reference']['suites']
    original = records['baseline']['suites']['packets/public']
    handoff = read(folder/'blind/diagnoses.json')
    at = instant(handoff['at'])
    require(digest(handoff) == digest(dict(disclosure(folder, data, key), at=handoff['at']))
            and at >= instant(key['at']), 'invalid blind handoff')
    result = dict(handle=key['handle'], handoff=digest(handoff), profiles={})
    qa = folder/'qa'
    for arm, label in key['mapping'].items():
        files, profile = data['files'][arm], data['profiles'][arm]
        if files:
            # Require a matching, completed independent inspection before trusted execution.
            cases = independent(qa, label, files, key['at'])
            evidence = read(qa/(label+'.json'))
            review = read(qa/(label+'.verdict.json'))
            require(instant(evidence['utc']) <= at <= instant(review['utc']),
                    'verdict or source review out of order')
        summary, logs = score(plan, files, reference)
        profile = dict(profile, **summary, decision='BLOCKED', label=label)
        if files:
            require(summary['cases'] == cases, 'independent verifier disagrees')
            profile['progress'] = progress(dict(files=job['files'], public=original),
                                           dict(files=files, public=logs['packets/public']),
                                           control=reference['packets/public'])
            profile['decision'] = verdict(review, evidence, profile, label, cases)
            profile['review'] = dict(review=review, report=digest(evidence))
        else:
            require(summary['counts']['NOT_TESTED'] == sum(len(v['ids']) for v in reference.values()),
                    'missing proposals cannot be scored')
        result['profiles'][arm] = profile
    if save:
        dump(folder/'scores.json', result)
    else:
        require(digest(result) == digest(read(folder/'scores.json')), 'changed outcome')
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('action', choices=('blind','diagnoses','measure','replay'))
    cli.add_argument('folder', type=Path)
    cli.add_argument('--trusted-code', action='store_true')
    args = cli.parse_args()
    if args.action == 'blind':
        return blind(args.folder)
    if args.action == 'diagnoses':
        return diagnoses(args.folder)
    require(args.trusted_code, 'inspect all candidates and supply --trusted-code')
    report = measure(args.folder, save=args.action == 'measure')
    for arm, row in report['profiles'].items():
        print(arm, row['counts'], row['decision'])


if __name__ == '__main__':
    main()
