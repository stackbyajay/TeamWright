"""Offline regression cases for exact Python and JSON transport."""
import json
import unittest
from unittest.mock import Mock, call

from aura import envelopes, providers


class Envelope(unittest.TestCase):
    def test_plain_preserves_raw_content(self):
        for text in ('    return 2\n', '\r\n x \r\n', '{"u":"ఇంజనీర్"}\n'):
            self.assertEqual(envelopes.split(text,'python'),('PLAIN',text))

    def test_preserve_interior_and_line_endings(self):
        for lang in ('python','json'):
            for label in ('',lang):
                for nl in ('\n','\r\n'):
                    for end in ('','\n','\r\n'):
                        inside = nl + '    # ఆడియో  ' + nl + '\treturn True \n' + nl
                        text = '```'+label+nl+inside+'```'+end
                        status, payload = envelopes.split(text,lang)
                        self.assertEqual(status,'FENCED')
                        self.assertEqual(payload.encode(),inside.encode())

    def test_ambiguous_or_mixed_responses_are_rejected(self):
        plain='    return 0\n'
        block='```python\n'+plain+'```'
        for text in ('', '  \r\n', '```\n```', '```\n  \r\n```', ' '+block, block+' ',
                     '\n'+block, block+'\n\n', 'Try this\n'+block, block+'\nDone.',
                     block+'\n'+block, '```\n'+block+'\n```', '```\n```\n'+plain+'```',
                     '```\n'+plain+' ```', '```\n'+plain+'```x', '```py\n'+plain+'```',
                     '```python \n'+plain+'```','```json\n'+plain+'```', '```python\n'+plain,
                     '```PYTHON\n'+plain+'```','~~~\n'+plain+'~~~','````\n'+plain+'````',
                     '```\n    # ~~~\n```', '```\n    # ```\n```',plain+'```', 'x```y'):
            with self.subTest(raw=text):
                self.assertEqual(envelopes.split(text,'python'),('REFUSED', None))

    def test_invalid_type_language_encoding_and_limits(self):
        for raw in [None, 0, {}, b'hi', '\ud800', 'a'*(2**20+1),'é'*(2**19+1)]:
            self.assertEqual(envelopes.split(raw,'json'),('REFUSED',None))
        for lang in (None, 'Python', 'javascript', ''):
            self.assertEqual(envelopes.split('{}',lang),('REFUSED',None))
        self.assertEqual(envelopes.split('é'*(2**19),'json')[0],'PLAIN')

    def test_strict_json_first_even_for_literals_with_markdown(self):
        obj={'code':'```python\nfoo\n```', 'more':'~~~'}
        text=json.dumps(obj)
        decoder=Mock(wraps=providers._decode)
        self.assertEqual(envelopes.decode_object(text,decoder),obj)
        decoder.assert_called_once_with(text)

    def test_json_retry_only_on_a_whole_outer_block(self):
        for label in ('', 'json'):
            decoder=Mock(wraps=providers._decode)
            inner='  {"x":1} \r\n'
            text='```'+label+'\r\n'+inner+'```\n'
            self.assertEqual(envelopes.decode_object(text,decoder),{'x':1})
            self.assertEqual(decoder.call_args_list,[call(text),call(inner)])
        block='```json\n{}\n```'
        for text in ('{}{}', '{"x":', 'Here is JSON: {}', block+' extra',
                     'comment\n'+block,block+'\n'+block,'```python\n{}\n```'):
            decoder=Mock(wraps=providers._decode)
            with self.assertRaises(ValueError):
                envelopes.decode_object(text,decoder)
            decoder.assert_called_once_with(text)

    def test_invalid_inner_content_is_never_fixed(self):
        for inside in ('[]', 'null', '"{}"', '{"x":1,"x":2}', '{"x":NaN}', '{} {}',
                       '{"k":', 'comment\n{}', '{}\nsummary'):
            decoder=Mock(wraps=providers._decode)
            text='```json\n'+inside+'\n```'
            with self.assertRaises(ValueError):
                envelopes.decode_object(text,decoder)
            self.assertEqual(decoder.call_count,2)
        with self.assertRaises(ValueError):
            envelopes.decode_object('[]',json.loads)
        decoder=Mock(side_effect=RuntimeError)
        with self.assertRaises(RuntimeError):
            envelopes.decode_object('```json\n{}\n```',decoder)
        self.assertEqual(decoder.call_count,1)
