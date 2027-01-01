"""Local paired prompts. This module contains no grade keys or private cases."""


def prompt(task, stage, verified=None):
    numbered = '\n'.join(f'{i}|{line}' for i, line in enumerate(task['source'].splitlines(), 1))
    state = task['state']
    probe = task['probe']
    common = (task['spec'] + '\n' + numbered + '\nMain input: ' + repr(tuple(probe))
              + '\nActual output: ' + repr(task['actual'])
              + '\nRequired output: ' + repr(task['required']))
    if stage == 'repair':
        if verified is None:
            raise ValueError('unverified diagnosis')
        return (common + f"\nVerified fault on line {verified['line']}: "
                + task['causes'][verified['cause']] +
                f"\nAfter tick {verified['tick']} (zero-based), {state} was "
                f"{verified['observed']} but should be {verified['expected']}."
                '\nFix the function for all valid inputs. Keep its name and parameters. '
                'Return a new list of integers. Do not mutate inputs. Plain Python only. '
                'No imports, annotations, tests, helpers or markdown. Return ONLY a JSON '
                'object with one key "source" containing the complete function including def.')
    if stage != 'diagnosis':
        raise ValueError('unknown stage')
    extra = []
    for key in 'PQR':
        text = f'{key} {tuple(task["checks"][key])}'
        if 'measurements' in task:
            result = task['measurements'][key]
            text += (f' | output {result["status"]} | actual {result["actual"]}'
                     f' | required {result["required"]}')
        extra.append(text)
    choices = '\n'.join(k + ') ' + task['causes'][k] for k in 'ABCD')
    return (common + '\nExtra inputs (separate runs):\n' + '\n'.join(extra)
            + '\nFind the one faulty line and choose its cause:\n' + choices
            + f'\nFor the MAIN input, find the FIRST tick where {state} is wrong at the '
            f'end of the iteration. The output may still be correct. Compare {state}, '
            'not the output. Count ticks from zero and source lines from one. '
            'Return ONLY JSON with exactly five keys: line (integer), cause (A, B, C or D), '
            f'tick (integer), observed (actual {state}, integer), expected (correct {state}, integer).')
