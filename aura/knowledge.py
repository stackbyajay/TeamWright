"""Reviewed organisation and project records. Callers own the SQLite transaction."""
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
from secrets import token_hex

from .dialogue import timestamp
from .engineering import digest, require, unique_object
from .intake import text as meaningful
from .routing import _hex, _label

KINDS = ('standard', 'architecture', 'decision', 'lesson', 'handoff')
LIMITS = {'public': 12, 'private': 48}


def init(db):
    """Create the journal once, without replacing a missing head on subsequent opens."""
    existing = list(db.execute("SELECT name FROM sqlite_master WHERE type='table' "
                               "AND name IN ('knowledge_events','knowledge_head')"))
    if existing:
        require(len(existing) == 2, 'incomplete knowledge journal')
        return
    db.execute('CREATE TABLE knowledge_events (seq INTEGER PRIMARY KEY, body TEXT NOT NULL, '
               'seal TEXT UNIQUE NOT NULL)')
    db.execute('CREATE TABLE knowledge_head (singleton INTEGER PRIMARY KEY CHECK(singleton=1), '
               'seq INTEGER NOT NULL, seal TEXT)')
    db.execute('INSERT INTO knowledge_head VALUES(1,0,NULL)')


def _line(value):
    return (meaningful(value) and len(value) <= 512
            and value.isprintable() and value == value.strip())


def _proposal(row):
    require(row.keys() == {'id','scope','key','kind','text','author','source','prior',
                           'visibility','employee_id','epoch'} and _hex(row['id'])
            and (row['scope']=='*' or _label(row['scope'])) and _label(row['key'])
            and _label(row['author']) and row['kind'] in KINDS and row['visibility'] in LIMITS
            and _line(row['text']) and _line(row['source'])
            and (row['prior'] is None or _hex(row['prior'])), 'invalid knowledge proposal')
    if row['kind']=='handoff':
        require(row['scope']!='*' and row['visibility']=='public'
                and row['employee_id']==row['author'] and type(row['epoch']) is int
                and row['epoch']>0, 'handoff needs the outgoing employee, active epoch and public project')
    else:
        require(row['employee_id'] is None and row['epoch'] is None,
                'employee and epoch are reserved for handoffs')


def _organisation(db):
    from .workforce import organisation
    return organisation(db)


def _member(db, project_id, employee_id):
    from .workforce import current
    return current(db, project_id, employee_id)


def _active(db, row):
    # Historical records survive employee departure. Only new submissions and
    # approvals must match the employee who holds that position right now.
    if row['kind']=='handoff':
        member = _member(db, row['scope'], row['employee_id'])
        require(member and member['active'] and member['epoch']==row['epoch'],
                'handoff must match the active employee and epoch')


@dataclass
class _Journal:
    organisation: str
    seq: int = 0
    seal: str | None = None
    proposals: dict = field(default_factory=dict)
    current: dict = field(default_factory=dict)
    retired: set = field(default_factory=set)
    events: list = field(default_factory=list)

    def apply(self, event):
        action, data = event['action'], event['data']
        require(event.keys()=={'action','at','data'} and _line(event['at'])
                and isinstance(data,dict) and _hex(data.get('id')), 'invalid knowledge event')
        uid = data['id']
        if action=='propose':
            _proposal(data)
            key = data['scope'], data['key']
            prior = self.current.get(key)
            require(uid not in self.proposals and key not in self.retired and data['prior']==prior,
                    'retired key or stale knowledge predecessor')
            if prior:
                old = self.proposals[prior]
                require(all(old[k]==data[k] for k in ('kind','visibility','employee_id')),
                        'use a new key to change the kind, audience or handoff owner')
            self.proposals[uid] = dict(data, status='pending')
        else:
            require(uid in self.proposals and _label(data.get('reviewer')),
                    'unknown proposal or missing reviewer')
            row = self.proposals[uid]
            key = row['scope'], row['key']
            require(data['reviewer'].casefold()!=row['author'].casefold(),
                    'author cannot review their own record')
            if action=='retire':
                require(data.keys()=={'id','reviewer','reason'} and _line(data['reason'])
                        and self.current.get(key)==uid, 'retire only a current record with a reason')
                del self.current[key]
                self.retired.add(key)
                row['status']='retired'
            else:
                require(action in ('approve','reject') and data.keys()=={'id','reviewer'}
                        and row['status']=='pending', 'expected an undecided knowledge proposal')
                if action=='approve':
                    require(key not in self.retired and self.current.get(key)==row['prior'],
                            'stale proposal, review the current revision')
                    if row['prior']:
                        self.proposals[row['prior']]['status']='superseded'
                    self.current[key]=uid
                row.update(status='approved' if action=='approve' else 'rejected',
                           reviewer=data['reviewer'])
        self.events.append(event)
        self.seq += 1
        self.seal = digest([self.organisation, self.seq, self.seal, event])

    def check_bounds(self):
        for visibility, limit in LIMITS.items():
            counts=Counter(scope for (scope,_), uid in self.current.items()
                           if self.proposals[uid]['visibility']==visibility)
            org=counts.pop('*',0)
            require(org+max(counts.values(),default=0)<=limit,
                    f'project exceeds {limit} {visibility} records, consolidate or retire an entry')

    def append(self, db, action, data):
        event=dict(action=action, at=timestamp(), data=data)
        previous=self.seal
        self.apply(event)
        self.check_bounds()
        db.execute('INSERT INTO knowledge_events VALUES(?,?,?)',
                   (self.seq,json.dumps(event,sort_keys=True),self.seal))
        changed=db.execute('UPDATE knowledge_head SET seq=?, seal=? WHERE singleton=1 AND seq=? AND seal IS ?',
                           (self.seq,self.seal,self.seq-1,previous))
        require(changed.rowcount==1, 'knowledge journal moved during update')
        return dict(self.proposals[data['id']])


def _read(db):
    journal = _Journal(_organisation(db))
    for seq, body, seal in db.execute('SELECT seq, body, seal FROM knowledge_events ORDER BY seq'):
        try:
            journal.apply(json.loads(body,object_pairs_hook=unique_object))
        except (TypeError, AttributeError, KeyError, ValueError) as exc:
            raise ValueError('invalid knowledge journal') from exc
        require(seq==journal.seq and seal==journal.seal, 'inconsistent knowledge journal')
    head=db.execute('SELECT seq, seal FROM knowledge_head WHERE singleton=1').fetchone()
    require(head and tuple(head)==(journal.seq,journal.seal), 'missing or inconsistent knowledge head')
    journal.check_bounds()
    return journal


def propose(db, scope, key, kind, text, *, author, source, prior=None, visibility='public',
            employee_id=None, epoch=None):
    row=dict(id=token_hex(32), scope=scope, key=key, kind=kind, text=text,
             author=author, source=source, prior=prior, visibility=visibility,
             employee_id=employee_id, epoch=epoch)
    _proposal(row)
    _active(db,row)
    return _read(db).append(db,'propose',row)


def review(db, proposal_id, reviewer, *, approve=True):
    require(type(approve) is bool and _hex(proposal_id), 'expected a decision and proposal ID')
    journal=_read(db)
    require(proposal_id in journal.proposals, 'unknown knowledge ID')
    if approve:
        _active(db,journal.proposals[proposal_id])
    return journal.append(db,'approve' if approve else 'reject',dict(id=proposal_id,reviewer=reviewer))


def retire(db, proposal_id, reviewer, *, reason):
    return _read(db).append(db,'retire',dict(id=proposal_id,reviewer=reviewer,reason=reason))


def snapshot(db, project_id):
    """Return both audiences to the local manager. Worker packets use public only."""
    require(_label(project_id), 'supply one project ID')
    journal=_read(db)
    public, private=[], []
    for (scope,_), uid in sorted(journal.current.items()):
        if scope not in ('*',project_id):
            continue
        row=journal.proposals[uid]
        if row['visibility']=='public':
            public.append({k:row[k] for k in ('id','scope','key','kind','text','author','reviewer',
                                               'employee_id','epoch')})
        else:
            private.append(dict(row))
    changes = []
    for event in journal.events:
        if event['action'] not in ('approve','retire'):
            continue
        row = journal.proposals[event['data']['id']]
        if row['scope'] in ('*',project_id) and row['visibility']=='public':
            changes.append([event['action'],row['id']])
    return dict(revision=digest(public),generation=digest(changes),public=public,private=private)


def conflicting_topics(public):
    """Compare visible topic names without changing the stored journal identities."""
    first = {}
    conflicts = set()
    for row in public:
        require(isinstance(row, dict) and _label(row.get('key')) and _line(row.get('text')),
                'invalid public guidance')
        key = row['key'].casefold()
        if first.setdefault(key, row['text']) != row['text']:
            conflicts.add(key)
    return sorted(conflicts)


def require_consistent(public):
    conflicts = conflicting_topics(public)
    require(not conflicts, 'conflicting public guidance on ' + ', '.join(conflicts)
            + '. Review the active topics before preparing work.')


def handed_off(db, project_id, employee_id, epoch):
    require(_label(employee_id) and type(epoch) is int and epoch>0, 'invalid employee or epoch')
    return any(row['kind']=='handoff' and row['scope']==project_id
               and row['employee_id']==employee_id and row['epoch']==epoch
               for row in snapshot(db,project_id)['public'])


def history(db, scope, key):
    """Explicit manager access to one topic, including pending and retired versions."""
    require((scope=='*' or _label(scope)) and _label(key), 'expected a scope and topic key')
    journal=_read(db)
    return [event for event in journal.events
            if (row:=journal.proposals[event['data']['id']])['scope']==scope and row['key']==key]


def _command(args):
    from .workforce import connection
    op=args.knowledge_op
    with connection(args.db, write=op not in ('show','history')) as db:
        if op=='show':
            result=snapshot(db,args.project)
            conflicts = conflicting_topics(result['public'])
            if conflicts:
                result['conflicting_topics'] = conflicts
            if not args.private:
                result.pop('private')
            return result
        if op=='history':
            return history(db,args.scope,args.key)
        if op=='propose':
            return propose(db,args.scope,args.key,args.kind,args.text, author=args.author,
                           source=args.source,prior=args.prior,visibility=args.visibility,
                           employee_id=args.employee_id,epoch=args.epoch)
        if op=='review':
            return review(db,args.id,args.reviewer,approve=not args.reject)
        return retire(db,args.id,args.reviewer,reason=args.reason)


def add_cli(sub):
    parser=sub.add_parser('knowledge',help='Propose, review and inspect institutional records')
    commands=parser.add_subparsers(dest='knowledge_op',required=True)
    for op in ('propose','review','retire','show','history'):
        cmd=commands.add_parser(op)
        cmd.set_defaults(handler=_command)
        cmd.add_argument('db',type=Path)
        if op in ('propose','history'):
            cmd.add_argument('scope',help='project ID or "*" for organisation-wide guidance')
            cmd.add_argument('key',help='topic identifier')
        if op=='propose':
            cmd.add_argument('kind',choices=KINDS)
            for field in ('text','author','source'):
                cmd.add_argument('--'+field,required=True)
            cmd.add_argument('--prior')
            cmd.add_argument('--visibility',choices=LIMITS,default='public')
            cmd.add_argument('--employee-id')
            cmd.add_argument('--epoch',type=int)
        elif op in ('review','retire'):
            cmd.add_argument('id',help='proposal ID')
            cmd.add_argument('--reviewer',required=True)
            if op=='review':
                cmd.add_argument('--reject',action='store_true')
            else:
                cmd.add_argument('--reason',required=True)
        elif op=='show':
            cmd.add_argument('project')
            cmd.add_argument('--private',action='store_true',help='include manager notes')
