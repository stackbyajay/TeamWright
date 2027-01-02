import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from period_report import main


class Command(unittest.TestCase):
    def test_write_result(self):
        with TemporaryDirectory() as folder:
            source, target = Path(folder) / 'trace', Path(folder) / 'report'
            source.write_text('source')
            target.write_text('old')
            status = main([str(source), str(target)], str.upper, lambda x: {'value': x})
            self.assertEqual(status, 0)
            self.assertEqual(target.read_bytes(), b'{"value":"SOURCE"}\n')
