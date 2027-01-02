"""Operator-run comparison of solo work, two partitions and cross-reviewed solutions."""
from hashlib import sha256
import json
from pathlib import Path
import re

from . import arena_compose as compose, fault_trace
from .engineering import MAX_BYTES, digest, require, unique_object
from .repair_cycle import _actor
from .repair_team import _check, _pin, _read

SLOTS = 'ABCD'
ROLES = {'solo': ('author', 'revision'), 'baseline': ('left','right'),
         'swarm': ('planner','one','two'), 'arena': ('x','y','judge1','judge2')}
STAGES = tuple(s for stages in ROLES.values() for s in stages)
PARENTS = {'revision': ('author',), 'one': ('planner',), 'two': ('planner',),
           'judge1': ('x','y'), 'judge2': ('y','x')}
FILES = {'brief':'public/brief.md', 'public':'public/test_public.py',
         'hidden':'private/test_hidden.py', 'join':'private/test_join.py',
         'reference':'private/reference.py'}
RULES = 'arena-1'


def _sha(text):
    return sha256(text.encode()).hexdigest()


def _label(value):
    return type(value) is str and re.fullmatch('[a-z][a-z0-9_-]{0,47}', value)


def _groups(groups):
    require(type(groups) is list and len(groups) == 2 and
            all(type(g) is str and len(g)==2 for g in groups) and
            sorted(''.join(groups)) == list(SLOTS), 'assign each slot exactly once')
    return groups


def _files(root, name):
    require(_label(name), 'invalid project')
    path = Path(root)/name
    require(not any(p.is_symlink() for p in (Path(root), path, path/'public', path/'private')),
            'linked project directory')
    return {key:_read(path, filename) for key,filename in FILES.items()}


def _public_counts(outcomes):
    counts = {k:[0,0] for k in SLOTS}
    for name, ok in outcomes.items():
        slot = name.split('.')[-2]
        require(slot in counts, 'public test classes must correspond to A through D')
        counts[slot][0] += int(ok)
        counts[slot][1] += 1
    require(all(n for _,n in counts.values()), 'each function needs public coverage')
    return counts


def _controls(files, names):
    original = compose.parts(files['reference'], names)
    reference = compose.combine(original)
    broken = '\n'.join(f'def {n}(*args, **kwargs): return None' for n in names)
    checks = {}
    for kind in ('public','hidden','join'):
        good = fault_trace.trace_solution(reference, files[kind])
        bad = fault_trace.trace_solution(broken, files[kind])
        require(good.keys() == bad.keys() and good and all(good.values()) and not all(bad.values()),
                'suite needs a passing reference and a failing negative control')
        if kind == 'public':
            _public_counts(good)
        checks[kind] = bad
    # An all-broken reference alone cannot detect a suite testing just one helper.
    for slot, name in zip(SLOTS, names, strict=True):
        mutation = dict(original, **{slot:f'def {name}(*args, **kwargs): return None'})
        probe = fault_trace.trace_solution(compose.combine(mutation), files['join'])
        require(probe.keys()==checks['join'].keys() and not all(probe.values()),
                'integration check ignored a required function')
    return checks


def _register(plan, inputs):
    require(type(plan) is dict and type(plan['cases']) is list and
            2 <= len(plan['cases']) <= 16, 'need 2 to 16 projects')
    require(plan['baseline'] in ('human','fixed'), 'label the baseline honestly')
    require(_label(plan['campaign']), 'invalid campaign')
    for key, limit in [('max_ms',86400000), ('max_bytes',MAX_BYTES)]:
        require(type(plan[key]) is int and 0 < plan[key] <= limit, 'invalid total limit')
    rows = {}
    for case in plan['cases']:
        name = case['case']
        require(_label(name) and name not in rows and _label(case['cohort']), 'bad case or cohort')
        names = case['names']
        require(type(names) is list and len(names)==4 and all(_label(n) and n.isidentifier()
                for n in names) and len(set(names)) == 4, 'need four distinct function names')
        files = inputs(name)
        row = dict(names=names, cohort=case['cohort'], split=_groups(case['split']),
                   hashes={k:_sha(v) for k,v in files.items()})
        require(len({row['hashes'][k] for k in ('public','hidden','join')})==3,
                'keep public, private and integration suites separate')
        rows[name] = dict(row, controls=_controls(files, names))
    require(len({r['cohort'] for r in rows.values()})>=2, 'need two cohorts')
    for key in FILES:
        require(len({r['hashes'][key] for r in rows.values()}) == len(rows), 'duplicated material')
    return _pin(dict(protocol=RULES, plan=digest(plan), cases=rows, campaign=plan['campaign'],
                     max_ms=plan['max_ms'], max_bytes=plan['max_bytes'], baseline=plan['baseline']),
                'study_id')


def freeze(root, plan, *, trusted):
    require(trusted is True, 'explicit trust required')
    return _register(plan, lambda name: _files(root, name))


def _verified(root, reg, name):
    require(reg['protocol']==RULES and name in reg['cases'], 'wrong protocol or case')
    files = _files(root,name)
    require({k:_sha(v) for k,v in files.items()} == reg['cases'][name]['hashes'],
            'project changed after registration')
    return files


def _json(body):
    value = json.loads(body, object_pairs_hook=unique_object)
    require(type(value) is dict, 'need a JSON object')
    return value


def _reason(reason):
    require(type(reason) is str and reason.isprintable() and reason.strip() and len(reason)<=600,
            'need bounded single-line reasons')


def _split(body):
    value = _json(body)
    require(value.keys()=={'groups','why'}, 'expected groups and why')
    _reason(value['why'])
    return _groups(value['groups'])


def _vote(body, order):
    ballot = _json(body)
    require(ballot.keys()==set(SLOTS), 'judge all four functions')
    votes = {}
    for slot,item in ballot.items():
        require(type(item) is dict and item.keys()=={'pick','why'} and
                item['pick'] in ('first','second','tie'), 'invalid decision')
        _reason(item['why'])
        votes[slot] = {'first':order[0], 'second':order[1], 'tie':'tie'}[item['pick']]
    return votes


def _packet(files, reg, name, stage, entries):
    require(stage in STAGES, 'unknown role')
    require(not any('status' in entries[k] for k in PARENTS.get(stage,())),
            'cannot use rejected parent')
    row = reg['cases'][name]
    task = dict(study=reg['study_id'], case=name, role=stage, names=row['names'],
                brief=files['brief'], public=files['public'], max_ms=reg['max_ms'],
                max_bytes=reg['max_bytes'])
    if stage in ('judge1','judge2'):
        drafts = [entries[k] for k in PARENTS[stage]]
        task.update(first=drafts[0]['body'], second=drafts[1]['body'],
                    criteria=['contract compliance','boundary behavior','integration','simplicity'])
    elif stage == 'revision':
        task['draft'] = entries['author']['body']
        task['slots'] = SLOTS
    elif stage in ('one','two'):
        task['slots'] = _split(entries['planner']['body'])[stage=='two']
    elif stage in ('left','right'):
        task['slots'] = row['split'][stage=='right']
    elif stage != 'planner':
        task['slots'] = SLOTS
    task['parents'] = [entries[k]['receipt_id'] for k in PARENTS.get(stage,())]
    return _pin(task, 'packet_id')


def receipt(task, body, *, expected, worker, start_ns, end_ns):
    _check(task,'packet_id',expected)
    _actor(worker)
    require(type(start_ns) is int and type(end_ns) is int and 0 < start_ns < end_ns < 2**63,
            'invalid interval')
    require(type(body) is str and body.strip() and len(body.encode()) <= MAX_BYTES, 'bad submission')
    stage = task['role']
    require(stage in STAGES, 'unknown role')
    result = dict(packet=expected, worker=worker, start_ns=start_ns, end_ns=end_ns, body=body)
    # Preserve the first bytes, including rejected syntax, before any correction.
    try:
        if stage == 'planner':
            _split(body)
        elif stage in ('judge1','judge2'):
            _vote(body, PARENTS[stage])
        else:
            compose.parts(body, task['names'], task['slots'])
    except (ValueError, RecursionError):
        result.update(status='HOLD', reason='invalid_submission')
    return _pin(result, 'receipt_id')


def _validate(task, entry):
    meta = {k:entry[k] for k in ('worker','start_ns','end_ns')}
    reconstructed = receipt(task, entry['body'], expected=task['packet_id'], **meta)
    require(entry == reconstructed, 'submission does not match issued task')


def issue(root, reg, name, stage, *, expected, parents):
    """Supply only the necessary parent receipts, pinned by the operator."""
    _check(reg,'study_id',expected)
    files = _verified(root, reg, name)
    require(type(parents) is dict and parents.keys()==set(PARENTS.get(stage,())), 'wrong parents')
    for key,entry in parents.items():
        _validate(_packet(files,reg,name,key,{}),entry)
    return _packet(files,reg,name,stage,parents)


def _lineage(files, reg, name, entries, seen):
    require(type(entries) is dict and entries.keys()==set(STAGES), 'missing or extra stage')
    for stage in STAGES:
        entry = entries[stage]
        _validate(_packet(files,reg,name,stage,entries), entry)
        who = _actor(entry['worker'])
        if stage == 'revision':
            require(who == _actor(entries['author']['worker']), 'solo review needs original author')
        else:
            require(who not in seen, 'worker reused')
            seen.add(who)
        for parent in PARENTS.get(stage,()):
            require(entries[parent]['end_ns'] <= entry['start_ns'], 'stage predates required work')


def _charge(entries, stages, reg):
    size = sum(len(entries[k]['body'].encode()) for k in stages)
    spent = sum((entries[k]['end_ns']-entries[k]['start_ns']+999999)//1000000 for k in stages)
    elapsed = max(entries[k]['end_ns'] for k in stages)-min(entries[k]['start_ns'] for k in stages)
    return dict(bytes=size, worker_ms=spent, span_ms=(elapsed+999999)//1000000,
                over=size>reg['max_bytes'] or spent>reg['max_ms'])


def _assemble(reg, name, files, entries, observed):
    row = reg['cases'][name]
    split = _split(entries['planner']['body'])
    rejected = {arm:[s for s in stages if 'status' in entries[s]]
                for arm,stages in ROLES.items() if any('status' in entries[s] for s in stages)}
    parts = {}
    for k in ('author','revision','x','y','one','two','left','right'):
        if 'status' not in entries[k]:
            assignment = _packet(files,reg,name,k,entries)['slots']
            parts[k] = compose.parts(entries[k]['body'], row['names'], assignment)
    initial = {k:compose.combine(parts[k]) for k in ('author','x','y')}
    public, public_trace = {}, {}
    for k in ('x','y'):
        outcomes = fault_trace.trace_solution(initial[k],files['public'])
        require(outcomes.keys()==row['controls']['public'].keys(), 'public inventory changed')
        require(observed.setdefault(initial[k],outcomes)==outcomes, 'identical proposal drift')
        public[k] = _public_counts(outcomes)
        public_trace[k] = digest(outcomes)
    sources, origins, votes, choice = {}, {}, [], None
    if 'arena' not in rejected:
        votes = [_vote(entries[k]['body'], PARENTS[k]) for k in ('judge1','judge2')]
        choice = compose.choose(public,votes)
        selected = {k:parts[owner][k] for k,owner in choice['owners'].items()}
        sources['arena'] = compose.combine(selected)
        origins = {s:dict(owner=owner, body_sha256=_sha(selected[s]),
                          receipt=entries[owner]['receipt_id']) for s,owner in choice['owners'].items()}
    if 'solo' not in rejected:
        sources['solo'] = compose.combine(parts['revision'])
    for arm in ('swarm','baseline'):
        if arm not in rejected:
            first,second = ROLES[arm][-2:]
            sources[arm] = compose.combine({**parts[first], **parts[second]})
    costs = {arm:_charge(entries, stages, reg) for arm,stages in ROLES.items()}
    return dict(split=split, baseline=row['split'], votes=votes, public=public, choice=choice,
                public_trace=public_trace, origins=origins, costs=costs, sources=sources, initial=initial, rejected=rejected)


def _validate_all(root, reg, submissions, study_id, evidence_id):
    _check(reg, 'study_id', study_id)
    require(type(submissions) is dict and submissions.keys()==reg['cases'].keys()
            and digest(submissions)==evidence_id, 'expected all sealed cases')
    inputs, seen = {}, set()
    for name, entries in submissions.items():
        files = inputs[name] = _verified(root, reg, name)
        _lineage(files,reg,name,entries,seen)
    return inputs


def _select(inputs, reg, submissions, evidence_id, observations):
    rows = {n:_assemble(reg,n,inputs[n],submissions[n],observations.setdefault(n,{})) for n in reg['cases']}
    status = 'HOLD' if any(row['rejected'] for row in rows.values()) else 'SELECTED'
    return _pin(dict(study=reg['study_id'], evidence=evidence_id, cases=rows,
                     status=status),'selection_id')


def select(root, reg, submissions, *, study_id, evidence_id, trusted):
    """Run only public tests. Inspect and pin the full selection before grading."""
    require(trusted is True, 'explicit trust required')
    inputs = _validate_all(root,reg,submissions,study_id,evidence_id)
    return _select(inputs,reg,submissions,evidence_id,{})


def _test(source, files, controls):
    outcomes = {}
    for kind, expected in controls.items():
        observed = fault_trace.trace_solution(source, files[kind])
        require(observed.keys()==expected.keys(), 'test inventory changed')
        outcomes[kind] = observed
    return outcomes


def _case_results(row, selected, files, observed):
    # Replay each distinct artifact once per project. Each trace already runs twice.
    cache = {}
    def evaluate(source):
        if source not in cache:
            cache[source] = _test(source, files, row['controls'])
        return cache[source]
    raw = {k:evaluate(v) for k,v in {**selected['initial'], **selected['sources']}.items()}
    for k in ('x','y'):
        require(raw[k]['public']==observed[selected['initial'][k]], 'public result changed')
    scores = {}
    for key,suites in raw.items():
        totals = {kind:sum(observed.values()) for kind,observed in suites.items()}
        clean = all(all(o.values()) for o in suites.values())
        scores[key] = dict(passed=totals, clean=clean)
        if key in ROLES:
            cost = selected['costs'][key]
            scores[key].update(cost=cost, solved=clean and not cost['over'])
    for arm,rejected in selected['rejected'].items():
        scores[arm] = dict(rejected=rejected, cost=selected['costs'][arm], solved=False)
    return dict(cohort=row['cohort'], tests={k:len(v) for k,v in row['controls'].items()},
                marks=scores, outcomes_sha256=digest(raw), choice=selected['choice'],
                split=selected['split'], baseline=selected['baseline'])


def _compare(cases, arm, other):
    def group(items):
        results = [(r['marks'][arm]['solved'],r['marks'][other]['solved']) for r in items]
        return dict(wins=sum(x>y for x,y in results), losses=sum(x<y for x,y in results),
                    ties=sum(x==y for x,y in results))
    cohorts = {key:group([r for r in cases if r['cohort']==key])
               for key in sorted({r['cohort'] for r in cases})}
    return dict(**group(cases), cohorts=cohorts,
                leads_each=all(r['wins']>r['losses'] for r in cohorts.values()))


def score(root, plan, reg, submissions, *, study_id, evidence_id, selection_id, trusted):
    """Require a retained selection and all entrants, even those that lost."""
    require(trusted is True and digest(plan)==reg['plan'], 'review code and retain the original plan')
    inputs = _validate_all(root,reg,submissions,study_id,evidence_id)
    observations = {}
    chosen = _select(inputs,reg,submissions,evidence_id,observations)
    _check(chosen,'selection_id',selection_id)
    require(_register(plan, inputs.__getitem__)==reg, 'positive or negative control drift')
    rows = {k:_case_results(reg['cases'][k],selected,inputs[k],observations[k])
            for k,selected in chosen['cases'].items()}
    if chosen['status'] == 'HOLD':
        return _pin(dict(status='HOLD', study=study_id, evidence=evidence_id,
                         selection=selection_id, baseline=reg['baseline'], cases=rows,
                         ranked=False, provider_calls=0, scope='Rejected work. Diagnostics only.'),
                    'report_id')
    totals = {}
    for arm in ROLES:
        arms = [r['marks'][arm] for r in rows.values()]
        totals[arm] = dict(solved=sum(r['solved'] for r in arms),
                           **{k:sum(r['cost'][k] for r in arms) for k in ('over','worker_ms','bytes')})
    pairs = {arm+'_vs_solo':_compare(list(rows.values()), arm,'solo')
             for arm in ('baseline','swarm','arena')}
    pairs['swarm_vs_baseline'] = _compare(list(rows.values()), 'swarm','baseline')
    return _pin(dict(status='SCORED', ranked=True, study=study_id, evidence=evidence_id, selection=selection_id,
                     baseline=reg['baseline'], cases=rows, totals=totals, pairs=pairs, provider_calls=0,
                     scope='Offline exercises. Operator identities and times. No token, cost or release claim.'),
                'report_id')
