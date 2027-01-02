"""One separately authorised, local correction of an existing confirmed proposal."""
from pathlib import Path

from . import conversation, engineering_trial as trial, local_intake, review_store
from .dialogue import read
from .engineering import digest, require
from .manager import dump


def prepare(brief, contract, original, feedback):
    """Build an auditable request without a reference answer, reviewer code or prior plan."""
    first = trial.verify_record(original, brief, contract)
    identity = original['binding']['identity']
    require(identity['model'] == trial.LARGE and first is not None,
            'Expected the original local 8B submission.')
    require(type(feedback) is str and 0 < len(feedback.strip()) <= 2000,
            'Expected a short failure report.')
    instructions = (
        'You are the Python developer. Return one corrected submission in JSON. '
        'Use only the Python 3.12 standard library. Preserve the specified interfaces. '
        'python_source must contain the full runnable source. unittest_source must contain '
        'complete, concise unittest tests that import the real implementation and run as '
        'test_delivery.py. No subprocesses, shell execution or network use in code or tests. '
        'readme_markdown must contain short working usage examples. No Markdown fences in '
        'the Python fields. Keep it concise. No explanations outside the three fields.')
    message = ('Confirmed goal\n' + brief['outcome'] + '\n\nContract\n' + contract +
               '\n\nYour previous source\n' + first['implementation'] +
               '\n\nObserved failures and expected behaviour\n' + feedback)
    body = review_store.encode(dict(
        model=trial.LARGE, stream=True, think=False, format=trial.CODE_TEXT,
        messages=[dict(role='system', content=instructions), dict(role='user', content=message)],
        options=dict(seed=23, temperature=0, num_predict=3072, num_ctx=8192, num_thread=4),
    )).encode()
    binding = dict(original=digest(original), feedback=digest(feedback),
                   identity=identity, request=review_store.sha(body))
    return binding, body


def inspect(discussion, contract, feedback):
    root = Path(discussion)
    brief = conversation.confirmed(root)
    original = read(root/'proposal'/'record.json')
    return prepare(brief, contract, original, feedback)


def correct(discussion, contract, feedback, approval):
    """Idempotent for a single intact discussion folder, including after a crash."""
    root = Path(discussion)
    binding, body = inspect(root, contract, feedback)
    require(approval == digest(binding), 'Review the current correction request first.')
    folder = root/'proposal'
    with review_store.lease(folder, 'proposal') as owner:
        require(owner, 'Another operator owns this assignment.')
        require(inspect(root, contract, feedback) == (binding, body), 'Changed approval inputs.')
        dump(folder/'correction-input.json', binding)
        row = trial._generate(folder, 'correction', body, binding['identity'])
        result = dict(binding=binding, response=row)
        target = folder/'correction.json'
        if row['status'] == 'COMPLETED' and not target.exists():
            # Save the observed identity before publishing, including a mismatch.
            # A failed receipt write can then be recovered with Ollama offline.
            check = folder/'correction-identity.json'
            if not check.exists():
                observed = local_intake.discover(binding['identity']['model'])
                dump(check, dict(identity=observed, result=digest(result)))
            require(read(check) == dict(identity=binding['identity'], result=digest(result)),
                    'Local model changed. Hold the correction.')
        require(inspect(root, contract, feedback) == (binding, body), 'Changed approval inputs.')
        dump(target, result)
        return result


def submission(result, binding):
    row = result['response']
    require(result['binding'] == binding and row['sha256'] == binding['request']
            and row['dispatched'] is True, 'Unmatched correction.')
    if row['status'] != 'COMPLETED':
        require('answer' not in row, 'Incomplete reply with an answer.')
        return None
    usage = row['usage']
    require(row['reason'] == 'stop' and
            all(type(usage[k]) is int for k in ('generated', 'prompt', 'cached')) and
            0 < usage['generated'] <= 3072 and 0 <= usage['cached'] <= usage['prompt']
            and 0 < usage['prompt'] <= 8192 - usage['generated'], 'Incomplete local reply.')
    answer = trial.validate(trial.CODE_TEXT, row['answer'])
    return dict(implementation=answer['python_source'], tests=answer['unittest_source'],
                readme=answer['readme_markdown'])
