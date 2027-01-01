"""Decide what to try after a repair using only trusted public evidence."""
import ast
import json
import re

from .audit import _counts, _subtests
from .change import compare_sources
from .engineering import digest, require, run_suite, same_inventory


def _failed(row):
    _counts(row)
    _subtests(row,row,False)
    failed=row['failed_ids']+row['error_ids']
    require(len(set(row['ids']))==row['ran'] and len(set(failed))==len(failed)
            and set(failed)<=set(row['ids']), 'contradictory test identities')
    return set(failed)


def progress(before, after, *, control):
    """A changed tree needs a new passing case. An error becoming a failure earns no credit."""
    old,new=before['public'],after['public']
    require(old['suite']==new['suite']==control['suite'] and same_inventory(old,new)
            and same_inventory(old,control)
            and old['source']==digest(before['files']) and new['source']==digest(after['files']),
            'incomparable public evidence')
    a,b=_failed(old),_failed(new)
    require(a,'no original failures to repair')
    change=compare_sources(before['files'],after['files'])
    require(change['kind']!='INVALID','invalid candidate or file set')
    fixed,regressed=sorted(a-b),sorted(b-a)
    if regressed:
        outcome='REGRESSION'
    elif change['kind']!='CHANGED':
        outcome='INCONSISTENT' if fixed or not b else 'NO_PROGRESS'
    elif not b:
        outcome='PUBLIC_PASS'
    elif fixed:
        outcome='PARTIAL'
    else:
        outcome='NO_PROGRESS'
    return dict(outcome=outcome,change=change,fixed=fixed,regressed=regressed,
                unresolved=sorted(b))


def choose(report, *, remaining):
    """An advisory decision, never new authority to dispatch or approve."""
    require(type(remaining) is int and remaining>=0,'invalid remaining attempts')
    state=report['outcome']
    if state=='PUBLIC_PASS':
        return 'INDEPENDENT_REVIEW'
    if remaining==0 or state=='INCONSISTENT':
        return 'ESCALATE'
    return {'REGRESSION':'RESTORE_PASSING_CASES','PARTIAL':'TARGET_REMAINING',
            'NO_PROGRESS':'REBUILD_FROM_CONTRACT'}[state]


def _assertion(expr):
    """Recognize only supported, direct public test patterns."""
    if isinstance(expr, ast.With) and len(expr.items) == len(expr.body) == 1:
        item, = expr.items
        inner, = expr.body
        if (item.optional_vars is None and isinstance(inner, ast.Expr)
                and ast.unparse(item.context_expr) == 'self.assertRaises(ValueError)'):
            return inner.value, 'ValueError'
    if isinstance(expr, ast.Expr) and isinstance(expr.value, ast.Call):
        check = expr.value
        # A strict integer check needs an identity witness. Plain equality
        # would silently accept both a matching float and a Boolean.
        if ast.unparse(check.func) == 'self.assertIs' and len(check.args) == 2 and not check.keywords:
            inspect_type, expected = check.args
            if (isinstance(inspect_type, ast.Call) and isinstance(inspect_type.func, ast.Name)
                    and inspect_type.func.id == 'type' and len(inspect_type.args) == 1
                    and not inspect_type.keywords and isinstance(expected, ast.Name)
                    and expected.id == 'int'):
                return inspect_type.args[0], int
        if ast.unparse(check.func) == 'self.assertEqual' and len(check.args) == 2 and not check.keywords:
            try:
                return check.args[0], repr(ast.literal_eval(check.args[1]))
            except (ValueError, TypeError):
                pass
    return None


def _example(job,failures):
    # Restrict the extractor to direct unittest comparisons with literal arguments.
    filename,=job['files']
    module=filename[:-3]
    for test,source in job['public'].items():
        tree=ast.parse(source)
        names={n.name for node in tree.body if isinstance(node,ast.ImportFrom)
               and not node.level and node.module==module for n in node.names if not n.asname}
        for cls in (n for n in tree.body if isinstance(n,ast.ClassDef)):
            for method in (n for n in cls.body if isinstance(n,ast.FunctionDef)):
                key=f'{test[:-3]}.{cls.name}.{method.name}'
                if key not in failures or len(method.body)!=1:
                    continue
                expr=method.body[0]
                pair = _assertion(expr)
                if pair is None:
                    continue
                call,expected=pair
                if (not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name)
                        or call.func.id not in names or call.keywords):
                    continue
                if expected is int and any(isinstance(n, ast.Call)
                                           for a in call.args for n in ast.walk(a)):
                    continue
                try:
                    args=[repr(ast.literal_eval(a)) for a in call.args]
                except (ValueError,TypeError):
                    continue
                return key,module,call.func.id,', '.join(args),expected
    raise ValueError('no supported failing public example')


def observe(job, baseline):
    """Execute a single public witness using a previously inspected, trusted baseline."""
    row=baseline['public']
    require(row['source']==digest(baseline['files']) and row['suite']==digest(job['public'])
            and job['files'].keys()==baseline['files'].keys(), 'different public baseline')
    failures=_failed(row)
    fresh=run_suite(baseline['files'],job['public'])
    require(same_inventory(fresh,row) and _failed(fresh)==failures and
            all(fresh[k]==row[k] for k in ('status','failed_ids','error_ids','ran')),
            'public baseline did not reproduce')
    case,module,name,args,expected=_example(job,failures)
    call=f'{name}({args})'
    if expected is int:
        call, expected = f'type({call}) is int', 'True'
    source=f"""import json, unittest
from {module} import {name}
class Trace(unittest.TestCase):
    def test_observe(self):
        try:
            value = repr({call})
        except Exception as error:
            value = type(error).__name__
        print('AURA_OBSERVATION=' + json.dumps(value))
"""
    record=run_suite(baseline['files'],{'test_aura_trace.py':source})
    matches=re.findall(r'^AURA_OBSERVATION=(.+)$',record['log'],re.M)
    require(record['status']=='PASS' and len(matches)==1,'public observation failed')
    observed=json.loads(matches[0])
    require(observed!=expected,'public failure did not reproduce')
    return dict(case=case,call=call,observed=observed,expected=expected,
                source=row['source'],suite=row['suite'])


def _same(predicted,value):
    if not isinstance(predicted,str) or len(predicted)>2048:
        return False
    if predicted.strip()==value:
        return True
    try:
        return repr(ast.literal_eval(predicted.strip()))==value
    except (ValueError, SyntaxError, TypeError, RecursionError,OverflowError):
        return False


def assess_trace(example,answer):
    if not isinstance(answer,dict):
        return dict(observed=False,expected=False,matches=False)
    observed=_same(answer.get('observed'),example['observed'])
    expected=_same(answer.get('expected'),example['expected'])
    return dict(observed=observed,expected=expected,matches=observed and expected)


def retry_advice(job, task, limit):
    """Expose no private case names, inputs, logs or expected answers in a retry."""
    history=task['history']
    if not history or 'returned' not in history[-1]:
        return None
    last=history[-1]
    if last.get('status')=='CHANGES_REQUESTED' or 'public' not in last:
        return None
    left=limit-task['attempt']+int(task['state']=='BUILDING')
    if task['state']=='BLOCKED':
        left=0
    if last['public']['status']=='PASS':
        if (len(history)>1 and history[-2].get('public',{}).get('status')=='PASS'
                and 'returned' in history[-2] and all(
                    row.get('private',{}).get('status') in ('FAIL','ERROR')
                    for row in history[-2:])):
            change=compare_sources(history[-2]['returned']['files'],last['returned']['files'])
            if change['kind'] in ('IDENTICAL','COSMETIC'):
                return dict(outcome='NO_PROGRESS',change=change,next_action='ESCALATE')
        return dict(outcome='REVIEW_FAILED',next_action='RECHECK_CONTRACT' if left else 'ESCALATE')
    control=last['baseline']
    before=dict(files=job['files'],public=control)
    if len(history)>1:
        previous=history[-2]
        if ('returned' in previous and previous.get('public',{}).get('status') in ('FAIL','ERROR')
                and previous['public'].get('runner_exit')==0):
            before=dict(files=previous['returned']['files'],public=previous['public'])
    after=dict(files=last['returned']['files'],public=last['public'])
    try:
        require(control['suite']==digest(job['public']) and control['source']==digest(job['files']),
                'different public test baseline')
        step=progress(before,after,control=control)
    except (KeyError,TypeError,ValueError):
        return dict(outcome='INCOMPLETE_EVIDENCE',next_action='ESCALATE')
    action=choose(step,remaining=max(0,left))
    if (len(history)>1 and step['outcome']=='NO_PROGRESS' and
            step['change']['kind'] in ('IDENTICAL','COSMETIC')):
        action='ESCALATE'
    return dict(**step,next_action=action)


GUIDANCE={
    'REBUILD_FROM_CONTRACT': ('Prior code resolved no public failure. Start from the contract. '
        'Trace a failing example, identify the first wrong operation and implement a different algorithm.'),
    'TARGET_REMAINING': 'Retain the passing cases and isolate the next failing public example.',
    'RESTORE_PASSING_CASES': 'Restore the lost passing cases before addressing the remaining defect.',
    'RECHECK_CONTRACT': 'Re-derive the implementation from all requirements, including input validation.',
    'ESCALATE': 'Stop automatic generation. The engineering lead must review this case.',
}
