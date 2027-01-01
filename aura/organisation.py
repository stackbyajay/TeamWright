"""Build a reporting tree from the current mission. Policies control workflow actions."""
from __future__ import annotations

from math import ceil
from .engineering import require


def assemble(jobs):
    """Create bounded subteams. Collapse intermediate levels on small assignments."""
    names = list(jobs)
    require(1 <= len(names) <= 12, 'expected 1..12 jobs')
    people, assignments = {}, {}

    def add(name, role, manager):
        require(name not in people, 'duplicate role instance')
        people[name] = dict(role=role, manager=manager)

    add('chief', 'coordinator', None)
    add('programme', 'programme-manager', 'chief')
    add('quality', 'verification-lead', 'chief')

    def partition(parent, keys, depth):
        if len(keys) <= 3:
            for key in keys:
                engineer = 'engineer-' + key
                add(engineer, 'engineer', parent)
                assignments[key] = dict(builder=engineer, manager=parent, reviewer='quality')
            return
        require(depth < 3, 'excessive team depth')
        width = ceil(len(keys)/3)
        for i in range(0, len(keys), width):
            group = f'{parent}-{i//width+1}'
            add(group,'domain-lead',parent)
            partition(group, keys[i:i+width], depth+1)

    if len(names) == 1:
        partition('chief',names,0)
    else:
        add('engineering','engineering-lead','chief')
        partition('engineering',names,1)
    return dict(people=people, assignments=assignments, integration_reviewer='quality')


def authorize(s, name, action, actor):
    org = s['plan'].get('organisation')
    if org is None:  # The low-level scheduler also supports a manual role-free run.
        return
    expected = (org['integration_reviewer'] if action == 'join'
                else org['assignments'][name][action])
    require(actor == expected, f'only {expected} can perform this assignment')


def reports(s, *, unverified=()):
    """Compute subtree progress from durable task state, never from a chat summary."""
    org = s['plan']['organisation']
    children = {name:[] for name in org['people']}
    for name, p in org['people'].items():
        if p['manager']:
            children[p['manager']].append(name)
    leaves = {a['builder']:key for key,a in org['assignments'].items()}
    rows = {}

    def walk(name):
        tasks = [leaves[name]] if name in leaves else []
        for child in children[name]:
            tasks.extend(walk(child))
        if tasks:
            rows[name] = dict(total=len(tasks), verified=sum(
                s['tasks'][k]['state']=='VERIFIED' and k not in unverified for k in tasks),
                blockers=[k for k in tasks if k in unverified or
                          (s.get('state')!='CANCELLED' and s['tasks'][k]['state']=='BLOCKED')])
        return tasks
    walk('chief')
    return rows
