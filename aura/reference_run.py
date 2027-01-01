"""Single-operator reference pilot. Offline by default. A recorded external decision
and explicit operator preflight are required for each separately issued generation.
Use one private, durable state directory on one trusted Linux host throughout.
"""
from contextlib import contextmanager
from pathlib import Path
import argparse
import fcntl
import http.client
import json
import os
import signal
import sqlite3
import sys
import time

from .engineering import require, unique_object, digest
from .reference812 import (EXPERIMENT, HOST, LIMIT, MAX_STAGE, MODEL, ROUTE, STAGES, TIMEOUT,
                           fingerprint, grade_diagnosis, meter, plan, receipt, request, review_decision, wire)


def _read(path):
    return json.loads(Path(path).read_bytes(),object_pairs_hook=unique_object)


def _post(body):
    """Exactly one POST. No redirect, retry, SDK, tool, fallback or credential in the request body."""
    def late(*_):
        raise TimeoutError('reference generation timed out')
    before=signal.signal(signal.SIGALRM, late)
    signal.alarm(TIMEOUT)
    conn=http.client.HTTPSConnection(HOST,timeout=TIMEOUT)
    try:
        headers={'Content-Type':'application/json','x-goog-api-key':os.environ['GEMINI_API_KEY']}
        conn.request('POST', ROUTE, body=body,headers=headers)
        res=conn.getresponse()
        require(res.status==200, 'non-200 response')
        data=res.read(2_000_001)
        require(len(data)<=2_000_000, 'response too large')
        return json.loads(data, object_pairs_hook=unique_object)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM,before)
        conn.close()


@contextmanager
def _locked(home):
    home.mkdir(parents=True,mode=0o700,exist_ok=True)
    with (home/'pilot.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        marker=home/'initialized'
        path=home/'calls.sqlite'
        if not marker.exists():
            require(not path.exists(), 'prior journal without identity')
            with marker.open('xb') as file:
                file.write(fingerprint(plan()).encode())
                file.flush()
                os.fsync(file.fileno())
            with sqlite3.connect(path) as new:
                new.execute('CREATE TABLE calls(stage TEXT PRIMARY KEY, reserved TEXT NOT NULL, outcome TEXT)')
            new.close()
        require(path.is_file() and marker.read_text()==fingerprint(plan()), 'lost or changed journal')
        db=sqlite3.connect(path.resolve().as_uri()+'?mode=rw',uri=True,timeout=3)
        try:
            db.execute('PRAGMA synchronous=FULL')
            require(db.execute("SELECT 1 FROM sqlite_master WHERE name='calls' AND type='table'").fetchone(),
                    'journal table missing')
            slots={r[0] for r in db.execute('SELECT stage FROM calls')}
            for key in STAGES:
                if (home/(key+'.reserved')).exists():
                    require(key in slots, 'reservation row missing')
                    saved,=db.execute('SELECT reserved FROM calls WHERE stage=?',(key,)).fetchone()
                    require(saved==(home/(key+'.reserved')).read_text(),'reservation marker differs')
                else:
                    require(key not in slots, 'reservation marker missing')
            yield db
        finally:
            db.close()


def _bound(owner,preflight):
    expected=dict(experiment=EXPERIMENT,plan=fingerprint(plan()),model=MODEL,limit_microusd=LIMIT,
                  approved=True,host='Muse VPS',role='owner')
    require(digest(owner)==digest(expected),'missing or changed approval record')
    require(type(preflight) is dict and set(preflight)=={'plan','access','quota','standard_price',
            'input_bound','no_other_launch','checked_utc'} and preflight['plan']==expected['plan']
            and all(preflight[k] is True for k in ('access','quota','standard_price','input_bound','no_other_launch'))
            and type(preflight['checked_utc']) is int and 0<=time.time()-preflight['checked_utc']<=3600,
            'operator readiness not confirmed')
    require(2*MAX_STAGE<=LIMIT,'cost outside approval')


def _read_stage(db,stage):
    item=db.execute('SELECT reserved,outcome FROM calls WHERE stage=?',(stage,)).fetchone()
    if not item:
        return None
    reserve=json.loads(item[0])
    require(reserve['plan']==fingerprint(plan()) and reserve['request']==fingerprint(request(stage)),
            'plan differs from reservation')
    if item[1] is None:
        return dict(reservation=reserve,status='UNCERTAIN_SPENT')
    data=json.loads(item[1],object_pairs_hook=unique_object)
    require(data['seal']==digest([reserve,data['result']]), 'damaged local record')
    return dict(reservation=reserve,**data['result'])


def issue(home,stage,owner,preflight,readings=None,*,transport=None):
    """Validate the scope before reserving. Unknown outcomes consume the slot."""
    require(stage in STAGES,'unknown stage')
    _bound(owner,preflight)
    mode='LIVE' if transport is None else 'FIXTURE'
    if transport is None:
        require(os.environ.get('GEMINI_API_KEY','').strip(),'provider unavailable')
        transport=_post
    with _locked(home) as db:
        require(_read_stage(db,stage) is None,'request already reserved')
        history=None
        if stage=='repair':
            previous=_read_stage(db,'diagnose')
            require(previous and previous['status']=='EXACT_AWAITING_READINGS','no eligible diagnosis')
            require(previous['reservation']['mode']==mode, 'incompatible evidence mode')
            diagnosis=previous['receipt']
            require(diagnosis['answer_digest']==digest(diagnosis['answer'])
                    and diagnosis['list_price_microusd']<=MAX_STAGE
                    and diagnosis['list_price_microusd']+MAX_STAGE<=LIMIT,'first receipt mismatch')
            history=review_decision(diagnosis['answer'],readings)
        else:
            require(readings is None and _read_stage(db,'repair') is None,'unexpected prior work')
        body=request(stage)
        reserve=dict(stage=stage,mode=mode,plan=fingerprint(plan()),owner=digest(owner),operator=digest(preflight),
                     request=fingerprint(body),technical_review=history,reserved_microusd=MAX_STAGE,
                     utc=time.time())
        with (home/(stage+'.reserved')).open('xb') as marker:
            marker.write(wire(reserve))
            marker.flush()
            os.fsync(marker.fileno())
        with db:
            db.execute('INSERT INTO calls(stage,reserved) VALUES(?,?)',(stage,wire(reserve).decode()))
        started=time.monotonic()
        billing=None
        try:
            response=transport(wire(body))
            billing=meter(response,stage)
            info=receipt(response,stage)
            result=dict(status='SOURCE_REQUIRES_INSPECTION',receipt=info)
            if stage=='diagnose':
                verdict=grade_diagnosis(info['answer'])
                result.update(status='EXACT_AWAITING_READINGS' if verdict['exact'] else 'DIAGNOSIS_FAILED',
                              verdict=verdict)
        except Exception as error:
            # The transport may have reached the provider. Preserve the reservation.
            result=dict(status='HOLD_SPENT',error=type(error).__name__,billing=billing,
                        cost='METERED' if billing else 'UNKNOWN')
        result.update(seconds=round(time.monotonic()-started,3))
        saved=dict(result=result,seal=digest([reserve,result]))
        with db:
            db.execute('UPDATE calls SET outcome=? WHERE stage=? AND outcome IS NULL',
                       (wire(saved).decode(),stage))
        return _read_stage(db,stage)


def status(home):
    if not home.exists():
        return {'status':'NO_LOCAL_RECORD'}
    with _locked(home) as db:
        return {stage:_read_stage(db,stage) for stage in STAGES}


def main():
    os.umask(0o077)
    home=Path.home()/'.local/state/teamwright'/EXPERIMENT
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='mode',required=True)
    sub.add_parser('preview')
    sub.add_parser('status')
    run=sub.add_parser('issue')
    run.add_argument('stage',choices=STAGES)
    run.add_argument('--approval',type=Path,required=True)
    run.add_argument('--preflight',type=Path,required=True)
    run.add_argument('--readings',type=Path)
    run.add_argument('--confirm-live-plan',required=True)
    try:
        args=parser.parse_args()
        if args.mode=='preview':
            out=dict(plan_id=fingerprint(plan()),plan=plan(),requests={s:request(s) for s in STAGES})
        elif args.mode=='status':
            out=status(home)
        else:
            require(args.confirm_live_plan==fingerprint(plan()), 'confirm the exact live plan')
            out=issue(home,args.stage,_read(args.approval),_read(args.preflight),
                      _read(args.readings) if args.readings else None)
        print(json.dumps(out,indent=2,sort_keys=True))
        return int(out.get('status') in ('DIAGNOSIS_FAILED','HOLD_SPENT','UNCERTAIN_SPENT'))
    except (ValueError,KeyError,TypeError,OSError,sqlite3.Error) as error:
        parser.exit(2, 'Stopped. Inspect local status before taking further action. '+type(error).__name__+'\n')


if __name__=='__main__':
    sys.exit(main())
