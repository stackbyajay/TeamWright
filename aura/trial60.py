"""One immutable batch of predeclared, stateless local requests. No retry path."""
from pathlib import Path
import time

from . import comparison, study57 as records, transport57 as wire, worker
from .engineering import digest, require

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT/'examples'/'quietcut'
PRIVATE = '70edc872921ee182b07acd466cceb67119049239fbfe58ec0b526f0740c1c620'
LIMIT = dict(input=3584,output=512,seconds=300,attempts=1)
NAMES = ('runs','blocks')
ARMS = ('targeted','rewrite')
RULES = ('Use plain Python, one unannotated function, no imports or tests. Use only integer '
         'arithmetic, builtins and loops. Permitted methods are append, extend and copy. '
         'Use separate lines for each statement. Keep the function concise.')

def project():
    files = list(PROJECT.iterdir())
    require({p.name for p in files}=={'runs.txt','blocks.txt','public.json'}
            and all(p.is_file() and not p.is_symlink() for p in files),'project inventory changed')
    return {p.name:records.checksum(p) for p in files}

def revision(*,draft=False):
    # Freeze the original package plus this module. Repair logic is added after
    # the first collection and is committed separately by the paired plan.
    return {p.name:records.checksum(p) for p in (ROOT/'aura').glob('*.py')
            if not draft or p.name not in ('duel60.py','measure60.py')}

def seed():
    prompts = {}
    for name in NAMES:
        prompts[name] = ((PROJECT/(name+'.txt')).read_text().strip()+'\n'+RULES+
                         '\nReturn a JSON object with only "source" containing the full function.')
    return dict(phase='draft',code=revision(draft=True),project=project(),private=PRIVATE,
                version='0.6.0',limit=LIMIT,model=comparison.IDENTITY,
                schedule=list(NAMES),prompts=prompts,
                protocol='All publicly failing modules. Same draft and observations for both '
                'arms. Preserve passing modules. Alternate order targeted/rewrite then reverse. '
                'One request per failed module per arm at the same limits as each draft. '
                'At most half of body lines removed and half rounded up added for targeted. '
                'Full project success requires no lost passes and all 70 checks passing.')

def permit(folder,plan):
    return digest([plan,str(folder.resolve())])

def _intact(book):
    files = list(book.root.iterdir())
    require(not book.root.is_symlink() and all(p.is_file() and not p.is_symlink() for p in files)
            and {p.name:records.checksum(p) for p in files}==book.inventory,
            'record set changed')

def batch(folder,build,*,approval=None,closure=None):
    """Regenerate all inputs and replay before grading. One writer, separate verifier."""
    replay = closure is not None
    require(replay==(approval is None),'choose collection or replay')
    if replay:
        require(records.checksum(folder/'closed.json')==closure,'unknown closure')
    plan=build()
    study=digest(plan)
    order=plan['schedule']
    require(plan['limit']==LIMIT and len(set(order))==len(order) and
            1<=len(order)<=4 and set(order)==set(plan['prompts']),'invalid budget')
    requests={}
    for key in order:
        prompt=plan['prompts'][key]
        reserve=wire.reserve(prompt)
        require(reserve<=LIMIT['input'],'prompt exceeds budget')
        requests[key]=dict(request=wire.payload('ollama',prompt,LIMIT['output']),reserve=reserve)
    if not replay:
        require(permit(folder,plan)==approval,'wrong approval or destination')
        folder.mkdir(mode=0o700)
    book=records.Book(folder,'ollama',replay)
    def check():
        require(digest(build())==study,'plan changed')
        if not replay:
            _intact(book)
    replies={}
    try:
        book.put('plan.json',plan)
        for key in order:
            check()
            if not replay:
                comparison._identity()
            book.put(key+'.start',requests[key])
            check()
            path=key+'.reply'
            if replay:
                entry=records.read(folder/path)
                start,end=entry['start'],entry['end']
                answer=wire.parse('ollama',entry['raw'])
            else:
                start=time.monotonic_ns()-book.origin
                with worker.deadline(LIMIT['seconds']):
                    answer=wire.request('ollama',plan['prompts'][key],LIMIT['output'],LIMIT['seconds'])
                end=time.monotonic_ns()-book.origin
            book.put(path,dict(start=start,end=end,raw=answer['raw']))
            require(type(start) is int and type(end) is int and book.last_end<=start<end
                    and end-start<=LIMIT['seconds']*10**9 and answer['input']<=requests[key]['reserve']
                    and answer['output']<=LIMIT['output'],'meter or timing mismatch')
            book.last_end=end
            replies[key]=dict(text=answer['text'],finish=answer['raw']['done_reason'],
                    meter=dict(input=answer['input'],output=answer['output'],ns=end-start))
            check()
        book.put('closed.json',dict(study=study,calls=len(replies),entries=book.inventory.copy()))
        check()
        _intact(book)
        ref=records.checksum(folder/'closed.json')
        require(not replay or ref==closure,'closure changed')
        return dict(closure=ref,study=study,calls=len(replies)),replies
    except Exception as exc:
        if not replay:
            records._write(folder/'STOP.json',dict(completed=len(replies),reason=type(exc).__name__))
        raise
