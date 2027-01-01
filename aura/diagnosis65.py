"""Treat a diagnosis as data in an ordinary verified workforce handoff."""
import json
import re

from .engineering import digest, require, unique_object

NAME = 'diagnosis.py'
PREFIX = 'DIAGNOSIS = '


def parse(source):
    """Accept one typed JSON record, never import or execute a worker's diagnosis."""
    require(type(source) is str and 0 < len(source) <= 2048, 'invalid diagnosis size')
    line = source.removesuffix('\n')
    require(line.startswith(PREFIX) and line.isascii() and line.isprintable()
            and line[len(PREFIX):].startswith('{') and line.endswith('}'),
            'expected a single DIAGNOSIS assignment')
    try:
        data = json.loads(line[len(PREFIX):], object_pairs_hook=unique_object)
    except RecursionError as exc:
        raise ValueError('invalid diagnosis nesting') from exc
    require(type(data) is dict and set(data) == {'block','cause','local','expected','probe'}
            and type(data['cause']) is str and data['cause'] in ('A','B','C','D')
            and all(type(data[k]) is int and 0 <= data[k] < 2**63
                    for k in ('block','local','expected','probe')), 'wrong diagnosis fields')
    return data


def validate(source, commitment):
    data = parse(source)
    require(digest(data) == commitment, 'unverified diagnosis')
    return data


def contract(final):
    """Opt in inside the approved private integration case, outside the public brief."""
    from .mission57 import MARKER
    text = final.get('test_integrated.py', '')
    if not text.startswith(MARKER):
        return None
    case = json.loads(text.splitlines()[0][len(MARKER):], object_pairs_hook=unique_object)
    if 'diagnosis' not in case:
        return None
    key = case['diagnosis']
    require(type(key) is str and re.fullmatch('[0-9a-f]{64}', key),
            'invalid private diagnosis commitment')
    return case


def check_plan(plan):
    case = contract(plan['final'])
    if case is None:
        return
    jobs = plan['jobs']
    names = [p['name'] + '.py' for p in case['parts']]
    owner = {filename: k for k, job in jobs.items() for filename in job['files']}
    require(len(names) == 3 and len(set(names + [NAME])) == 4
            and len(jobs) == 4 and set(owner) == set(names + [NAME]),
            'expected two helpers, a diagnosis and a repair')
    dependencies = {owner[n] for n in names[:2]}
    diagnosis, target = owner[NAME], owner[names[-1]]
    require(all(not jobs[k]['needs'] for k in dependencies)
            and set(jobs[diagnosis]['needs']) == dependencies
            and set(jobs[target]['needs']) == dependencies | {diagnosis},
            'repair requires the verified diagnosis and both helpers')
    policy = plan.get('scope', {}).get('recommendation', {})
    routes = policy.get('routing', {}).get('assignments', {})
    require(policy.get('management', {}).get('verified_source') is True
            and 'delegation' in policy and set(routes) == set(jobs),
            'diagnosis requires verified workforce handoffs')
    mode = plan['scope']['agreement']['source']
    kind = {'demo_replay':'custom', 'operator':'ollama'}.get(mode)
    require(kind and all(route['kind'] == kind for route in routes.values()),
            'expected local Ollama or an isolated rehearsal')


def check_delivery(plan, proof, sources):
    """Use the checked bytes again at pickup and during independent replay."""
    case = contract(plan['final'])
    if case is None:
        return
    name = proof['consumer']
    if NAME in plan['jobs'][name]['files']:
        return
    diagnosis = [files[NAME] for files in sources.values() if NAME in files]
    require(len(diagnosis) == 1, 'missing diagnosis handoff')
    validate(diagnosis[0], case['diagnosis'])


def check_data(plan, proposal, *, verify=False):
    """Reject executable content before submission, and wrong evidence before release."""
    if NAME not in proposal['files']:
        return
    case = contract(plan['final'])
    if case is None:
        return
    source = proposal['files'][NAME]
    if verify:
        validate(source, case['diagnosis'])
    else:
        parse(source)
