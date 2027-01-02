"""Ask a fresh local tester for tests using only customer-visible evidence."""
from pathlib import Path

from . import conversation, engineering_trial, local_intake, ollama_stream, review_store
from .dialogue import read
from .engineering import digest, require
from .manager import dump


INSTRUCTIONS = (
    'You are an independent test engineer. Write a concise runnable Python 3.12 unittest '
    'suite for the reported failure and normal CLI behaviour. Return one JSON object with '
    'source containing only the complete source of test_delivery.py. No Markdown or fixes. '
    'Use the standard library. {interface} Run in process, in a writable '
    'working directory. Subprocesses, shell commands, network, reading source code, '
    'reimplementing or replacing the application are forbidden. Do not assume private '
    'helpers, internal file formats or behavior outside the contract.')


def request(brief, contract, interface, failure):
    require(all(type(x) is str and 0 < len(x.strip()) <= 4096
                for x in (contract, interface, failure)), 'Expected public requirements and observed behaviour.')
    text = '\n\n'.join([brief['outcome'], contract, failure])
    return review_store.encode(dict(
        model=engineering_trial.LARGE, stream=True, think=False, format=ollama_stream.SOURCE_FORMAT,
        messages=[dict(role='system', content=INSTRUCTIONS.format(interface=interface.strip())), dict(role='user', content=text)],
        options=dict(seed=25, temperature=0, num_predict=2048, num_ctx=8192, num_thread=4)
    )).encode()


def prepare(root, contract, interface, failure):
    brief = conversation.confirmed(root)
    original = read(root/'proposal'/'record.json')
    require(engineering_trial.verify_record(original, brief, contract) is not None,
            'Expected an original submission matching the confirmed requirements.')
    identity = original['binding']['identity']
    require(identity['model'] == engineering_trial.LARGE, 'Expected the approved local 8B model.')
    body = request(brief, contract, interface, failure)
    binding = dict(approval=brief['approval'], original=digest(original), identity=identity,
                   request=review_store.sha(body))
    return binding, body


def collect(root, contract, interface, failure, approved):
    """Never execute the response. The discussion owns one independent testing turn."""
    root = Path(root)
    folder = root/'proposal'
    with review_store.lease(folder, 'proposal') as owner:
        require(owner, 'Assignment already in use.')
        binding, body = prepare(root, contract, interface, failure)
        require(approved == digest(binding), 'The approved testing request changed.')
        dump(folder/'tester-input.json', binding)
        row = engineering_trial._generate(folder, 'tester', body, binding['identity'])
        result = dict(binding=binding, response=row)
        target = folder/'tester.json'
        if row['status']=='COMPLETED' and not target.exists():
            check = folder/'tester-identity.json'
            if not check.exists():
                observed = local_intake.discover(engineering_trial.LARGE)
                dump(check, dict(identity=observed, result=digest(result)))
            require(read(check)==dict(identity=binding['identity'], result=digest(result)),
                    'Local model changed. Hold the result.')
        require(prepare(root, contract, interface, failure)==(binding, body), 'Testing inputs changed.')
        dump(target, result)
        return result
