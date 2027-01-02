"""Local plan and implementation proposals. Never import or execute model output here."""
import ast
from pathlib import Path
import re

from . import conversation, durable, local_intake, review_store, runner_health
from .engineering import digest, require
from .manager import dump

MODEL = 'qwen2.5:3b'
PIN = '357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b'
LARGE = 'qwen3:8b'
WEIGHTS = {MODEL:PIN, LARGE:'500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41'}


def _strings(*names):
    return dict(type='object', additionalProperties=False, required=list(names),
                properties={key:dict(type='string') for key in names})


PLAN = _strings('plan', 'verification')
CODE = _strings('implementation', 'tests', 'readme')
CODE_TEXT = _strings('python_source', 'unittest_source', 'readme_markdown')


def validate(schema, answer):
    require(schema in (PLAN, CODE, CODE_TEXT) and type(answer) is dict and set(answer) == set(schema['required']) and
            all(type(v) is str and v.strip() and len(v.encode()) <= 24576 for v in answer.values()),
            'Expected a complete plan or implementation.')
    return answer


def request(brief, contract, plan=None, *, direct=False, model=MODEL):
    """A fresh chat sees only the confirmed customer terms, technical spec and its own plan."""
    require(isinstance(contract, str) and contract.strip(), 'Missing engineering contract.')
    require(model in WEIGHTS, 'Unknown local profile.')
    text = 'Confirmed customer request\n' + brief['outcome'] + '\n\nEngineering contract\n' + contract
    require(not direct or plan is None, 'Direct work cannot include an incomplete plan.')
    if plan is None and not direct:
        system = ('You are the technical lead. Give a short actionable plan and a verification plan '
                  'for the developer. Cover the stated requirements. No code. Return JSON only.')
        schema, limit = PLAN, 640 if model == LARGE else 320
    else:
        if direct:
            text += ('\n\nWork from the confirmed requirements above. Both implementation and tests '
                     'must contain actual Python source, never file names. Use readme only for documentation.')
        else:
            text += '\n\nLead plan (the engineering contract takes precedence)\n' + review_store.encode(validate(PLAN, plan))
        schema, limit = CODE, 3072
        system = ('You are the Python developer. Implement the request using only Python 3.12 standard library. '
                  'Return a JSON object with three strings. implementation: complete runnable code for the requested '
                  'file or exact replacement block only. tests: a separate complete unittest file named test_delivery.py, '
                  'importing the actual implementation. readme: short Markdown with exact working commands and examples. '
                  'Keep code concise. No markdown fences in the code. No placeholders. Avoid network calls, subprocesses '
                  'or shell execution except the requested local HTTP server. Use proper Python indentation.')
        if model == LARGE:
            schema = CODE_TEXT
            system = ('Write the requested Python 3.12 standard library implementation. '
                      'Return JSON. python_source contains the actual runnable Python source or exact '
                      'requested replacement block. unittest_source contains runnable Python unittest '
                      'code saved separately as test_delivery.py that imports the real implementation. '
                      'readme_markdown contains concise setup and working commands. File names, ellipses '
                      'and Markdown fences are forbidden in place of Python code. No external dependencies, '
                      'subprocesses, shell commands in Python or network activity except a requested local server.')
    options = dict(seed=23,temperature=0,num_predict=limit,num_ctx=8192,num_thread=4)
    return review_store.encode(dict(model=model, stream=True, format=schema,
        **({'think':False} if model == LARGE else {}),
        messages=[dict(role='system',content=system), dict(role='user',content=text)],
        options=options)).encode()


def _generate(home, stage, body, identity):
    """An interrupted POST stays spent even if its outcome is unavailable."""
    journal = home/stage
    bodies = {stage:body}
    stamp = home/(stage+'.intent')
    if not stamp.exists():
        require(not (home/(stage+'.json')).exists(), 'Stage result present without its original stamp.')
        require(not journal.exists(), 'Missing attempt stamp. Hold for inspection.')
        with stamp.open('x') as f:
            f.write(review_store.sha(body))
        review_store.create(journal, bodies, local_intake.PORT)
    require(stamp.read_text() == review_store.sha(body) and (journal/'reviews.db').is_file(),
            'Missing or changed request. Do not resubmit.')
    store = review_store.Store(journal)
    try:
        require(store.requests == bodies and store.port == local_intake.PORT and
                store.limits == review_store.Limits(), 'Journal differs from the recorded request.')
        current = store.read(stage)
        # A crash can leave the worker running before the transport spends a turn.
        if current['status'] in ('PENDING', 'RUNNING') and not current['dispatched']:
            with runner_health.before_dispatch(identity) as outcome:
                durable.supervise(store)
                outcome(store.read(stage)['status'])
        else:
            durable.supervise(store)
        snap = store.snapshot()
    finally:
        store.db.close()
    job = snap['jobs'][stage]
    require(job['status'] not in review_store.OPEN, 'Stage still open. Hold the receipt.')
    require(len(snap['attempts']) == int(job['dispatched']), 'Inconsistent reservation.')
    receipt = {k:job[k] for k in ('sha256','status','dispatched','reason','usage','answer') if k in job}
    if 'end' in job and 'start' in job:
        receipt['seconds'] = round(job['end'] - job['start'], 3)
    return receipt


def propose(discussion, contract, *, allow_brief=False, model=MODEL):
    """One local two-stage engineering attempt per confirmed discussion. No task dispatch."""
    home = Path(discussion)/'proposal'
    brief = conversation.confirmed(Path(discussion))
    require(model in WEIGHTS and type(allow_brief) is bool, 'Unsupported local model or mode.')
    identity = local_intake.discover(model)
    require(identity['digest'] == WEIGHTS[model] and identity['model'] == model, 'Local model changed.')
    binding = dict(identity=identity, brief=digest(brief), contract=digest(contract))
    home.mkdir(mode=0o700, exist_ok=True)
    with review_store.lease(home, 'proposal') as owner:
        require(owner, 'An operator already owns this discussion.')
        lock = home/'input.json'
        if not lock.exists():
            require(not any(p.name != 'proposal.lock' for p in home.iterdir()), 'Missing original inputs.')
            with lock.open('x') as output:
                output.write(review_store.encode(binding))
        require(lock.read_text() == review_store.encode(binding), 'Inputs changed. Hold for review.')
        result = dict(binding=binding, stages={})
        plan = None
        for stage in ('plan','implementation'):
            require(conversation.confirmed(Path(discussion)) == brief, 'The approved brief changed.')
            row = _generate(home, stage, request(brief, contract, plan, model=model), identity)
            require(local_intake.discover(model) == identity, 'Local model changed. Hold results.')
            result['stages'][stage] = row
            dump(home/(stage+'.json'), row)
            if row['status'] != 'COMPLETED':
                break
            plan = row['answer']
        dump(home/'record.json', result)
        if (home/'direct.json').exists():
            from .dialogue import read
            prior = read(home/'direct.json')
            require(prior.get('direct') and prior['stages']['plan'] == result['stages']['plan']
                    and read(home/'implementation.json') == prior['stages']['implementation'],
                    'Direct proposal changed. Hold for review.')
            verify_record(prior, brief, contract)
            return prior
        if allow_brief and result['stages']['plan']['status'] == 'TRUNCATED':
            # The plan is spent. The original path made no coding request.
            require(set(result['stages']) == {'plan'} and conversation.confirmed(Path(discussion)) == brief,
                    'Not eligible for a first implementation.')
            row = _generate(home, 'implementation', request(brief, contract, direct=True, model=model), identity)
            require(local_intake.discover(model) == identity, 'Local model changed. Hold results.')
            dump(home/'implementation.json', row)
            result['stages']['implementation'] = row
            result['direct'] = True
            dump(home/'direct.json', result)
        return result


def verify_record(record, brief, contract):
    """Check the exported calls before an independent replay. Local cooperative evidence only."""
    binding, stages = record['binding'], record['stages']
    identity = binding['identity']
    model = identity['model']
    require(model in WEIGHTS and identity['digest'] == WEIGHTS[model] and
            binding['brief'] == digest(brief) and binding['contract'] == digest(contract),
            'Wrong model, customer terms or technical contract.')
    require(set(stages) in ({'plan'}, {'plan','implementation'}), 'Unexpected proposal stage.')
    plan = stages['plan']
    direct = record.get('direct', False)
    require(type(direct) is bool and (not direct or
            (plan['status'] == 'TRUNCATED' and 'implementation' in stages)), 'Invalid direct turn.')
    for stage in ('plan','implementation'):
        if stage not in stages:
            break
        row = stages[stage]
        if stage == 'plan':
            body = request(brief, contract, model=model)
        else:
            require(direct or plan['status'] == 'COMPLETED', 'Cannot use an incomplete plan.')
            body = request(brief, contract, plan.get('answer'), direct=direct, model=model)
        require(row['sha256'] == review_store.sha(body) and row['dispatched'] is True,
                'Request differs from the saved attempt.')
        if row['status'] not in ('COMPLETED','TRUNCATED'):
            require('answer' not in row, 'A failed turn cannot supply code.')
            continue
        usage = row['usage']
        limit = (640 if model == LARGE else 320) if stage == 'plan' else 3072
        require(all(type(usage[k]) is int for k in ('prompt','cached','generated')) and
                0 <= usage['cached'] <= usage['prompt'] and usage['prompt'] > 0 and
                0 < usage['generated'] <= limit and usage['prompt'] + usage['generated'] <= 8192,
                'Invalid local token counts.')
        if row['status'] == 'COMPLETED':
            require(row['reason'] == 'stop', 'Generation incomplete.')
            validate(PLAN if stage == 'plan' else (CODE_TEXT if model == LARGE else CODE), row['answer'])
        else:
            require(row['reason'] == 'length' and 'answer' not in row, 'Unexpected truncated answer.')
    code = stages.get('implementation', {})
    if code.get('status') != 'COMPLETED':
        return None
    answer = code['answer']
    if model == LARGE:
        return dict(implementation=answer['python_source'], tests=answer['unittest_source'],
                    readme=answer['readme_markdown'])
    return answer


def inspect_submission(submission):
    """Reject missing source up front. Syntax alone is never an approval."""
    if submission is None:
        return dict(status='NO_SUBMISSION', problems=['No complete implementation.'])
    validate(CODE, submission)
    problems = []
    for field in ('implementation','tests'):
        source = submission[field]
        if re.fullmatch(r'[\w./-]+\.py', source.strip()):
            problems.append(f'{field} contains a filename instead of source.')
            continue
        try:
            tree = ast.parse(source)
            compile(tree, '<candidate>', 'exec')
        except (ValueError, SyntaxError, RecursionError, OverflowError):
            problems.append(f'{field} is not valid Python.')
            continue
        if not any(isinstance(n, (ast.Assign, ast.AnnAssign, ast.FunctionDef,
                                   ast.AsyncFunctionDef, ast.ClassDef, ast.If, ast.For,
                                   ast.With, ast.Try, ast.While)) for n in tree.body):
            problems.append(f'{field} has no implementation.')
        elif field == 'tests' and not any(
                isinstance(n, ast.FunctionDef) and n.name.startswith('test') for n in ast.walk(tree)):
            problems.append('No unit test was found.')
    return dict(status='BLOCKED' if problems else 'NEEDS_INDEPENDENT_TESTS',
                problems=problems, submission=digest(submission))
