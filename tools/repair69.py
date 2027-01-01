"""No diagnostic model calls. Release four paired repairs only on checked evidence."""
from pathlib import Path
from aura import repair69 as t, cause68, diagnostics69, providers, toolcheck69
from aura.engineering import require, digest
from tools import handoff68 as shared, trace66
from tools.trace66 import panel, read, write, sha

PLAN='d1227d4414c4a2684548cf40a4d6bea3263e8c166a96a2c291887cbf8d361443'
RAW='cdd154e62806ee446aa011477ccd37da365a37837848f3418dc95905af9ea576'
RELEASE='4cf8c9aeffb8fbeb31f851d87696fdb78c0481e74a7357a5ee33c3af34f0c47e'


def frozen(home):
    plan=read(home/'plan.json')
    helpers=trace66.plan_from_prior(home)['helpers']
    require(sha(home/'plan.json')==RAW and digest(plan)==PLAN==digest(t.make_plan(helpers)),
            'changed plan, scope or helper')
    return plan


def permit(home):
    code=[shared,trace66,t,t.trace66,t.trace67,t.handoff68,diagnostics69,toolcheck69,
          cause68,providers,shared.allocate,shared.worker,shared.period_rule67]
    return digest(dict(home=str(home.resolve()),plan=PLAN,release=RELEASE,
                       collector=sha(Path(__file__)),sources=[sha(Path(m.__file__)) for m in code],
                       protocol=sha(home/'protocol.json'),scope='four local repair requests only'))


def releases(home):
    plan=frozen(home)
    folder=home.parent/'validation/independent'
    require(sha(folder/'release.json')==RELEASE,'unapproved release')
    certificate=read(folder/'release.json')
    require(certificate['status']=='PASS' and certificate['plan_sha256']==RAW and
            certificate['rule']==plan['rule'] and certificate['boundary']==plan['boundary'] and
            certificate['answers_sha256']==sha(folder/'answers.json') and
            certificate['frozen_sha256']==sha(folder/'FROZEN.sha256'), 'certificate mismatch')
    answers=read(folder/'answers.json')
    decisions={key:t.diagnose(plan,key) for key in t.CASES}
    require(digest(answers)==digest(certificate['diagnoses'])==
            digest({k:d['answer'] for k,d in decisions.items()}), 'independent diagnosis differs')
    require(all(d['cause']==certificate['observations'][k]['cause']
                for k,d in decisions.items()), 'independent explanation differs')
    return decisions,{k:t.transfer(plan,k,d,RELEASE) for k,d in decisions.items()}


def verified(home):
    decisions,handoffs=releases(home)
    for name,want in [('diagnoses',decisions),('handoffs',handoffs)]:
        require(digest(read(home/(name+'.json')))==digest(want),'changed '+name)
    return decisions,handoffs


def sequence(handoffs):
    require(set(handoffs)==set(t.CASES),'incomplete pair')
    return [(lane,'repair') for lane in t.ORDER]


def recorded(home,lane,stage,item):
    require(lane in t.ORDER and stage=='repair','unapproved request')
    require(digest(item)==digest(verified(home)[1][lane[0]]),'unverified request')
    return shared.verify_record(home,lane,stage,item,frozen(home),PLAN,t)


def posted(home,lane):
    require(lane in t.ORDER and read(home/'lock.json')==dict(approval=permit(home),plan=PLAN),
            'scope mismatch')
    handoffs=verified(home)[1]
    shared.dispatch(home,lane,'repair',frozen(home),PLAN,t,sequence(handoffs),handoffs)


def collect(home,*,approval):
    from tools import match61
    require(approval==permit(home),'unapproved study')
    require(not any((home/k).exists() for k in
                    ('calls','lock.json','diagnoses.json','handoffs.json','closed.json')),
            'prior attempt')
    decisions,handoffs=releases(home)
    match61.check_local('7b')
    write(home/'lock.json',dict(approval=approval,plan=PLAN))
    write(home/'diagnoses.json',decisions)
    write(home/'handoffs.json',handoffs)
    (home/'calls').mkdir()
    for lane in t.ORDER:
        posted(home,lane)
    write(home/'closed.json',{p.name:sha(p) for p in sorted((home/'calls').iterdir())})
