"""Offline evidence check for the proposed three-call Gemini transfer pilot."""
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Context, Decimal, localcontext
import json
from pathlib import Path
import re
import sys

from .engineering import MAX_BYTES, require
from .providers import _decode

CALLS, INPUT, OUTPUT = 3, 1024, 256
REQUIRED = dict(rpm=CALLS, input_tpm=CALLS * INPUT, rpd=CALLS)
MAX_AGE = timedelta(minutes=5)  # Local review policy. No capacity is reserved.


def template():
    return dict(service=None, model=None, model_status=None, tier=None,
                observed_at=None, source=None,
                quota=dict(source=None, limits=dict.fromkeys(REQUIRED),
                           remaining=dict.fromkeys(REQUIRED), other_caps=None),
                pricing=dict(source=None, as_of=None, input_per_million_usd=None,
                             output_per_million_usd=None, reasoning=None))


def _record(data, shape):
    """Allow omissions, reject unrelated fields and never echo their values."""
    require(type(data) is dict and data.keys() <= shape.keys(), 'invalid evidence fields')
    for key, default in shape.items():
        value = data.get(key)
        if value is None or value == 'UNKNOWN':
            continue
        shape[key] = _record(value, default) if isinstance(default, dict) else value
    return shape


def _fresh(value, now):
    if not isinstance(value, str) or not re.fullmatch(
            r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}'
            r'(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])', value):
        return False
    try:
        age = now - datetime.fromisoformat(value)
        return timedelta() <= age <= MAX_AGE
    except ValueError:
        return False


def _estimate(price, tier, today, issues):
    start = len(issues)
    if price['source'] not in ('official', 'account'):
        issues.append('pricing.source requires official or account rates')
    if price['as_of'] != today.isoformat():
        issues.append('pricing.as_of must be today in UTC')
    if price['reasoning'] not in ('disabled', 'within-output-cap'):
        issues.append('pricing.reasoning must fit all billed generation in the output cap')
    rates = []
    for key in ('input_per_million_usd', 'output_per_million_usd'):
        value = price[key]
        if not isinstance(value, str) or not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,9})?', value):
            issues.append(f'pricing.{key} requires a nonnegative decimal string')
            continue
        rate = Decimal(value)
        if (tier == 'paid' and rate == 0) or (tier == 'free' and rate != 0):
            issues.append(f'pricing.{key} inconsistent with tier')
        rates.append(rate)
    if len(issues) != start or tier not in ('paid', 'free'):
        return None
    # Given the rate bounds above, 28 digits preserve the complete calculation.
    with localcontext(Context(prec=28)):
        total = CALLS * (INPUT * rates[0] + OUTPUT * rates[1]) / 1_000_000
        return format(total.normalize(), 'f')


def _check_quota(quota, issues):
    snapshot = dict(limits={}, remaining={})
    if quota['source'] != 'project':
        issues.append('quota.source requires project observations')
    if quota['other_caps'] != 'clear':
        issues.append('quota.other_caps must be checked and clear')
    for unit, required in REQUIRED.items():
        limit, remaining = quota['limits'][unit], quota['remaining'][unit]
        for name, number in (('limits', limit), ('remaining', remaining)):
            if type(number) is not int or number < 0:
                issues.append(f'quota.{name}.{unit} needs a measured nonnegative integer')
                snapshot[name][unit] = None
            else:
                snapshot[name][unit] = number
                if number < required:
                    issues.append(f'quota.{name}.{unit} below {required}')
        if type(limit) is int and type(remaining) is int and remaining > limit:
            issues.append(f'quota.remaining.{unit} exceeds limit')
            snapshot['remaining'][unit] = None
    return snapshot if quota['source'] == 'project' else None


def assess(data, *, now=None):
    """Evaluate one operator record. No provider, ledger or dispatch interaction."""
    now = datetime.now(timezone.utc) if now is None else now
    require(isinstance(now, datetime) and now.utcoffset() is not None, 'need aware clock')
    now = now.astimezone(timezone.utc)
    record = _record(data, template())
    issues = []
    if record['service'] != 'gemini-developer-api':
        issues.append('service requires Gemini Developer API')
    if record['source'] != 'configuration':
        issues.append('source requires checked configuration')
    model = record['model']
    if (record['model_status'] != 'exact' or not isinstance(model, str)
            or len(model) > 96 or not re.fullmatch(
                r'gemini-[0-9]+(?:\.[0-9]+)?-[a-z][a-z0-9]*(?:-[a-z0-9]+)*', model)
            or {'alias', 'latest', 'unknown'} & set(model.split('-'))):
        issues.append('model requires an exact configured ID')
        model = None
    tier = record['tier']
    if tier not in ('paid', 'free'):
        issues.append('tier requires paid or free')
        tier = None
    if not _fresh(record['observed_at'], now):
        issues.append('observed_at must be within the last five minutes')
    identity_ok = not issues
    estimate = _estimate(record['pricing'], tier, now.date(), issues)
    quota = _check_quota(record['quota'], issues)
    return dict(status='HOLD' if issues else 'ELIGIBLE_FOR_OWNER_REVIEW', issues=issues,
                model=model, tier=tier, required=REQUIRED.copy(),
                observed_at=record['observed_at'] if identity_ok else None,
                project_quota=quota if identity_ok else None,
                pricing=record['pricing'] if identity_ok and estimate is not None else None,
                calls_planned=CALLS, input_per_call=INPUT, output_per_call=OUTPUT,
                estimated_usd=estimate if identity_ok else None, hard_spend_cap_usd=None,
                authority_granted=False, provider_calls=0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--template', action='store_true')
    choice.add_argument('evidence', nargs='?', type=Path)
    args = parser.parse_args(argv)
    if args.template:
        print(json.dumps(template(), indent=2))
        return 0
    try:
        with args.evidence.open('rb') as handle:
            raw = handle.read(MAX_BYTES + 1)
        require(len(raw) <= MAX_BYTES, 'oversized evidence')
        result = assess(_decode(raw))
    except (OSError, ValueError, RecursionError):
        print('HOLD: invalid or unreadable evidence', file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 1 if result['issues'] else 0


if __name__ == '__main__':
    sys.exit(main())
