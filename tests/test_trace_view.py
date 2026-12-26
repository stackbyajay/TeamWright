"""No inference, loading external scripts or executing code from responses."""
import json
import unittest

from tools.trace_view import render


class View(unittest.TestCase):
    def test_text_is_data_in_standalone_report(self):
        marker = "</script><img src='file:///tmp/example'>"
        page = render({'quoted':marker})
        self.assertNotIn(marker,page)
        self.assertNotIn('@@EVIDENCE@@',page)
        self.assertEqual(page.count('<script>'),1)
        self.assertEqual(page.count('</script>'),1)
        self.assertIn("default-src 'none'",page)
        value = page.partition('const evidence=')[2].splitlines()[0]
        self.assertEqual(json.loads(value[:-1]),{'quoted':marker})
