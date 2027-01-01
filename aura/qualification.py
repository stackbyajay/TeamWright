"""Evidence checks for a supervised, single-model engineering exercise.

Keep two decisions separate. A well-formed reply can be graded. Only exact
predictions plus independently reviewed explanations can unlock a repair.
The results can be stored in the advisory registry without granting a skill.
"""
import hashlib
import math
from .engineering import digest, require
from .ollama_stream import validate_answer
from .providers import _decode


def inspect_result(body, job, trace):
    """Validate trace, returned answer and accounting for one sealed request."""
    require(hashlib.sha256(body).hexdigest() == job['sha256'] and job['dispatched'] is True,
            'unbound request or unspent attempt')
    require(len(trace) == job['count'], 'missing stream frames')
    request = _decode(body)
    start = job['start']
    require('end' in job and math.isfinite(job['end']) and 0<=start<=job['end'], 'unfinished attempt')
    last = start
    answer_at = None
    parts = []
    for number, row in enumerate(trace, 1):
        t, f = row['at'], row['frame']
        require(number == row['seq'] and math.isfinite(t) and last <= t, 'stream order')
        require(t - last < (90 if number==1 else 30) and t - start < 420, 'late frame')
        last = t
        require(type(f['content']) is str and type(f['done']) is bool and
                type(f['thought']) is bool, 'invalid frame')
        require(not f['done'] or number == len(trace), 'frame after completion')
        require(f['done'] or (f['usage'] is None and f['reason'] is None), 'early usage')
        parts.append(f['content'])
        if answer_at is None and f['content'].strip():
            answer_at = t
    require(last <= job['end'], 'frame after recorded closure')
    require(job['first_answer'] == answer_at and job['last_frame'] == (last if trace else None),
            'timing does not match the journal')
    if job['status'] != 'COMPLETED':
        from .watchdog import TIMEOUTS
        allowed = TIMEOUTS | {'INTERRUPTED','TRANSPORT_ERROR','WORKER_FAILED','TRUNCATED','INVALID_ANSWER'}
        require(job['status'] in allowed, 'answer still in flight or unknown status')
        require('answer' not in job, 'unexpected answer on failure')
        return None
    require(job['end'] >= last and last - start <= 420 and answer_at is not None
            and answer_at - start < 300, 'late answer')
    require(trace and job['cursor'] == len(trace) and answer_at is not None,
            'incomplete answer')
    end = trace[-1]['frame']
    require(end['done'] and end['reason'] == job['reason'] == 'stop'
            and end['usage'] == job['usage'], 'invalid finish')
    meter = end['usage']
    require(set(meter) == {'prompt','generated','cached'}
            and all(type(x) is int for x in meter.values())
            and 0 <= meter['cached'] <= meter['prompt'] and meter['prompt'] > 0
            and 0 < meter['generated'] <= request['options']['num_predict']
            and meter['prompt'] + meter['generated'] <= request['options']['num_ctx'],
            'invalid usage')
    text = ''.join(parts)
    answer = validate_answer(body, text)
    require(text == job['draft'] and digest(answer) == digest(job['answer']), 'altered answer')
    return answer


def grade(case, answer, oracle, readers):
    """Grade exact evidence and two separate qualitative readings of the same reply."""
    if answer is None:
        require(not readers, 'cannot credit an unavailable reply')
        return dict(case=case, status='UNGRADABLE', eligible=False)
    require(set(answer) == {'line','actual','expected','distinguishes','cause'}
            and type(answer['line']) is int
            and type(answer['cause']) is str and answer['cause'].strip()
            and answer['distinguishes'] in ('A','B'), 'invalid review')
    for field in ('actual','expected','rival'):
        for source in ([oracle] if field == 'rival' else [oracle,answer]):
            vals = source[field]
            require(type(vals) is list and len(vals)==2 and all(type(x) is int for x in vals),
                    'two exact integers required')
    probes = [label for label,a,r in zip('AB',oracle['actual'],oracle['rival']) if a != r]
    require(probes == [oracle['distinguishes']], 'ambiguous probe')
    require(len(readers)==2 and len({r['reader'].strip().casefold() for r in readers})==2,
            'two distinct reviewers required')
    for row in readers:
        require(row['reader'].strip() and row['why'].strip() and row['case']==case
                and row['answer']==digest(answer)
                and all(type(row[k]) is bool for k in ('mechanism','accurate','no_fix')),
                'unbound reading')
    criteria = {field: answer[field] == oracle[field] for field in ('line','distinguishes')}
    counts = {field:sum(a == b for a,b in zip(answer[field],oracle[field]))
              for field in ('actual','expected')}
    criteria.update({field: num==2 for field,num in counts.items()})
    criteria.update({field:all(row[field] for row in readers)
                     for field in ('mechanism','accurate','no_fix')})
    good = all(criteria.values())
    return dict(case=case, status='PASS' if good else 'FAIL', eligible=good,
                answer=digest(answer), checks=criteria, correct=counts)


def choose(grades, preference):
    """Use case-local evidence. Never spend a repair on a failed diagnosis."""
    require(len(preference)==len(set(preference)) and set(grades)==set(preference), 'incomplete grading')
    passed = {k: True for k in ('line','actual','expected','distinguishes','mechanism','accurate','no_fix')}
    for case in preference:
        row = grades[case]
        ok = row['status'] == 'PASS'
        require(row['case'] == case and row['eligible'] is ok, 'inconsistent grade')
        if ok:
            require(digest(row['checks']) == digest(passed)
                    and digest(row['correct']) == digest({'actual':2,'expected':2}), 'inconsistent checks')
    return next((case for case in preference if grades[case]['eligible']), None)


def clearing(result):
    """Require a real improvement and keep every previously working case."""
    keys=('tests','original_passes','original_failures','candidate_passes','candidate_failures',
          'fixed','remaining','regressions','exceptions','wrong_types','mutations')
    require(all(type(result[k]) is int and result[k]>=0 for k in keys), 'invalid test count')
    n=result['tests']
    require(n>0 and result['original_failures']>0
            and n==result['original_passes']+result['original_failures']
            and n==result['candidate_passes']+result['candidate_failures']
            and result['original_failures']==result['fixed']+result['remaining']
            and result['candidate_failures']==result['remaining']+result['regressions']
            and result['regressions']<=result['original_passes']
            and all(result[k]<=result['candidate_failures'] for k in ('exceptions','wrong_types','mutations')),
            'inconsistent comparison')
    ok = result['candidate_failures']==0
    require(result['status']==('PASS' if ok else 'FAIL'), 'invalid repair verdict')
    return ok


def record_panel(db_path, identity, observations):
    """Store advisory results of a replayed panel for ONE specific configuration.

    The caller replays each sealed request and runs grade() first. The registry
    retains counts and digests only. A mismatch never replaces an earlier record.
    """
    from .registry import _save
    fields = {'model','model_sha256','ollama','quantization','threads','think','max_tokens','context'}
    require(set(identity)==fields and type(identity['threads']) is int and identity['threads']>0
            and type(identity['context']) is int and type(identity['max_tokens']) is int
            and 0<identity['max_tokens']<identity['context'] and
            all(type(identity[k]) is str and identity[k].strip() for k in ('model','ollama','quantization'))
            and (identity['think'] is None or type(identity['think']) is bool), 'invalid local configuration')
    ids=sorted(observations)
    require(ids and all(type(i) is str and i.strip() for i in ids),'empty panel')
    refs=[]
    for case in ids:
        row = observations[case]
        require(set(row)=={'case','request','status','seconds','complete','generated','prompt','evidence'}
                and row['case']==case and type(row['complete']) is bool
                and row['status'] in ('PASS','FAIL','LATE','UNGRADABLE')
                and row['complete']==(row['status']!='UNGRADABLE')
                and type(row['seconds']) in (int,float) and math.isfinite(row['seconds'])
                and row['seconds']>=0, 'invalid observation')
        for k in ('generated','prompt'):
            require((row[k] is None and not row['complete']) or
                    (type(row[k]) is int and 0<row[k]<=identity['context']), 'missing usage')
        if row['complete']:
            require(row['generated']<=identity['max_tokens'] and
                    row['generated']+row['prompt']<=identity['context'], 'token receipt mismatch')
        refs.append(row['request'])
    for code in refs + [identity['model_sha256']] + [o['evidence'] for o in observations.values()]:
        require(type(code) is str and len(code)==64 and all(c in '0123456789abcdef' for c in code),
                'invalid evidence fingerprint')
    require(len(set(refs))==len(refs), 'duplicated assignment')
    rows=[observations[c] for c in ids]
    summary = dict(configuration=digest(identity),profile=identity,task='independent-diagnosis',
                   trials=rows,attempted=len(rows),completed=sum(r['complete'] for r in rows),
                   passed=sum(r['status']=='PASS' for r in rows),guidance='HOLD')
    entry=dict(record=digest(sorted(refs)),lock=digest(identity),protocol='0.8.11',
               kind='diagnosis',source='OFFLINE_REPLAY',observations=[summary],transfer=None,
               cost=dict(approved_paid_calls=0,billed_usd=None,host_cost_usd=None))
    return _save(db_path,entry)
