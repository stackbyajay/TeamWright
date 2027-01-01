"""Offline replay of the two PCM diagnosis approaches. Never invokes a model."""
import json
from pathlib import Path
from tools import trace67 as run, judge66
from aura import trace67 as t, evaluation57, position_checks
from aura.engineering import require,digest


def recording_tests(plan,key,source):
    """Check both original inputs in the isolated evaluator, including every period."""
    case=plan['cases'][key]
    checks=dict(first_clip=[[[[],1],-1]],periods=[[[[],1],[]]],clip_positions=[])
    for test in ('main','probe'):
        args=case[test]
        samples,width,limit=args
        expected=[-1]*((len(samples)+width-1)//width)
        for n,value in enumerate(samples):
            if abs(value)>=limit and expected[n//width]==-1:
                expected[n//width]=n
        checks['clip_positions'].append([args,expected])
    return evaluation57._values(['periods','first_clip','clip_positions'],
                                dict(plan['helpers'],clip_positions=source),checks)


def audit(home,approval,pins):
    plan=run.frozen(home)
    result=judge66.ledger(home,approval,collector=run,order=t.ORDER)
    require(set(result['repairs'])==set(pins),'repair inspection inventory differs')
    for lane,decision in result['diagnoses'].items():
        if 'answer' in decision:
            issues=position_checks.explain(plan['cases'][lane[0]],decision['answer'])
            require(not issues or decision['status']!='PASS','contradictory positions')
            decision['observations']=issues
        if decision['status']!='PASS':
            continue
        require(digest(decision['answer'])==digest(run.oracle(home)[lane[0]]),'unverified answer')
        item=result['repairs'][lane]
        if item['status']!='OK':
            require(pins[lane] is None,'not a program')
            continue
        if pins[lane] is None:
            item.update(status='INSPECTION_FAILED')
            continue
        src=judge66.reviewed_program(item.pop('value'),pins[lane])
        require(src!=plan['cases'][lane[0]]['broken'],'no change')
        verdict=judge66.integrate_pcm(plan['helpers'],decision['answer'],src)
        trials=recording_tests(plan,lane[0],src)
        accepted=(verdict['status']==trials['status']=='PASS')
        item.update(status='PASS' if accepted else 'FAIL',gate=verdict,recordings=trials,source_sha256=pins[lane])
    summaries={}
    for arm in ('rows','tool'):
        lanes=[k+'-'+arm for k in 'xy']
        decisions=[result['diagnoses'][k] for k in lanes]
        bills=[row for row in result['calls'] if row['lane'] in lanes]
        detail={k:sum(d.get('answer',{}).get(k)==run.oracle(home)[n[0]][k]
                      for n,d in zip(lanes,decisions)) for k in t.trace66.SCHEMA['required']}
        costs={k:sum(row[k] for row in bills) if all(type(row[k]) is int for row in bills)
               else None for k in ('prompt_tokens','output_tokens')}
        summaries[arm]=dict(opportunities=2,diagnoses=sum(d['status']=='PASS' for d in decisions),
            positions_by='model' if arm=='rows' else 'calculator',fields=detail,
            attempted_repairs=sum(k in result['repairs'] for k in lanes),
            gate_passes=sum(result['repairs'].get(k,{}).get('status')=='PASS' for k in lanes),
            calls=len(bills),request_seconds=round(sum(row['elapsed_seconds'] for row in bills),4),**costs)
    return dict(**result,by_arm=summaries)


if __name__=='__main__':
    import sys
    folder=Path(sys.argv[1])
    review=run.read(folder/'inspection.json')
    print(json.dumps(audit(folder,review['approval'],review['pins']),indent=2,sort_keys=True))
