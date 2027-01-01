"""Control the supplemental policy without a model, files from live runs or a private oracle."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import trial60 as t
from tests.test_duel60 import RUNS, BLOCKS, ERROR, reply

path=Path(__file__).resolve().parents[1]/'tools'/'clean_rewrite60.py'
spec=importlib.util.spec_from_file_location('clean_rewrite60',path)
fresh=importlib.util.module_from_spec(spec)
spec.loader.exec_module(fresh)

class Clean(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.send=self.enterContext(patch.object(t.wire,'request'))
        self.enterContext(patch.object(t.comparison,'_identity'))
        self.send.side_effect=[reply(ERROR,draft=True),reply(BLOCKS.replace('a<b','a>b'),draft=True),
                               reply(RUNS),reply(RUNS),reply(BLOCKS),reply(BLOCKS)]
        self.draft=root/'draft'
        self.pair=root/'pair'
        self.folder=root/'fresh'
        ref=t.batch(self.draft,t.seed,approval=t.permit(self.draft,t.seed()))[0]['closure']
        prior,_,_=fresh.duel.prepare(self.draft,ref)
        self.previous=prior()
        receipt=t.batch(self.pair,prior,approval=t.permit(self.pair,self.previous))[0]
        self.args=(self.draft,ref,self.pair,receipt['closure'])

    def test_only_code_hidden(self):
        build,files,_=fresh.prepare(*self.args)
        plan=build()
        self.assertEqual(plan['schedule'],['blocks-fresh','runs-fresh'])
        for name in t.NAMES:
            msg=self.previous['prompts'][name+'-rewrite']
            src=files[name+'.py']
            fresh_msg=plan['prompts'][name+'-fresh']
            self.assertNotIn(src,fresh_msg)
            self.assertEqual(msg.replace('Failed source:\n'+src+'\n',''),fresh_msg)
        self.assertEqual(self.previous['limit'],plan['limit'])

    def test_foreign_prior_receipt(self):
        with self.assertRaisesRegex(ValueError,'unknown closure'):
            fresh.prepare(*self.args[:3],self.args[1])
        self.assertEqual(self.send.call_count,6)

    def test_no_mutation_or_reissue(self):
        build,_,_=fresh.prepare(*self.args)
        self.send.side_effect=[reply(BLOCKS),reply(RUNS)]
        proof=fresh.collect(*self.args,self.folder,t.permit(self.folder,build()))
        result=fresh.verify(*self.args,self.folder,proof['closure'])
        self.assertEqual(self.send.call_count,8)
        self.assertEqual(result['arm']['selected'],{'runs.py':RUNS,'blocks.py':BLOCKS})
        self.assertEqual(result['paired'],self.args[-1])
        self.assertEqual(t.records.checksum(self.pair/'closed.json'),self.args[-1])
