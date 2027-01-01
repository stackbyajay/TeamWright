"""Prepare and rank an opt-in local workforce. Offline planning only."""
import argparse
from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import sqlite3

from . import accountability, route_history, routing, workforce
from .engineering import digest, require

_SETTINGS = {'unavailable', 'isolated_functions', 'configuration', 'estimated_micro_usd'}


def _performance(db, team):
    """Count a completed independent review only at the same binding, module and skills."""
    employees = team['employees']
    totals = {}
    for record in accountability._history(db):
        if record['project_id'] != team['project_id'] or record['attribution'] != 'BOUND':
            continue
        for row in record['assignments']:
            name = row['employee']
            member = employees.get(name)
            if not member or (row['epoch'], row['fingerprint']) != (
                    member['epoch'], member['fingerprint']):
                continue
            module = row['module']
            if (module not in team['needs'] or sorted(row['skills']) != sorted(team['needs'][module])
                    or row['review'] not in ('PASS', 'FAIL')
                    or row['mode'] != ('FIXTURE' if row['provider'] == 'custom' else 'PROVIDER')):
                continue
            counts = totals.setdefault(module, {}).setdefault(name, dict(passed=0, failed=0))
            counts['passed' if row['review'] == 'PASS' else 'failed'] += 1
    return totals


def prepare(db, project_id, spec, *, registry=None, settings=None):
    """Replace previous statistics with a snapshot from the current workforce."""
    from .design import design
    require('delegation' not in spec, 'prepare from the original design, without a delegation snapshot')
    out = workforce.prepare(db, project_id, spec)
    team = out['management']['workforce']
    policy = dict(version=1, workforce=team['seal'],
                  settings=deepcopy({} if settings is None else settings),
                  history=route_history.history(registry) if registry is not None else [],
                  performance=_performance(db, team))
    out['delegation'] = dict(policy, seal=digest(policy))
    design(out)
    return out


def check_current(db, plan):
    frozen = plan.get('delegation')
    if frozen is not None:
        live = _performance(db, plan['management']['workforce'])
        require(digest(live) == frozen['performance_id'],
                'review history changed, prepare a new work allocation and reconfirm')


def _validate(policy, team, profiles, basis):
    require(team and 'workforce' in team and isinstance(policy, dict)
            and policy.keys() == {'version','workforce','settings','history','performance','seal'}
            and type(policy['version']) is int and policy['version'] == 1
            and policy['workforce'] == team['workforce']['seal']
            and policy['seal'] == digest({k:v for k,v in policy.items() if k != 'seal'}),
            'need an intact delegation snapshot for this workforce')
    kinds = {p['kind'] for p in profiles.values()}
    require(not {'custom','ollama'} <= kinds, 'keep local Ollama trials and simulated workers separate')
    settings = policy['settings']
    require(isinstance(settings, dict) and settings.keys() <= _SETTINGS, 'unknown delegation option')
    modules = {row['module']:row for row in basis.values()}
    for key, allowed in [('unavailable', profiles), ('isolated_functions', modules)]:
        names = settings.get(key, [])
        require(isinstance(names, list) and all(type(k) is str and k in allowed for k in names)
                and len(set(names)) == len(names), 'invalid '+key)
    for module in settings.get('isolated_functions', []):
        row = modules[module]
        require(not row['handoffs'] and row['internal_contracts'] == 1 and row['risk']=='standard'
                and module not in team.get('novel',[]) and module not in team.get('uncertainties',{}),
                'a coding benchmark can only support an isolated standard function')
    pins = settings.get('configuration', {})
    require(isinstance(pins, dict) and pins.keys() <= profiles.keys()
            and all(routing._hex(v) for v in pins.values()), 'invalid configuration pins')
    route_history.validate(policy['history'])
    for person, key in pins.items():
        profile = profiles[person]
        require(any(row['configuration'] == key and row['model'] == profile['model']
                    and row['provider'] == profile['kind'] and row['profile'] == profile['fingerprint']
                    for row in policy['history']), 'pin differs from the employee profile or registry')
    if 'estimated_micro_usd' in settings:
        prices = settings['estimated_micro_usd']
        require(isinstance(prices, dict) and prices.keys() == profiles.keys()
                and all(type(n) is int and 0 <= n <= 10**12 for n in prices.values()),
                'provide comparable whole micro-USD estimates for every profile or omit all prices')
    stats = policy['performance']
    require(isinstance(stats,dict) and stats.keys() <= modules.keys(), 'wrong module history')
    for people in stats.values():
        require(isinstance(people,dict) and people.keys() <= profiles.keys(), 'wrong employee history')
        for counts in people.values():
            require(isinstance(counts,dict) and counts.keys()=={'passed','failed'}
                    and all(type(n) is int and n>=0 for n in counts.values())
                    and sum(counts.values())>0, 'invalid review counts')


class Ranking:
    """Choose among skill-eligible profiles without changing the underlying skill rules."""
    def __init__(self, policy, team, profiles, basis):
        _validate(policy, team, profiles, basis)
        self.policy, self.team, self.profiles, self.basis = policy, team, profiles, basis
        self.settings = policy['settings']
        self.rows = {}

    def assess(self, task, choices):
        row = self.basis[task]
        module = row['module']
        complex_task = (row['risk']=='elevated' or row['internal_contracts'] > 1
                        or bool(row['handoffs']) or module in self.team.get('novel', [])
                        or module in self.team.get('uncertainties', {}))
        coding = module in self.settings.get('isolated_functions', [])
        candidates = {}
        for person in sorted(self.profiles):
            profile = self.profiles[person]
            reasons = []
            if self.team['roster'][person] == 'unavailable':
                reasons.append('INDUCTION_REQUIRED')
            elif person not in choices:
                reasons.append('SKILL_GAP')
            if person in self.settings.get('unavailable', []):
                reasons.append('UNAVAILABLE')
            if profile['kind'] not in ('ollama','custom'):
                reasons.append('HOSTED_DISABLED')
            if self.team['roster'][person] == 'specialist' and not self.team.get('brief'):
                reasons.append('BRIEF_REQUIRED')
            pin = self.settings.get('configuration', {}).get(person)
            matches = [r for r in self.policy['history'] if coding and r['task']=='python-functions'
                       and r['profile']==profile['fingerprint'] and r['provider']==profile['kind']
                       and r['model']==profile['model'] and (pin is None or pin==r['configuration'])]
            if any(r['verdict']=='HOLD' for r in matches):
                reasons.append('BENCHMARK_HOLD')
            evidence = matches if pin is not None else []
            stats = self.policy['performance'].get(module, {}).get(person, dict(passed=0,failed=0))
            candidates[person] = dict(excluded=reasons, reviews=stats,
                benchmark=dict(solved=sum(r['solved'] for r in evidence),
                               planned=sum(r['planned'] for r in evidence),
                               records=sorted(r['record'] for r in evidence)),
                estimated_micro_usd=self.settings.get('estimated_micro_usd', {}).get(person))
        self.rows[task] = dict(module=module, complexity='complex' if complex_task else 'standard',
                               isolated_function=coding, candidates=candidates)
        return {p:v for p,v in choices.items() if not candidates[p]['excluded']}

    def order(self, task, choices, capacity):
        study = self.rows[task]
        def rank(person):
            c = study['candidates'][person]
            fixture, _, missing, specialist, load, _ = choices[person]
            counts = c['reviews']
            # Neutral cold start. A blocked or ungraded job is never a failed review.
            prior = Fraction(1 + counts['passed'], 2 + sum(counts.values()))
            b = c['benchmark']
            measured = Fraction(b['solved'], b['planned']) if b['planned'] else Fraction(0)
            fit = capacity['comparisons'][person] if capacity else {}
            c.update(missing_skills=missing, prior_assignments=load,
                     capacity=fit.get('signal',fit.get('status','NO_FORECAST')))
            forecast = fit.get('forecast_ms')
            burden = (load, fit.get('status')=='CAUTION')
            quality = (-prior, -measured)
            order = quality + burden if study['complexity']=='complex' else burden + quality
            return (fixture, missing, *order, specialist, c['estimated_micro_usd'] or 0,
                    fit.get('output_limit',0), forecast is None, forecast or 0, person)
        ordered = sorted(choices, key=rank)
        study['preference'] = ordered
        if capacity and ordered:
            capacity.update(profile=ordered[0], alternatives=ordered[1:])
        return ordered

    def report(self, assignments, assessments):
        costs = []
        for task, study in self.rows.items():
            selected = assignments.get(task,{}).get('profile')
            eligible = study['preference']
            study.update(selected=selected, budget_adjusted=bool(selected and selected != eligible[0]),
                         alternatives=assessments[task]['alternatives'] if task in assessments else eligible[1:])
            if selected:
                costs.append(study['candidates'][selected]['estimated_micro_usd'])
        total = sum(costs) if len(costs)==len(self.rows) and None not in costs else None
        disabled = sorted({p for p,row in self.profiles.items()
                           if row['kind'] not in ('ollama','custom')
                           or p in self.settings.get('unavailable', [])})
        return dict(policy_id=self.policy['seal'], performance_id=digest(self.policy['performance']),
                    unavailable=disabled, transport_check='REQUIRED_AT_PICKUP',
                    tasks=self.rows, estimated_micro_usd=total, approval_required=True,
                    hosted_enabled=False, automatic_retries=0)


def check_transport(config):
    """The workforce stores fingerprints only. Check the real endpoint before pickup."""
    from . import providers
    url = providers._settings(config)
    if config['kind'] == 'custom':
        require(url is None and 'key_env' not in config,
                'expected a trusted offline fixture without endpoint or credentials')
    else:
        require(config['kind']=='ollama' and url.hostname in ('127.0.0.1', '::1')
                and url.path=='/api/chat' and 'key_env' not in config,
                'delegation requires a local Ollama chat endpoint without credentials')


def main(argv=None):
    from .dialogue import read
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('workforce',type=Path)
    cli.add_argument('project')
    cli.add_argument('design',type=Path)
    cli.add_argument('--registry',type=Path)
    cli.add_argument('--settings',type=Path)
    args = cli.parse_args(argv)
    try:
        with workforce.connection(args.workforce) as db:
            out = prepare(db,args.project,read(args.design),registry=args.registry,
                          settings=read(args.settings) if args.settings else None)
        print(json.dumps(out,indent=2,allow_nan=False))
    except (OSError, ValueError, KeyError, AttributeError, TypeError, sqlite3.Error, RecursionError) as e:
        cli.error('cannot prepare assignment. '+str(e))


if __name__=='__main__':
    main()
