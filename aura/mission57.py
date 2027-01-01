"""Optional independent dependency checks on a trusted, frozen integration suite."""
import json

from . import diagnosis65, evaluation57
from .engineering import digest, require, unique_object

MARKER = '# teamwright-evaluation57 '


def _inventory(case, files):
    names = [p['name'] for p in case['parts']]
    require(len(names) == len(set(names)) == 3 and set(names) == set(case['checks'])
            and all(len(rows) == 5 for rows in case['checks'].values()),
            'invalid component inventory')
    expected = {n+'.py' for n in names}
    if 'diagnosis' in case:
        require(diagnosis65.NAME not in expected, 'reserved diagnosis evidence name')
        expected.add(diagnosis65.NAME)
        diagnosis65.validate(files.get(diagnosis65.NAME), case['diagnosis'])
    require(set(files) == expected, 'case and submitted modules differ')
    return names


def evaluate(final, changes):
    """The private test owns the oracle. No candidate, role or provider selects it."""
    source = final.get('test_integrated.py', '')
    if not source.startswith(MARKER):
        return None
    case = json.loads(source.splitlines()[0][len(MARKER):], object_pairs_hook=unique_object)
    files = {n: code for group in changes.values() for n, code in group.items()}
    require(sum(map(len, changes.values())) == len(files), 'duplicate module owner')
    names = _inventory(case, files)
    sources = {n: files[n+'.py'] for n in names}
    result = evaluation57.grade(case, sources)
    if 'diagnosis' in case and set(names) == {'peak_pos', 'chunks', 'block_peaks'}:
        from . import usage64
        result['block_usage'] = usage64.check(sources)
        if result['block_usage']['status'] != 'PASS':
            result.update(status='BLOCKED', reason='BLOCK_DEPENDENCY_FAILED')
    if 'diagnosis' in case and set(names) == {'first_clip', 'periods', 'clip_positions'}:
        from . import clip_usage65
        result['period_usage'] = clip_usage65.check(sources)
        if result['period_usage']['status'] != 'PASS':
            result.update(status='BLOCKED', reason='PERIOD_DEPENDENCY_FAILED')
    public = evaluation57.public_observations(case, sources)['observations']
    if any(r['status']=='ERROR' for r in public.values()):
        result.update(status='ERROR', reason='PUBLIC_EVALUATOR_ERROR')
    elif any(r['status']!='PASS' for r in public.values()):
        result.update(status='BLOCKED', reason='PUBLIC_GATE_FAILED')
    return dict(contract=digest(case), candidate=digest(files), **result)


def enforce(result, final, changes):
    try:
        verdict = evaluate(final, changes)
    except (ValueError, KeyError, TypeError, IndexError, RecursionError):
        verdict = dict(status='ERROR', reason='INVALID_INTEGRATION_CONTRACT')
    if verdict is not None:
        result['evaluation57'] = verdict
        if verdict['status'] != 'PASS':
            result.update(status='BLOCKED', reason='independent component evaluation did not pass')


def replay(join, final, changes):
    if final.get('test_integrated.py', '').startswith(MARKER) or 'evaluation57' in join:
        verdict = evaluate(final, changes)
        require(verdict is not None and verdict['status']=='PASS'
                and digest(verdict) == digest(join.get('evaluation57')), 'component replay differs')


def check_saved(join, final, files):
    """Check internal consistency without running any candidate from a dashboard."""
    source = final.get('test_integrated.py','')
    if not source.startswith(MARKER):
        require('evaluation57' not in join, 'unexpected independent evaluation')
        return
    case = json.loads(source.splitlines()[0][len(MARKER):], object_pairs_hook=unique_object)
    _inventory(case, files)
    counts = {name:len(rows) for name,rows in case['checks'].items()}
    extra = {name:len(rows) for name,rows in case.get('boundary_checks',{}).items()}
    full = sum(counts.values())+sum(extra.values())
    verdict = join.get('evaluation57',{})
    require(verdict.get('status')=='PASS' and type(verdict.get('passed')) is int
            and type(verdict.get('total')) is int and verdict['passed']==verdict['total']==full
            and verdict.get('candidate')==digest(files) and verdict.get('contract')==digest(case),
            'independent evaluation incomplete')
    if 'diagnosis' in case and set(counts) == {'peak_pos', 'chunks', 'block_peaks'}:
        require(verdict.get('block_usage') == dict(status='PASS', reason='PER_BLOCK_DEPENDENCIES'),
                'missing helper-use verdict')
    if 'diagnosis' in case and set(counts) == {'first_clip', 'periods', 'clip_positions'}:
        require(verdict.get('period_usage') == dict(status='PASS', reason='PER_PERIOD_DEPENDENCIES'),
                'missing period dependency evidence')
    for group, items in [('parts',counts), ('boundary',extra)]:
        require(set(verdict[group])==set(items) and all(
            verdict[group][k]['status']=='PASS' and type(verdict[group][k]['passed']) is int
            and type(verdict[group][k]['total']) is int and
            verdict[group][k]['passed']==verdict[group][k]['total']==n for k,n in items.items()),
            'inconsistent independent checks')
