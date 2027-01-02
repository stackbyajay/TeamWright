"""Project employees survive model changes. Skills and induction belong to one binding."""
from contextlib import contextmanager, closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile

from .dialogue import read, timestamp
from .engineering import digest, require, unique_object
from . import routing

_FORMAT = 'teamwright-workforce-1'


def organisation(db):
    row = db.execute('SELECT format, org FROM company WHERE singleton=1').fetchone()
    require(row and row[0]==_FORMAT and routing._hex(row[1],32), 'unsupported workforce database')
    return row[1]


def _init(db):
    from . import accountability, knowledge, onboarding
    db.execute('CREATE TABLE company(singleton INTEGER PRIMARY KEY CHECK(singleton=1), '
               'format TEXT, org TEXT, seq INTEGER, head TEXT)')
    db.execute('INSERT INTO company VALUES(1,?,?,0,NULL)',(_FORMAT,secrets.token_hex(16)))
    db.execute('CREATE TABLE employees(seq INTEGER PRIMARY KEY, event TEXT NOT NULL, id TEXT UNIQUE)')
    db.execute('CREATE TABLE qualifications(id TEXT PRIMARY KEY, entry TEXT NOT NULL)')
    db.execute('CREATE TABLE credit_head(singleton INTEGER PRIMARY KEY CHECK(singleton=1), seal TEXT)')
    db.execute('INSERT INTO credit_head VALUES(1,?)',(digest([]),))
    for module in (knowledge, onboarding, accountability):
        module.init(db)


def create(path):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp)/'new.sqlite'
        with closing(sqlite3.connect(stage)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            _init(db)
            org = organisation(db)
        stage.chmod(0o600)
        os.link(stage,path)
    return dict(organisation=org, format=_FORMAT)


@contextmanager
def connection(path, *, write=False):
    require(path and Path(path).is_file(), 'select an existing workforce database')
    url = Path(path).resolve().as_uri() + ('?mode=rw' if write else '?mode=ro')
    with closing(sqlite3.connect(url,uri=True,timeout=10)) as db, db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        organisation(db)
        yield db


def _decode(value):
    return json.loads(value,object_pairs_hook=unique_object)


def _employee(value):
    require(routing._label(value) and value.casefold() not in
            {'quality','chief','engineering','programme','coordinator'}
            and not value.casefold().startswith(('engineering-', 'engineer-')),
            'choose an employee ID separate from coordinator and quality roles')


def _history(db):
    org = organisation(db)
    entries, last = [], {}
    previous = None
    for seq, body, key in db.execute('SELECT seq,event,id FROM employees ORDER BY seq'):
        data = _decode(body)
        employee, project = data['employee'],data['project_id']
        _employee(employee)
        old = last.get((project,employee.casefold()))
        require(routing._label(project) and data['organisation']==org
                and seq==len(entries)+1 and key==digest(data) and data['prior']==previous
                and data['epoch']==(old['epoch']+1 if old else 1)
                and (not old or old['employee']==employee)
                and data['previous']==(old['id'] if old else None)
                and type(data['active']) is bool and data['role'] in ('core','specialist')
                and (data['active'] or (old and old['active'] and data['handoff'])),
                'inconsistent employment history')
        routing._identity(data)
        routing._skills(data['trial_skills'],optional=True)
        entry = dict(data,id=key)
        entries.append(entry)
        last[project,employee.casefold()] = entry
        previous = key
    head = db.execute('SELECT seq,head FROM company WHERE singleton=1').fetchone()
    require(head==(len(entries),previous),'incomplete employment history')
    return entries


def binding(db,project_id,employee,epoch):
    require(type(epoch) is int and epoch>0, 'invalid generation')
    return next((r for r in _history(db) if (r['project_id'],r['employee'],r['epoch'])
                 ==(project_id,employee,epoch)),None)


def current(db,project_id,employee):
    return next((r for r in reversed(_history(db)) if (r['project_id'],r['employee'])
                 ==(project_id,employee)),None)


def _write(db,project_id,employee,profile,role,previous,*,handoff=None,transition=None):
    require(db.in_transaction and routing._label(project_id),'expected a project and transaction')
    _employee(employee)
    require(role in ('core','specialist') and isinstance(profile,dict)
            and profile.keys()=={'kind','model','trial_skills','fingerprint'},'expected an exact profile descriptor')
    routing._identity(profile)
    routing._skills(profile['trial_skills'],optional=True)
    events = _history(db)
    old = next((r for r in reversed(events) if r['project_id']==project_id
                and r['employee'].casefold()==employee.casefold()),None)
    require((not old and previous is None) or (old and old['employee']==employee and old['id']==previous),
            'employee changed or already exists, review the latest binding')
    if not handoff:
        others = {r['employee']:r for r in events if r['project_id']==project_id and r['employee']!=employee}
        require(not any(v['active'] and v['fingerprint']==profile['fingerprint'] for v in others.values()),
                'this exact profile already holds a position in the project')
    data = dict(organisation=organisation(db),project_id=project_id,employee=employee,role=role,
                previous=previous, epoch=old['epoch']+1 if old else 1, active=handoff is None,
                prior=events[-1]['id'] if events else None,handoff=handoff,at=timestamp(),**profile)
    if transition is not None:
        data['transition'] = transition
    key = digest(data)
    db.execute('INSERT INTO employees VALUES(?,?,?)',(len(events)+1,json.dumps(data),key))
    db.execute('UPDATE company SET seq=?,head=? WHERE singleton=1',(len(events)+1,key))
    return dict(data,id=key)


def enrol(db,project_id,employee,profile,*,role=None,previous=None):
    if role is None:
        role = (current(db,project_id,employee) or {}).get('role','core')
    return _write(db,project_id,employee,profile,role,previous)


def switch(db, project_id, employee, config, *, previous, handoff_id, trial_skills=()):
    """Bind a replacement to an exact, independently reviewed departure record."""
    from . import knowledge
    old = current(db,project_id,employee)
    require(old and old['active'] and old['id']==previous,'review the active binding first')
    require(isinstance(trial_skills,(list,tuple)),'supply trial skills as a list')
    profile = routing.describe(config,list(trial_skills))
    require(old['fingerprint']!=profile['fingerprint'],'replacement profile must change')
    notes = knowledge.snapshot(db,project_id)
    match = next((r for r in notes['public'] if r['id']==handoff_id),None)
    require(match and match['scope']==project_id and match['kind']=='handoff'
            and match['employee_id']==employee and match['epoch']==old['epoch'],
            'require the current reviewed handoff for this exact employee generation')
    transition = dict(source=old['id'],handoff_id=handoff_id,revision=notes['revision'],
                      generation=notes['generation'],reviewer=match['reviewer'])
    row = _write(db,project_id,employee,profile,old['role'],previous,transition=transition)
    return switch_receipt(row)


def switch_receipt(row):
    return dict(employee=row['employee'],project_id=row['project_id'],previous=row['previous'],id=row['id'],
                epoch=row['epoch'],role=row['role'],kind=row['kind'],model=row['model'],
                transition=row['transition'],onboarding='REQUIRED',transferred_qualifications=0)


def descriptor(entry):
    return {k:entry[k] for k in ('kind','model','fingerprint','trial_skills')}


def leave(db,project_id,employee,*,previous):
    from . import knowledge
    old = current(db,project_id,employee)
    require(old and old['active'] and old['id']==previous,'review the current active binding first')
    require(knowledge.handed_off(db,project_id,employee,old['epoch']),
            'publish a reviewed handoff for this binding before departure')
    handoff = next(r['id'] for r in knowledge.snapshot(db,project_id)['public']
                   if r['kind']=='handoff' and r['employee_id']==employee and r['epoch']==old['epoch'])
    return _write(db,project_id,employee,descriptor(old),old['role'],previous,handoff=handoff)


def _credit_head(db):
    return digest([key for key, in db.execute('SELECT id FROM qualifications ORDER BY id')])


def _credits(db,project_id,people):
    require(db.execute('SELECT seal FROM credit_head WHERE singleton=1').fetchone()==(_credit_head(db),),
            'incomplete qualification records')
    records = []
    for key, body in db.execute('SELECT id,entry FROM qualifications ORDER BY id'):
        row = _decode(body)
        require(digest(row)==key and row['organisation']==organisation(db),
                'qualification history changed')
        proof = row['record']
        routing._attestation(proof)
        member = people.get(proof['profile'])
        if row['project_id']==project_id and member and member['id']==row['binding']:
            require(member['fingerprint']==proof['fingerprint'], 'wrong model for this qualification')
            records.append(proof)
    return records


def certify(path,project,run,*,trusted=False):
    """Store only records from the independent replay, never model self-assessments."""
    approved = read(Path(run)/'requirements.json')['recommendation']['management']
    roster = approved['workforce']
    project_id = approved['project_id']
    with connection(path) as db:
        require(organisation(db)==roster['organisation'], 'wrong organisation')
    records = routing.qualify(project,run,trusted=trusted)
    with connection(path,write=True) as db:
        scope = read(Path(run)/'requirements.json')['recommendation']['management']
        require(scope==approved and organisation(db)==roster['organisation'],'qualification scope changed')
        _credits(db,project_id,{})
        for row in records:
            employee = row['profile']
            accepted = roster['employees'][employee]
            old = binding(db,project_id,employee,accepted['epoch'])
            require(old and old['active'] and old['id']==accepted['id']
                    and row['fingerprint']==old['fingerprint'], 'wrong employee generation')
            entry = dict(organisation=organisation(db),project_id=project_id,binding=old['id'],record=row)
            db.execute('INSERT OR IGNORE INTO qualifications VALUES (?,?)',(digest(entry),json.dumps(entry)))
        db.execute('UPDATE credit_head SET seal=? WHERE singleton=1',(_credit_head(db),))
    return dict(project_id=project_id,records=records)


def _active(db, project_id):
    require(routing._label(project_id),'invalid project')
    latest = {e['employee']:e for e in _history(db) if e['project_id']==project_id}
    return {k:v for k,v in latest.items() if v['active']}


def snapshot(db,project_id,employees=None):
    from . import knowledge,onboarding
    active = _active(db,project_id)
    names = sorted(active if employees is None else employees)
    require(names and len(set(names))==len(names) and all(k in active for k in names),
            'enrol the named employees before preparing a project')
    people = {name:active[name] for name in names}
    notes = knowledge.snapshot(db,project_id)
    knowledge.require_consistent(notes['public'])
    members = {k:dict(id=v['id'],epoch=v['epoch'],fingerprint=v['fingerprint'],role=v['role'],
                      proof=onboarding.ready(db,project_id,k)) for k,v in people.items()}
    return dict(organisation=organisation(db),project_id=project_id,revision=notes['revision'],
                public=notes['public'],employees=members)


def prepare(db,project_id,design,*,employees=None):
    """Create a portable, immutable public snapshot. Do not open a queue."""
    from copy import deepcopy
    spec = deepcopy(design)
    require(isinstance(spec,dict) and isinstance(spec.get('routing'),dict),
            'supply a routed task design')
    management = spec.get('management',{})
    require(management.get('project_id',project_id)==project_id,'cannot transfer another project design')
    require('workforce' not in management or (isinstance(management['workforce'],dict)
            and management['workforce'].get('organisation')==organisation(db)),
            'cannot transfer a prepared design between organisations')
    current_team = snapshot(db,project_id,employees)
    people = {k:current(db,project_id,k) for k in current_team['employees']}
    profiles = {k:descriptor(v) for k,v in people.items()}
    records = _credits(db,project_id,people)
    # Old routing records cannot follow a renamed or rebound employee.
    spec['routing'].update(profiles=profiles,records=records)
    if 'capacity' in spec:
        rows = spec['capacity']['profiles']
        spec['capacity']['profiles'] = {k:r for k,r in rows.items()
                if k in profiles and profiles[k]['fingerprint']==r['fingerprint']}
    management.update(project_id=project_id,workforce=current_team,
        roster={k:v['role'] if v['proof'] else 'unavailable' for k,v in current_team['employees'].items()},
        brief=[r['text'] for r in current_team['public']])
    spec['management'] = management
    current_team['needs'] = spec['routing']['needs']
    current_team['routing_id'] = digest(spec['routing'])
    current_team['seal'] = digest(current_team)
    return spec


def validate(team, rule):
    """Validate a frozen copy without relying on a live or unchanged database."""
    from . import knowledge
    record = team['workforce']
    require(isinstance(record,dict) and record.keys()=={
            'organisation','project_id','revision','public','employees','routing_id','needs','seal'}
            and routing._hex(record['organisation'],32)
            and record['project_id']==team['project_id']
            and record['revision']==digest(record['public'])
            and record['routing_id']==digest(rule) and record['needs']==rule['needs']
            and record['seal']==digest({k:v for k,v in record.items() if k!='seal'})
            and team['brief']==[row['text'] for row in record['public']]
            and all(row['scope'] in ('*',team['project_id']) for row in record['public']),
            'workforce snapshot changed')
    knowledge.require_consistent(record['public'])
    require(record['employees'].keys()==team['roster'].keys(), 'different employees')
    for k,row in record['employees'].items():
        require(row['fingerprint']==rule['profiles'][k]['fingerprint']
                and routing._hex(row['id']) and type(row['epoch']) is int and row['epoch']>0
                and (row['proof'] is None or routing._hex(row['proof']))
                and row['role'] in ('specialist','core')
                and team['roster'][k]==(row['role'] if row['proof'] else 'unavailable'),
                'employee roster or induction changed')


@contextmanager
def gate(scope, task=None):
    """Keep a consistent registry read through the decision to admit an assignment."""
    plan = (scope or {}).get('recommendation',{})
    team = plan.get('management',{})
    record = team.get('workforce')
    if record is None:
        yield
        return
    path = os.environ.get('AURA_WORKFORCE')
    project = team['project_id']
    names = list(record['employees']) if task is None else [team['assigned'][task]]
    require(path, 'set AURA_WORKFORCE to the local workforce database')
    with connection(path) as db:
        live = snapshot(db,project,names)
        require(all(record[field]==live[field] for field in ('organisation','revision','public','project_id'))
                and all(live['employees'][k]==record['employees'][k] for k in names),
                'workforce or reviewed knowledge changed, prepare a fresh plan and confirm it')
        if task is not None:
            name = names[0]
            require(live['employees'][name]['proof'],'complete induction before dispatch')
            credits = _credits(db,project,{name:current(db,project,name)})
            evidence = plan['routing']['assignments'][task]['evidence']
            require(set(evidence) <= {row['id'] for row in credits},
                    'missing skill evidence for this assignment')
        if task is None:
            if 'delegation' in plan:
                from .allocate import check_current
                check_current(db, plan)
            active = {k:current(db,project,k) for k in names}
            rule = read_rule(plan,active,_credits(db,project,active))
            require(digest(rule)==record['routing_id']==plan['routing']['rule_id'],
                    'skill record changed, prepare a fresh plan')
        yield


def read_rule(plan,active,records):
    rule = dict(profiles={k:descriptor(v) for k,v in active.items()}, records=records,
                needs=plan['management']['workforce']['needs'])
    if 'overrides' in plan['routing']:
        rule['overrides'] = plan['routing']['overrides']
    return rule


def backup(path,destination):
    """Copy one coherent SQLite snapshot, preserving organisation and event IDs."""
    target = Path(destination)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp)/'workforce.sqlite'
        with connection(path) as db, closing(sqlite3.connect(stage)) as copy:
            org = organisation(db)
            from . import onboarding, knowledge, accountability
            _history(db)
            knowledge._read(db)
            onboarding._events(db)
            list(accountability._history(db))
            _credits(db,None,{})
            db.backup(copy)
            require(copy.execute('PRAGMA integrity_check').fetchone()==('ok',)
                    and organisation(copy)==org, 'cannot verify database copy')
        stage.chmod(0o600)
        os.link(stage,target)
    return dict(organisation=org, copied=True)


def _command(args):
    from . import profiles,design
    op = args.workforce_op
    if op=='create':
        return create(args.db)
    if op=='backup':
        return backup(args.db,args.destination)
    if op=='certify':
        return certify(args.db,args.project,args.run,trusted=args.trusted_code)
    with connection(args.db,write=op in ('enrol','leave','switch')) as db:
        if op=='switch':
            _, config = profiles.selected(args.config,args.employee)
            return switch(db,args.project,args.employee,config,previous=args.previous,
                          handoff_id=args.handoff_id,trial_skills=args.trial_skill)
        if op=='enrol':
            _, config = profiles.selected(args.config,args.employee)
            profile = routing.describe(config,args.trial_skill)
            return enrol(db,args.project,args.employee,profile,role=args.role,previous=args.previous)
        if op=='leave':
            return leave(db,args.project,args.employee,previous=args.previous)
        if op=='history':
            return dict(organisation=organisation(db),project_id=args.project,
                        history=[e for e in _history(db) if e['project_id']==args.project])
        spec = prepare(db,args.project,read(args.design),employees=args.member)
        result = design.preview(spec)
        if args.write:
            with args.write.open('x',encoding='utf-8') as out:
                json.dump(spec,out,indent=2)
                out.write('\n')
        return result


def add_cli(sub):
    group = sub.add_parser('workforce',help='Manage stable project employees and prepare reviewed teams')
    ops = group.add_subparsers(dest='workforce_op',required=True)
    for op in ('create','enrol','switch','leave','history','prepare','certify','backup'):
        cmd = ops.add_parser(op)
        cmd.add_argument('db',type=Path)
        if op=='backup':
            cmd.add_argument('destination',type=Path)
        elif op not in ('create','certify'):
            cmd.add_argument('project')
        if op in ('enrol','leave','switch'):
            cmd.add_argument('employee')
            cmd.add_argument('--previous',required=op!='enrol')
        if op=='enrol':
            cmd.add_argument('--role',choices=('core','specialist'))
        if op=='switch':
            cmd.add_argument('--handoff-id',required=True)
        if op in ('enrol','switch'):
            cmd.add_argument('--config',required=True,type=Path)
            cmd.add_argument('--trial-skill',action='append',default=[])
        if op=='prepare':
            cmd.add_argument('design',type=Path)
            cmd.add_argument('--member',action='append')
            cmd.add_argument('--write',type=Path)
        if op=='certify':
            cmd.add_argument('project',type=Path)
            cmd.add_argument('run',type=Path)
            cmd.add_argument('--trusted-code',required=True,action='store_true')
        cmd.set_defaults(handler=_command)
