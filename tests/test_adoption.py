"""Release history must survive the next revision of the same milestone."""
from unittest import TestCase

from tools import adoption


class AdoptionRegister(TestCase):
    def setUp(self):
        self.text = (adoption.ROOT/adoption.PATH).read_text()
        self.version = adoption.check()['version']

    def test_current_version_and_coverage(self):
        self.assertGreaterEqual(adoption.check()['items'], len(adoption.REQUIRED))
        with self.assertRaises(ValueError):
            adoption.validate(self.text, '999.0.0')
        with self.assertRaises(ValueError):
            adoption.validate(self.text.replace('| PS1 |','| PS2 |'), self.version)

    def test_stale_and_rewritten_history(self):
        with self.assertRaises(ValueError):
            adoption.validate(self.text, self.version, self.text)
        prior = self.text.replace('97/120 unchanged', 'previous decision')
        with self.assertRaises(ValueError):
            adoption.validate(self.text, self.version, prior)

    def test_same_version_requires_next_revision(self):
        old = adoption.check()['revision']
        new = self.text.replace(f'Revision {old} ·', f'Revision {old+1} ·')
        entry = f'| {self.version} | {old+1} | PS2 unchanged | scope tested | no delta |'
        self.assertEqual(adoption.validate(new+entry+'\n', self.version, self.text)['revision'], old+1)
        with self.assertRaises(ValueError):
            adoption.validate(new+entry.replace(f'| {old+1} |',f'| {old+2} |'), self.version)
