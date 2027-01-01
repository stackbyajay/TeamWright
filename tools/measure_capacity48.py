"""Import v0.4.7's local Ollama timings for planning only. No inference or skill credit.

The checked-in study record identifies the original samples. The private kit
supplies the frozen profile, receipts and log excerpts. Only request-wide rates
are used. A timeout can supply a progress rate but never an exact output count.
"""
import argparse
import hashlib
import json
import re
import sys
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from aura import profiles
from aura.dialogue import read
from aura.engineering import digest, require

INDEX = ROOT/'docs/qualification/0.4.7/live.json'


def _timings(raw, row, receipt):
    require(hashlib.sha256(raw).hexdigest() == row['excerpt_sha256'], 'service excerpt changed')
    text = raw.decode('utf-8')
    starts = re.findall(r'llama-server started in ([0-9.]+) seconds', text)
    require(starts and max(map(Decimal, starts)) == Decimal(str(row['runner_start_seconds'])),
            'startup measurement missing or inconsistent')
    require(re.findall(r'new prompt, .*task.n_tokens = (\d+)', text) == [str(row['prompt_tokens'])],
            'prompt measurement missing or inconsistent')
    progress = re.findall(r'n_gen =\s+(\d+), tg =\s+([0-9.]+) t/s', text)
    last = (int(progress[-1][0]), float(progress[-1][1])) if progress else (None, None)
    require(len(progress) == row['progress_observations']
            and last == (row['progress_last_tokens'], row['progress_last_tps']),
            'generation samples changed')
    prompt = re.findall(r'prompt processing, .+? / ([0-9.]+) tokens per second', text)
    averages = re.findall(r'\|\s+(prompt )?eval time = .*? /\s+(\d+) tokens .*?,\s+([0-9.]+) tokens per second', text)
    output = [rate for count, rate in progress]
    if receipt['status'] == 'TIMEOUT':
        require(progress and not averages and 'output_tokens' not in receipt
                and row['reported_output_tokens'] is None and row['observed_output_lower_bound'] == last[0],
                'timeout must retain a lower bound without a final meter')
    else:
        require(receipt['status'] == 'AWAITING_INSPECTION'
                and receipt['reported_model'] == receipt['requested_model']
                and receipt['output_tokens'] == row['reported_output_tokens'] == row['observed_output_lower_bound']
                and receipt['input_tokens'] == row['prompt_tokens']
                and [(label, int(n)) for label, n, _ in averages] ==
                [('prompt ', receipt['input_tokens']), ('', receipt['output_tokens'])],
                'incomplete or inconsistent final meter')
        prompt.append(averages[0][2])
        output.append(averages[1][2])
    require(prompt and output, 'missing throughput')
    return max(map(Decimal, starts)), min(map(Decimal, prompt)), min(map(Decimal, output))


def _measure(folder, profile):
    op, run = folder/'live47', folder/'live'
    index = read(INDEX)
    frozen = {}
    for line in (op/'frozen.sha256').read_text().splitlines():
        checksum, name = line.split('  ', 1)
        require(name not in frozen, 'duplicate frozen entry')
        frozen[name] = checksum
    for name in ('live47/local.toml', 'live47/model.json', 'live/requirements.json'):
        require(hashlib.sha256((folder/name).read_bytes()).hexdigest() == frozen[name],
                'measurement inputs differ from the frozen trial')
    _, settings = profiles.selected(op/'local.toml', profile)
    model, scope = read(op/'model.json'), read(run/'requirements.json')
    state, telemetry = read(op/'final-state.json'), read(op/'telemetry.json')
    require(settings['kind'] == 'ollama' and settings['model'] == model['name'] == model['model'] == index['model']
            and model['digest'] == index['model_sha256'], 'unexpected model')
    require(state['id'] == index['mission'] and scope['scope_id'] == index['scope_id']
            and scope['agreement']['source'] == 'operator' and scope['agreement']['reply'] == 'yes'
            and digest(state['plan']) == state['plan_id'] and state['plan']['scope'] == scope
            and digest(telemetry) == digest(index['telemetry']), 'inconsistent operator trial')
    fingerprint = digest(settings)
    attempts = [key for key, count in index['attempts'].items() if count]
    pickups = [event for event in state['events'] if event['action'] == 'PICKUP']
    require([event['task'] for event in pickups] == attempts, 'unexpected or incomplete pickups')
    records, samples = {}, []
    for key, pickup in zip(attempts, pickups):
        receipt = read(run/'receipts'/(key+'-1.json'))
        row = telemetry[key]
        route = scope['recommendation']['routing']['assignments'][key]
        require(digest(receipt) == state['tasks'][key]['receipt_id']
                and receipt['task'] == key and receipt['ticket'] == pickup['ticket']
                and receipt['route'] == route and pickup['route_id'] == digest(route)
                and receipt['provider'] == route['kind'] == 'ollama' and route['profile'] == profile
                and receipt['requested_model'] == route['model'] == model['name']
                and route['fingerprint'] == fingerprint and receipt['worker'] == pickup['worker'] == 'provider-'+key
                and receipt['packet'] == digest(read(run/'outbox'/(key+'-1.json'))),
                'inconsistent provider receipt')
        require(row['service'] == 'Ollama' and row['loopback'] is True and row['requests'] == 1
                and row['recorded_seconds'] == receipt['elapsed_seconds'] and row['status'] == receipt['status']
                and receipt['timeout_seconds'] == settings['timeout'] == index['seconds_per_call']
                and receipt['max_output'] == settings['max_tokens'] == index['max_output_per_call'],
                'inconsistent runtime evidence')
        samples.append(_timings((op/f'service-{key}.txt').read_bytes(), row, receipt))
        records[key] = digest(receipt)
    startup, prompt, output = zip(*samples)
    rates = [int(min(values)*1000) for values in (prompt, output)]
    require(min(rates) > 0, 'rate below measurement resolution')
    return dict(fingerprint=fingerprint, source='observed',
                startup_ms=int((max(startup)*1000).to_integral_value(rounding=ROUND_CEILING)),
                prompt_milli_tps=rates[0], output_milli_tps=rates[1],
                timeout_seconds=settings['timeout'], max_output_tokens=settings['max_tokens'],
                evidence=digest(dict(mission=state['id'], plan=state['plan_id'], model=model['digest'],
                                     fingerprint=fingerprint, telemetry=telemetry, receipts=records)))


def measure(folder: Path, profile: str):
    """Derive timing assumptions from the private study, without running any saved code."""
    require(isinstance(profile, str) and profile.strip(), 'select a measured profile')
    try:
        record = _measure(folder, profile)
        return dict(record, observation_id=digest(record))
    except (KeyError, TypeError, OSError, ArithmeticError) as exc:
        raise ValueError('missing or malformed measurement evidence') from exc


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder', type=Path)
    cli.add_argument('--profile', required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(measure(args.folder, args.profile), indent=2))
    except ValueError as exc:
        cli.error(str(exc))
