"""Recipient checks on the actual production bundle format."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
import hashlib
import io

from aura import application, recipient
from aura.engineering import digest

CODE='''import sys
from pathlib import Path
src,dst=map(Path,sys.argv[1:])
data=src.read_text()
if not data.isalpha():
    print("expected letters",file=sys.stderr)
    sys.exit(2)
dst.write_text(data[::-1])
'''
APP=dict(entrypoint='word.py',usage='Reverse alphabetic input.',
         cases=[dict(name='success',input='abc',output='cba'),dict(name='reject',input='1',output=None)])
EXTRA=[dict(name='new',input='XYZw',output='wZYX'),dict(name='bad',input='a b',output=None)]


def fixture(root,code=CODE):
    source={'word.py':code}
    package=application._bundle(APP,source,dict(status='READY_FOR_REVIEW',entrypoint='word.py',
                        source=digest(source),contract=digest(APP),test_methods=3,audit='PASS',
                        command_runs=4,witnesses={},agreement_source='fixture'))
    archive=root/'delivery.zip'
    archive.write_bytes(package)
    request=dict(archive_sha256=hashlib.sha256(package).hexdigest(),source=digest(source),
                 contract=APP,recipient_cases=EXTRA)
    return archive,request


class Recipient(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.archive,self.expected=fixture(self.root)

    def test_actual_recipient_workflow(self):
        r=recipient.verify(self.archive,self.expected,trusted=True)
        self.assertEqual(r['status'],'PASS')
        self.assertEqual(r['command_runs'],{'public':4,'recipient':4})

    def test_no_implicit_trust_or_repeated_public_examples(self):
        with patch.object(application,'_run') as run:
            with self.assertRaises(ValueError):
                recipient.verify(self.archive,self.expected)
            with self.assertRaises(ValueError):
                recipient.verify(self.archive,dict(self.expected,recipient_cases=APP['cases']),trusted=True)
            run.assert_not_called()

    def test_wrong_independent_pins(self):
        with patch.object(application,'_run') as run:
            for pin in ('source','archive_sha256'):
                with self.subTest(pin=pin),self.assertRaises(ValueError):
                    recipient.verify(self.archive,dict(self.expected,**{pin:'0'*64}),trusted=True)
            run.assert_not_called()

    def test_broken_package_consistent_hashes_but_wrong_unseen_output(self):
        archive,expected=fixture(self.root,CODE.replace('data[::-1]',"('cba' if data=='abc' else data)"))
        with self.assertRaisesRegex(ValueError,'recipient command failed'):
            recipient.verify(archive,expected,trusted=True)

    def test_unsafe_member_refused_before_code(self):
        buf=io.BytesIO()
        with ZipFile(self.archive) as old, ZipFile(buf,'w') as new:
            for n in old.namelist():
                new.writestr(n,old.read(n))
            new.writestr('../external.py','x')
        raw=buf.getvalue()
        with patch.object(application,'_run') as run,self.assertRaises(ValueError):
            recipient.inspect(raw,dict(self.expected,archive_sha256=hashlib.sha256(raw).hexdigest()))
        run.assert_not_called()

    def test_tampered_checker_refused(self):
        buf=io.BytesIO()
        with ZipFile(self.archive) as old, ZipFile(buf,'w') as new:
            for n in old.namelist():
                new.writestr(n,b'print("PASS")' if n=='check_delivery.py' else old.read(n))
        raw=buf.getvalue()
        with self.assertRaises(ValueError):
            recipient.inspect(raw,dict(self.expected,archive_sha256=hashlib.sha256(raw).hexdigest()))
