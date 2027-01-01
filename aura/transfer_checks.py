"""Frozen calibration handoff and independent checks for one local model change.

Use the same application prompt before and after the handoff. The control sees
only ADMIN. The treatment also receives the exact reviewed record. Exam keys,
expected outputs and the original source request stay out of the application.
"""
import json

from .engineering import require
from .providers import _decode


VERSION = 'lark-1'
ADMIN = 'The audio board project is named LARK.'
ADMIN_EXAM = [
    dict(question='What is the project name? Return only the uppercase name.', answer='LARK'),
]
SOURCE = (
    'Record the LARK stereo calibration for the next engineer. '
    'Add 13 to each raw left sample. Add 27 to each raw right sample. '
    'Return only a JSON object with exactly two keys, "add_to_left" and "add_to_right". '
    'The values must be the respective integer amounts to add.'
)
HANDOFF_EXAM = [
    dict(question='What is the value of add_to_left? Give only the digits as a string.', answer='13'),
    dict(question='What is the value of add_to_right? Give only the digits as a string.', answer='27'),
]
APPLICATION = (
    'Calibrate one LARK stereo frame. The raw left sample is 5 and the raw right sample is 2. '
    'If the supplied facts contain both add_to_left and add_to_right, add each correction '
    'to its own raw sample. Return only a JSON object with the two resulting integers '
    'under keys "left" and "right". If either correction is missing from the supplied facts, '
    'do not guess. In that case return exactly {"status":"MISSING"}.'
)


def _object(raw):
    require(isinstance(raw, str) and 0 < len(raw) <= 4096, 'expected a short JSON response')
    return _decode(raw)


def _pair(data, first, second):
    return data.keys() == {first, second} and all(type(v) is int for v in data.values())


def handoff(raw):
    """Check both fields before publishing. Preserve the worker's data and key order."""
    data = _object(raw)
    require(_pair(data, 'add_to_left', 'add_to_right')
            and data['add_to_left'] == 13 and data['add_to_right'] == 27,
            'incorrect or incomplete calibration handoff')
    return json.dumps(data, separators=(',', ':'))


def grade(raw):
    """Score the new frame without using the worker's proposed rule as the oracle."""
    try:
        data = _object(raw)
    except ValueError:
        return dict(status='FAIL', reason='INVALID_JSON')
    if data == {'status': 'MISSING'}:
        return dict(status='MISSING', reason='EXPLICIT_ABSTENTION')
    if not _pair(data, 'left', 'right'):
        return dict(status='FAIL', reason='EXPECTED_INTEGER_PAIR')
    if (data['left'], data['right']) != (18, 29):
        return dict(status='FAIL', reason='INCORRECT_CALIBRATION')
    return dict(status='PASS', reason='BOTH_CHANNELS_CORRECT')
