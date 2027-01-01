"""One bounded local correction with public evidence and independent ownership.

The author supplies trusted public contracts. Candidate code remains data in
this process. The independent evaluator owns private acceptance after closure.
"""
import json

from . import comparison_grade, comparison_route as routing, diagnose58, evaluation57, human_eval
from . import session57, transport57
from .engineering import digest, require

ARMS = ('contract', 'diagnosed')
LIMITS = dict(input=3584, output=512, seconds=300, requests=1)


def validate(public, draft):
    require(type(public) is dict and set(public) == {'level','title','parts','public_checks'},
            'strictly public contracts only')
    require(all(type(public[k]) is str for k in ('level','title')) and
            type(public['parts']) is list and len(public['parts'])==3 and
            all(type(p) is dict and set(p)=={'name','skill','spec','needs'}
                for p in public['parts']), 'invalid public fields')
    owners = routing.route(public, 'dynamic')['assignments']
    require(type(draft) is dict and set(draft)==set(owners)
            and all(human_eval._valid(v) for v in draft.values()), 'need three bounded sources')
    rows = public['public_checks']
    require(type(rows) is dict and set(rows)==set(owners), 'public example keys differ')
    for name in owners:
        evaluation57._example(public, name)
    return owners


def _measure(public, sources):
    data = evaluation57.public_observations(public, sources)['observations']
    require(all(r['status']!='ERROR' for r in data.values()), 'public evaluation unavailable')
    names = [p['name'] for p in public['parts']]
    # A missing prerequisite is a consequence. Only its owner should get a task.
    target = next((n for n in names if data[n]['status']!='PASS'), names[-1])
    observation = diagnose58.inspect(public, sources, target)
    require(observation['status']!='ERROR', 'public diagnosis unavailable')
    if data[target]['status']=='PASS' and observation['status']=='PASS':
        return data, None, None
    # Additional dependency evidence can disqualify a numerically correct output.
    if observation['status']=='PASS':
        observation = dict(status=data[target]['status'],reason=data[target]['reason'])
    data[target] = dict(data[target],status=observation['status'],
                        reason=observation['reason'],passed=0)
    return data, target, observation


def _advice(evidence, needs):
    reason = evidence['reason']
    if reason in ('MISSING_HELPER_CALL','UNUSED_HELPER_RESULT'):
        return ('Call both '+', '.join(needs)+' by name. Use the returned values to compute '
                'the output. Avoid reimplementing a helper or ignoring its result.')
    if reason=='SHADOWED_HELPER':
        return ('Keep the supplied helper names unchanged. Use distinct local variable names '
                'for their results. Check empty inputs before calling nonempty helpers.')
    if reason=='WRONG_ANSWER':
        return 'Compare value, type and shape with the public example. Preserve order and boundary cases.'
    if reason=='RUNTIME_EXCEPTION':
        return 'Check the failing operation against its inputs. Handle empty inputs according to the contract.'
    return 'Rebuild from the public signature and example. Keep the required argument count.'


def _instruction(public, draft, task, owner, evidence, arm):
    part = next(p for p in public['parts'] if p['name']==task)
    helpers = {k:draft[k] for k in part['needs']}
    lines = [routing.BRIEFS[owner], 'Replace only '+task+'. Use one plain Python def, no imports.',
             part['spec'], 'Public example [arguments, expected] '+
             json.dumps(public['public_checks'][task][0],ensure_ascii=False)]
    if helpers:
        lines.extend(['Both helpers are already defined globals. Use both return values. '
                      'These are read-only sources that passed their public examples.',
                      json.dumps(helpers, ensure_ascii=False)])
    if arm=='diagnosed':
        lines.extend(['Observed on your earlier draft (public evidence only) '+
                      json.dumps(evidence,sort_keys=True,ensure_ascii=False),
                      _advice(evidence, part['needs'])])
    lines.append('Return ONLY a JSON object with the single key "'+task+
                 '" and the complete function definition as its string value.')
    return '\n'.join(lines), digest(helpers) if helpers else None


def correct(public, draft, ask, *, arm='diagnosed'):
    """Choose one failed component and preserve all others byte for byte.

    The caller provides one metered local request. A positive result is a
    proposal for independent grading. No code is dispatched for a passing job.
    """
    require(arm in ARMS, 'unknown correction policy')
    owners = validate(public, draft)
    before, target, evidence = _measure(public,draft)
    result = dict(first=dict(draft), final=dict(draft), before=before,
                  target=target, observation=evidence, policy=arm, accepted=False)
    if target is None:
        return dict(result,decision='ALREADY_PASSES')
    last = public['parts'][-1]['name']
    if (evidence['status']=='BLOCKED' or not comparison_grade._nonempty(
            public['public_checks'][last][0][1])):
        return dict(result,decision='NEEDS_PUBLIC_REVIEW')
    role = owners[target]
    prompt, dependency = _instruction(public, draft, target, role, evidence, arm)
    result.update(owner=role, dependency=dependency, prompt=digest(prompt))
    if transport57.reserve(prompt)>LIMITS['input']:
        return dict(result,decision='BUDGET_HELD')
    raw = ask(prompt, LIMITS['output'])
    answer = session57._decode(raw,[target])[target]
    if not human_eval._valid(answer):
        return dict(result,decision='INVALID_RESPONSE')
    one = diagnose58.fingerprint(draft[target])
    two = diagnose58.fingerprint(answer)
    result.update(previous_code=one, proposed_code=two, proposal=answer)
    if one==two:
        return dict(result,decision='REPEATED_DRAFT',repeated_evidence=True)
    updated = {**draft,target:answer}
    after, pending, observed = _measure(public,updated)
    result.update(after=after,next_observation=observed,
                  repeated_evidence=(pending==target and digest(observed)==digest(evidence)))
    if any(before[k]['status']=='PASS' and after[k]['status']!='PASS' for k in before):
        return dict(result,decision='PUBLIC_REGRESSION')
    if after[target]['status']!='PASS':
        return dict(result,decision='UNRESOLVED')
    if pending is not None:
        return dict(result,decision='OTHER_FAILURE')
    return dict(result,accepted=True,final=updated,decision='INDEPENDENT_REVIEW')
