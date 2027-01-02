"""Compare bounded ownership choices before any project, queue or provider exists."""
from graphlib import CycleError, TopologicalSorter
from itertools import combinations
import json

from .brief import parse_brief
from .design import design, preview
from .engineering import digest, require, unique_object
from .intake import read_answers


def _graph(brief):
    """Validate the whole interface, including paths within a future module."""
    rows = {r['produces']: r for r in brief['requirements']}
    external = set(brief['inputs'])
    edges = {name: set(r['reads']) - external for name, r in rows.items()}
    errors = []

    def issue(message, name=None):
        errors.append(dict(line=rows[name]['line'] if name else 0, message=message))

    if not 1 <= len(rows) <= 7:
        issue('Plan one to seven outputs at a time.')
    for name in sorted(external.intersection(rows)):
        issue('Input cannot also be an output: ' + name, name)
    for name, deps in edges.items():
        for missing in sorted(deps - rows.keys()):
            issue('Declare an input or supply a producer for ' + missing, name)
    for unused in sorted(external.difference(*(r['reads'] for r in rows.values()))):
        issue('Unused external input: ' + unused)
    for missing in sorted(set(brief['deliverables']) - rows.keys()):
        issue('Missing deliverable: ' + missing)
    if not errors:
        try:
            order = list(TopologicalSorter({n: sorted(deps) for n, deps in edges.items()}).static_order())
        except CycleError as exc:
            cycle = exc.args[1]
            issue('Cyclic dependency: ' + ' -> '.join(reversed(cycle)), cycle[0])
        else:
            used = set(brief['deliverables'])
            for name in reversed(order):
                if name in used:
                    used.update(edges[name])
                else:
                    issue('Output does not contribute to delivery: ' + name, name)
    return rows, edges, errors


def _splits(names, edges, elevated):
    """Each partition has exactly one group containing its smallest remaining name."""
    if not names:
        yield ()
        return
    first, *others = names
    eligible = [] if first in elevated else [n for n in others if n not in elevated]
    for count in range(3):
        for extra in combinations(eligible, count):
            group = (first, *extra)
            # A group of two or three is connected iff it has no isolated member.
            if count and any(not any(b in edges[a] or a in edges[b] for b in group)
                             for a in group):
                continue
            remaining = [n for n in others if n not in extra]
            for tail in _splits(remaining, edges, elevated):
                yield (group,) + tail


def _module(name):
    return 'unit_' + name if len(name) <= 59 else 'long_' + digest(name)[:59]


def _candidate(base, rows, edges, groups):
    owners = {n: _module(group[0]) for group in groups for n in group}
    deps = {owner: set() for owner in owners.values()}
    for name, inputs in edges.items():
        deps[owners[name]].update(owners[x] for x in inputs if owners[x] != owners[name])
    try:
        TopologicalSorter(deps).prepare()
    except CycleError:
        # Merging the endpoints of a path can create a two-way handoff.
        return None
    contracts = [dict(module=owners[name], produces=name, reads=sorted(rows[name]['reads']),
                      risk=rows[name]['risk'], check=rows[name]['check']) for name in sorted(rows)]
    spec = dict(base, contracts=contracts)
    rec = design(spec, allocate_reviews=False)['recommendation']
    selected = rec['selected']
    summary = dict(groups=[list(group) for group in groups], handoffs=sum(map(len, deps.values())),
                   calls=len(groups), feasible=not rec['blockers'], **selected)
    rank = (bool(rec['blockers']), selected['high'], selected['low'], summary['handoffs'],
            len(groups), selected['cap'], groups)
    return rank, summary, spec


def _choose(brief, rows, edges, cap, budget):
    base = {key: brief[key] for key in ('goal', 'outcome', 'constraints', 'inputs', 'deliverables')}
    base.update(questions={}, limits=dict(workers=cap, tokens_per_call=1024,
                                        total_output_tokens=12288, seconds_per_call=60))
    if budget is not None:
        base['deadline_minutes'] = budget
    elevated = {name for name, r in rows.items() if r['risk'] == 'elevated'}
    options, cyclic = [], 0
    for groups in _splits(sorted(rows), edges, elevated):
        candidate = _candidate(base, rows, edges, groups)
        if candidate is None:
            cyclic += 1
        else:
            options.append(candidate)
    options.sort(key=lambda item: item[0])
    _, best, spec = options[0]
    result = preview(spec)
    result['search'] = dict(
        evaluated=len(options), feasible=sum(item[1]['feasible'] for item in options),
        cyclic=cyclic, selected=best, alternatives=[o[1] for o in options[1:4]],
        separate=next(o[1] for o in options if o[1]['calls'] == len(rows)),
        ranking=['feasible', 'high', 'low', 'handoffs', 'calls', 'cap', 'groups'])
    if result['status'] != 'DRAFT':
        result['issues'] = [dict(line=0, message=b) for b in result['recommendation']['blockers']]
        return result
    result['design'] = spec
    rec = result['recommendation']
    tasks = {n: key for key, b in rec['basis'].items() for n in b['outputs']}
    result['trace'] = {
        n: dict(line=rows[n]['line'], task=tasks[n], module=rec['basis'][tasks[n]]['module'],
                check=rows[n]['check'], sources={i: tasks.get(i, 'external') for i in rows[n]['reads']},
                targets=rec['coverage']['contributes_to'][n]) for n in sorted(rows)}
    return result


def _revision(old, new):
    """Walk both graphs so removed dependencies and their former consumers stay visible."""
    def units(spec):
        return {c['produces']: (c['reads'], c['risk'], c['check']) for c in spec['contracts']}

    def ownership(spec):
        return {n: group for group in spec['search']['selected']['groups'] for n in group}

    before, after = old['design'], new['design']
    left, right = units(before), units(after)
    changed = {n for n in left.keys() | right.keys() if left.get(n) != right.get(n)}
    scope = [k for k in ('goal', 'outcome', 'constraints') if before[k] != after[k]]
    scope.extend(k for k in ('inputs', 'deliverables') if set(before[k]) != set(after[k]))
    owners, next_owners = ownership(old), ownership(new)
    reassigned = sorted(n for n in left.keys() & right.keys() if owners[n] != next_owners[n])
    affected = left.keys() | right.keys() if scope else changed.copy()
    for graph in (left, right):
        for n in TopologicalSorter({k: data[0] for k, data in graph.items()}).static_order():
            if n in graph and affected.intersection(graph[n][0]):
                affected.add(n)
    return dict(previous=old['plan_id'], changed=sorted(changed), affected=sorted(affected),
                reassigned=reassigned, scope=scope, limits_changed=any(
                    before.get(k) != after.get(k) for k in ('limits', 'deadline_minutes')),
                approval_carried=False)


def _build(source, answers, cap, budget):
    require(type(cap) is int and 1 <= cap <= 4, 'cap must be 1..4')
    require(budget is None or type(budget) is int and budget > 0, 'supply a positive budget')
    brief = parse_brief(source, answers)
    issues = brief['issues']
    pending = {k: v for k, v in brief['questions'].items() if k not in brief['answers']}
    result = dict(version=1, request=dict(source=source, answers=brief['answers'], cap=cap,
                                        budget=budget), dispatched=False, questions=pending, issues=issues)
    if not issues:
        rows, edges, errors = _graph(brief)
        issues.extend(errors)
    if issues:
        result.update(status='NEEDS_REVISION', next_action='Resolve the listed issues and resubmit the brief.')
    elif pending:
        result.update(status='NEEDS_INPUT', next_action='Choose one listed answer per open decision.')
    else:
        result.update(_choose(brief, rows, edges, cap, budget))
    return result


def plan(source, answers=None, *, cap=3, budget=None, previous=None):
    """Replay an optional prior draft. Its answers and approval never carry forward."""
    result = _build(source, answers, cap, budget)
    if previous is not None:
        require(isinstance(previous, dict) and previous.get('status') == 'DRAFT'
                and isinstance(previous.get('request'), dict)
                and previous['request'].keys() == {'source', 'answers', 'cap', 'budget'},
                'provide a previous requirements draft')
        saved = previous.copy()
        pin = saved.pop('plan_id', None)
        require(digest(saved) == pin, 'previous plan digest differs')
        # Only the immediately previous plan can be reconstructed from this file.
        # Older comparisons are historical annotations, never approval evidence.
        if 'revision' in saved:
            history = saved.pop('revision')
            require(isinstance(history, dict) and history.get('approval_carried') is False
                    and history.keys() == {'previous', 'changed', 'affected', 'reassigned',
                                           'scope', 'limits_changed', 'approval_carried'},
                    'invalid previous revision')
        require(digest(_build(**saved['request'])) == digest(saved), 'previous draft did not replay')
        if result['status'] == 'DRAFT':
            result['revision'] = _revision(previous, result)
        else:
            result['revision'] = dict(previous=pin, approval_carried=False, comparison='pending')
    result['plan_id'] = digest(result)
    return result


def _read(path, limit):
    require(path.is_file(), 'provide a regular file')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, 'planning input exceeds size limit')
    return data.decode('utf-8')


def command(args):
    require(all(value is None for value in (args.file, args.goal, args.profile, args.config,
                                             args.model, args.session)),
            'use --requirements alone with offline planning options')
    previous = None
    if args.previous is not None:
        previous = json.loads(_read(args.previous, 16 * 1024 * 1024), object_pairs_hook=unique_object)
        require(isinstance(previous, dict), 'provide a previous requirements draft')
    answers = read_answers(args.answer)
    require(all(item.partition('=')[2] == answers[item.partition('=')[0]] for item in args.answer),
            'use exact choice text without surrounding spaces')
    result = plan(_read(args.requirements, 256 * 1024), answers,
                  cap=3 if args.cap is None else args.cap, budget=args.budget, previous=previous)
    if args.write is not None and result['status'] == 'DRAFT':
        with args.write.open('x', encoding='utf-8') as out:
            json.dump(result['design'], out, indent=2)
            out.write('\n')
    return result
