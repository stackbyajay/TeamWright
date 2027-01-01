"""Bound an owner's proposed workload using explicit, profile-specific observations.

All times are integer milliseconds. Rates are thousandths of a token per second.
Evidence describes capacity on one host, never correctness or authorisation.
"""
from copy import deepcopy
import re

from .engineering import digest, require


def _integer(value, low=1):
    return type(value) is int and low <= value <= 10**12


def _exact(value, keys):
    return isinstance(value, dict) and value.keys() == set(keys)


def validate(policy, profiles, basis):
    require(_exact(policy, ('max_parallel_calls','reserve_ms','profiles','demand')),
            'provide parallel calls, reserve, capacity profiles and per-module demand')
    require(_integer(policy['max_parallel_calls']) and policy['max_parallel_calls'] <= 4
            and _integer(policy['reserve_ms'], 0), 'invalid parallel limit or reserve')
    require(_exact(policy['demand'], [row['module'] for row in basis.values()]),
            'provide demand for exactly the planned modules')
    for row in policy['demand'].values():
        require(_exact(row, ('prompt_tokens','output_tokens')) and all(map(_integer, row.values())),
                'give positive whole prompt and output estimates')
    records = policy['profiles']
    require(isinstance(records, dict) and records.keys() <= profiles.keys(),
            'unrecognised profile in capacity record')
    require(len({row['kind']=='custom' for row in profiles.values()}) <= 1,
            'keep fixture and live capacity plans separate')
    require(len({row['fingerprint'] for row in profiles.values()}) == len(profiles),
            'each capacity profile must represent distinct settings')
    for label, record in records.items():
        fields = ['startup_ms','prompt_milli_tps','output_milli_tps','timeout_seconds','max_output_tokens']
        require(isinstance(record, dict), 'expected a capacity record')
        if record.get('source') == 'observed':
            fields_id = digest({k:v for k,v in record.items() if k!='observation_id'})
            require(record.get('observation_id') == fields_id, 'measured capacity changed, import the source again')
            fields_extra = ['observation_id','evidence']
        else:
            fields_extra = ['evidence'] if 'evidence' in record else []
        require(_exact(record, fields+fields_extra+['fingerprint','source'])
                and record['fingerprint']==profiles[label]['fingerprint']
                and record['source'] in ('observed','estimate','fixture')
                and (record['source']=='fixture') == (profiles[label]['kind']=='custom')
                and ('evidence' not in record or isinstance(record['evidence'],str)
                     and re.fullmatch('[a-f0-9]{64}',record['evidence']))
                and _integer(record['startup_ms'],0)
                and all(_integer(record[key]) for key in fields[1:]),
                'invalid capacity record or profile identity for '+label)


def _duration(tokens, rate):
    return (tokens * 1_000_000 + rate - 1) // rate


def cost(record, demand, limits, reserve):
    if record is None:
        return dict(status='NO_MEASUREMENT')
    window = min(record['timeout_seconds'], limits['seconds_per_call']) * 1000
    ceiling = min(record['max_output_tokens'], limits['tokens_per_call'])
    rate = record['output_milli_tps']
    prompt = _duration(demand['prompt_tokens'], record['prompt_milli_tps'])
    fixed = record['startup_ms'] + prompt + reserve
    output = _duration(demand['output_tokens'], rate)
    # The worker rejects completions at the deadline, hence the strict margin.
    possible = max(0, (window - fixed - 1) * rate // 1_000_000)
    status = 'FIT'
    if demand['output_tokens'] > ceiling:
        status = 'OUTPUT_LIMIT'
    elif fixed + output >= window:
        status = 'TIME_LIMIT'
    return dict(status=status, source=record['source'], forecast_ms=fixed+output,
                startup_ms=record['startup_ms'], prompt_ms=prompt, output_ms=output,
                reserve_ms=reserve, budget_ms=window, output_limit=ceiling,
                feasible_output_tokens=min(ceiling, possible))


def eligible(row, recommendation):
    return row.get('status')=='FIT' or ('management' in recommendation and row.get('status')=='CAUTION')


def select(policy, limits, module, choices, *, adaptive=False):
    """Compare only providers with full skill coverage or explicit trial permission."""
    demand = policy['demand'][module]
    comparisons = {key:cost(policy['profiles'].get(key),demand,limits,policy['reserve_ms'])
                   for key in sorted(choices)}
    if adaptive:
        for row in comparisons.values():
            if row['status'] == 'NO_MEASUREMENT':
                # No history is a normal cold start. Enforce the explicit request limits.
                row.update(source='unmeasured', budget_ms=1000*limits['seconds_per_call'],
                           output_limit=limits['tokens_per_call'], forecast_ms=None)
            if row['status'] != 'FIT':
                row.update(signal=row['status'], status='CAUTION')
    eligible = [key for key in comparisons if comparisons[key]['status'] in ('FIT','CAUTION')]
    # Keep capability evidence primary. Prefer observations over guesses at equal coverage.
    def preference(key):
        result = comparisons[key]
        if adaptive:
            kind, needs_brief, trial, specialist, load, _ = choices[key]
            return (kind, needs_brief, trial, specialist, load, result['status']=='CAUTION',
                    result['source']=='unmeasured', result['source']=='estimate', result['forecast_ms'] or 0, key)
        return (*choices[key][:-1], result['source']=='estimate', result['forecast_ms'], key)
    eligible.sort(key=preference)
    if not eligible:
        return dict(status='NO_FIT' if choices else 'SKILL_GAP', profile=None,
                    alternatives=[], comparisons=comparisons)
    chosen = eligible[0]
    return dict(profile=chosen, alternatives=eligible[1:], comparisons=comparisons,
                **comparisons[chosen])


def explain(module, assessment):
    reasons = ', '.join(name+'='+row['status'] for name,row in assessment['comparisons'].items())
    return (f'No approved capacity fits {module} ({reasons}). '
            'Review the workload, supply measurements or propose a different profile. Confirm a revised plan.')


def report(policy, tasks):
    return dict(**deepcopy(policy), tasks=tasks,
                basis='Owner estimates include startup, prompt processing, generation and reserve. '
                      'Rates are in thousandths of a token per second. Estimates do not guarantee completion.',
                enforcement='The mission limits active assignments through independent review, including serial calls.')


def apply_forecast(assessment, effort):
    """Use the same whole-minute lower bound when planning and validating the reporting tree."""
    require(assessment['tasks'].keys()==effort.keys(), 'capacity tasks differ from assignment scope')
    for task, fit in assessment['tasks'].items():
        if fit['status']=='FIT':
            floor = (fit['forecast_ms'] + 59_999) // 60_000
            effort[task] = [max(floor, value) for value in effort[task]]


def check_limits(recommendation, name, receipt):
    fit = recommendation['capacity']['tasks'][name]
    cold = 'management' in recommendation and fit.get('source')=='unmeasured'
    allowed = (int, float) if cold else (int,)
    require(type(receipt['timeout_seconds']) in allowed and type(receipt['max_output']) is int
            and 0 < receipt['timeout_seconds']*1000 <= fit['budget_ms']
            and 0 < receipt['max_output'] <= fit['output_limit']
            and (cold or (receipt['timeout_seconds']*1000 == fit['budget_ms']
                      and receipt['max_output'] == fit['output_limit'])),
            'request differs from the approved profile limits')


def allocate(tasks, total):
    """Retain minimum coverage for every job, then spend spare tokens in mission order."""
    viable = [row for row in tasks.values() if row['status'] in ('FIT','CAUTION')]
    minimum = [min(c['output_limit'] for c in row['comparisons'].values() if c['status'] in ('FIT','CAUTION'))
               for row in viable]
    # If even the cheapest route exceeds the budget, show its actual cost.
    # The existing aggregate gate then blocks confirmation.
    spare = max(0, total - sum(minimum))
    for row, floor in zip(viable, minimum):
        ranked = [row['profile'], *row['alternatives']]
        candidates = row['comparisons']
        chosen = next(name for name in ranked if candidates[name]['output_limit'] <= floor+spare)
        row.pop('signal',None)
        spare -= candidates[chosen]['output_limit'] - floor
        row.update(candidates[chosen], profile=chosen, alternatives=[k for k in ranked if k!=chosen])
    spare = total - sum(row['output_limit'] for row in viable)
    for row in viable:
        # Advice lists only single substitutions that keep the other caps intact.
        allowed = row['output_limit']+spare
        row['over_budget'] = [name for name in row['alternatives']
                              if row['comparisons'][name]['output_limit']>allowed]
        row['alternatives'] = [name for name in row['alternatives'] if name not in row['over_budget']]
