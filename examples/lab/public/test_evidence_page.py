import unittest
from evidence_page import render


class Page(unittest.TestCase):
    def test_filters(self):
        html=render([])
        for name in ['search','status','sort','reset','count']:
            self.assertRegex(html, rf"""id=["']{name}["']""")

    def test_summary(self):
        html=render([dict(id='x',suite='PCM',name='Audio check',status='FAIL',detail='Missing period',ms=8)])
        self.assertIn('Audio check',html)
        self.assertIn('Missing period',html)

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            render([{}])
