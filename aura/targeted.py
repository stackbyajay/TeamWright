"""Budgeted edit requests for a single engineer or a pre-approved local specialist."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re

from . import compact, edits, feedback, paired_budget as budget, paired_model as model
from . import profiles, providers
from .dialogue import read
from .engineering import digest, inspect_proposal, require, skill


@dataclass(frozen=True)
class Study:
    folder: Path
    baseline: Path | None = None
    route: Path | None = None


class NoRoom(ValueError):
    """There is no remaining allocation for a complete public handoff."""


def policy(path, job):
    """Resolve only a named, pinned specialist. Configuration is never sent to the engineer."""
    if path is None:
        return None
    rule = read(path)
    require(set(rule)=={'config','profile','manifest','skills','minimum'},
            'invalid specialist routing fields')
    require(all(isinstance(rule[k],str) and rule[k].strip() for k in ('config','profile','manifest')),
            'missing routing reference')
    name, settings = profiles.selected(path.parent/rule['config'], rule['profile'])
    model_id = settings['model']
    require(settings['kind']=='ollama' and set(settings)<={'kind','model','endpoint'}
            and settings.get('endpoint',providers.ENDPOINTS['ollama'])==providers.ENDPOINTS['ollama'],
            'bounded repair requires a local Ollama profile')
    # This pilot accounts for the pinned Qwen byte-level chat format only.
    require(re.fullmatch(r'qwen2[.]5-coder:(14|32)b(?:-[a-zA-Z0-9_.-]+)?',model_id) and model_id!=model.MODEL
            and re.fullmatch('[0-9a-f]{64}',rule['manifest']) and rule['manifest']!=model.MANIFEST,
            'expected a distinct specialist model and manifest')
    cases=set(feedback._examples(job['public']))
    skills=rule['skills']
    require(isinstance(skills,dict) and skills and all(
            key.isidentifier() and isinstance(ids,list) and ids
            and all(isinstance(i,str) and i in cases for i in ids) and len(set(ids))==len(ids)
            for key,ids in skills.items()), 'unknown public method or invalid skill')
    require(type(rule['minimum']) is int and 1<=rule['minimum']<=len(set().union(*skills.values())),
            'invalid distinct failure threshold')
    return dict(profile=name,model=model_id,manifest=rule['manifest'],skills=skills,minimum=rule['minimum'])


def route(rule, evidence=None):
    primary=dict(profile='primary',model=model.MODEL,manifest=model.MANIFEST,matched=[])
    if not rule or evidence is None:
        return primary
    failed={k.split(' ')[0] for k in evidence['failed_ids']+evidence['error_ids']}
    matches={skill:failed.intersection(ids) for skill,ids in rule['skills'].items()}
    if len(set().union(*matches.values()))<rule['minimum']:
        return primary
    return dict(profile=rule['profile'],model=rule['model'],manifest=rule['manifest'],
                matched=sorted(key for key,ids in matches.items() if ids))


def allocation(rows, tokens=416):
    draft=budget.charge(feedback.ARM,rows,complete=False,limits=feedback.LIMITS)
    require(len(rows)==1 and type(tokens) is int and 0<tokens<=416,'wrong targeted allowance')
    seconds=math.floor(budget.SECONDS-draft['elapsed_seconds'])
    return {feedback.ARM:{'draft':feedback.LIMITS[feedback.ARM]['draft'],'repair':(tokens,seconds)}}


def request(job, rows, prior, evidence, selected):
    """Use the whole draft, one symptom per failed method and a single bounded edit."""
    draft=budget.charge(feedback.ARM,rows,complete=False,limits=feedback.LIMITS)
    public=model.public(job)
    require(list(prior)==[public['module']], 'wrong target file')
    prefix=public['brief'].rstrip()+'\n'+edits.numbered(prior[public['module']])+'\nFailures\n'
    profile=dict(kind='ollama',model=selected['model'],num_thread=4,max_tokens=416,
                 timeout=allocation(rows)[feedback.ARM]['repair'][1])
    body=json.loads(providers._chat_payload(profile,skill('engineering/targeted-repair').strip(),
                                             prefix,edits.schema()))
    body['options'].update(model.SETTINGS)
    body['keep_alive']=0
    room=budget.COMBINED_TOKENS-draft['combined_tokens']-model.bound(body)
    # Always reserve one concise symptom per method. Reduce the generation
    # ceiling only as far as necessary, with a minimum for the edit envelope.
    minimal=compact.render(job,prior,evidence,max(room,1),minimum_only=True)
    floor=len(minimal.encode())
    if room-floor < 64:
        raise NoRoom('insufficient room for complete feedback and a 64-token edit')
    notes=compact.render(job,prior,evidence,max(floor,room-416))
    body['messages'][1]['content']+=notes
    cap=min(416,room-len(notes.encode()))
    if cap<=0:
        raise NoRoom('no room for complete failure coverage')
    profile['max_tokens']=body['options']['num_predict']=cap
    budget.preflight(feedback.ARM,rows,'repair',model.bound(body),limits=allocation(rows,cap))
    return profile,body


def interpret(job, pair, call, rows, prior, evidence, selected):
    require(digest(pair)==digest(request(job,rows,prior,evidence,selected))
            and call['name']=='repair' and digest(call['request'])==digest(pair[1]),
            'unexpected repair request')
    if call['state'] in ('TIMEOUT','REQUEST_FAILED','NOT_STARTED'):
        return dict(state=call['state'])
    require(call['state']=='RECEIVED','unknown transport state')
    try:
        plan=allocation(rows,pair[0]['max_tokens'])
        row=model.meter(feedback.ARM,'repair',call,pair,rows,limits=plan,expected_model=selected['model'])
    except (ValueError,KeyError,TypeError,AttributeError):
        return dict(state='UNVERIFIED_METER')
    rows.append(row)
    try:
        raw=call['response']
        require(raw['done_reason']=='stop','incomplete edits')
        reply=providers._decode(providers._content(raw,'ollama'))
        require(isinstance(reply,dict) and set(reply)=={'cause','edits'}
                and isinstance(reply['cause'],str),'expected one edit batch')
        files=edits.apply(prior,reply['edits'])
        subject=inspect_proposal(job,'repair',dict(ticket='repair',files=files))
    except (ValueError,KeyError,TypeError,AttributeError,RecursionError,OverflowError):
        return dict(state='INVALID_REPLY')
    return dict(state='INSPECTION',subject=subject,files=files,cause=reply['cause'],
                changes=reply['edits'])
