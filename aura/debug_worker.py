"""Public-test operator repair for a trusted single-module draft."""
from .boundary_debug import repair
from .engineering import check_sources, require, run_suite


def solve(packet, *, on_failure=None):
    """Keep the diagnostic suite separate from the queue's acceptance checks."""
    require(set(packet) == {'ticket', 'files', 'public_tests'} and
            type(packet['ticket']) is str and packet['ticket'], 'invalid repair request')
    check_sources(packet['files'])
    check_sources(packet['public_tests'])
    (name, draft), = packet['files'].items()

    def evaluate(source):
        nonlocal on_failure
        trial = run_suite({name: source}, packet['public_tests'], timeout=5)
        require(trial['status'] in ('FAIL', 'PASS') and not trial['subtests'],
                'expected completed method-level checks')
        ids, failed = trial['ids'], trial['failed_ids']
        require(len(set(ids)) == len(ids) == trial['ran'] and set(failed) <= set(ids)
                and len(set(failed)) == trial['failures'], 'inconsistent check inventory')
        if on_failure is not None and source == draft and failed:
            on_failure(sorted(failed))
            on_failure = None
        return {test: test not in failed for test in ids}

    source, evidence = repair(draft, evaluate)
    return dict(proposal=dict(ticket=packet['ticket'], files={name: source}), evidence=evidence)
