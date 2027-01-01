"""Public prompts for one archived audio consumer. No test oracle or model access."""


def prompt(task, stage, diagnosis=None):
    common = (task['spec'] + '\nVerified helpers (read only):\n'
              + task['helpers']['peak_pos'] + '\n' + task['helpers']['chunks']
              + '\nFailed consumer:\n' + task['source']
              + '\nMain input: ' + repr(tuple(task['probe']))
              + '\nReturned: ' + repr(task['actual']) + '\nRequired: ' + repr(task['required']))
    if stage == 'repair':
        if diagnosis is None:
            raise ValueError('unverified diagnosis')
        return (common + '\nVerified cause: ' + task['causes'][diagnosis['cause']] +
                f"\nBlock {diagnosis['block']} returned {diagnosis['local']}, "
                f"but its index in samples must be {diagnosis['expected']}."
                '\nFix block_peaks(samples, width) for all valid inputs, including an empty '
                'list and a short last block. Call chunks(samples, width) once and use '
                'peak_pos on every chunk. Keep both helper functions unchanged. '
                'No imports, annotations, markdown or tests. Return ONLY a JSON object '
                'with one key "source" containing the complete block_peaks function, including def.')
    if stage != 'diagnosis':
        raise ValueError('unknown stage')
    if 'trace' in task:
        common += '\nMeasured helper calls on main input:'
        for row in task['trace']:
            common += (f"\nBlock {row['block']} starts at sample {row['start']}, "
                       f"values {row['values']}, peak_pos returned {row['local']}, "
                       f"consumer stored {row['stored']}.")
    choices = '\n'.join(key + ') ' + task['causes'][key] for key in 'ABCD')
    return (common + '\nSelect the cause of the first wrong result:\n' + choices
            + '\nAll indices and block numbers start at zero.'
            + '\nSecond input: ' + repr(tuple(task['test']))
            + '\nReturn ONLY JSON with five keys: cause (letter A to D), '
              'block (first wrong block number on main input), local (peak_pos return '
              'in that block), expected (required original sample index for that block), '
              'probe (correct original sample index of the peak in the LAST block of the '
              'second input). All four numbers must be integers. No code or other text.')
