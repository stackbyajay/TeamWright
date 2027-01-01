import base64
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

from aura.engineering import ROOT
from tools.recover_capture import recover


def stream(rows, **config):
    header = dict(start=65535, count=2, channels=1, frames_per_packet=1, sample_rate=44100)
    packets = [dict(seq=n,data=base64.b64encode(payload).decode()) for n,payload in rows]
    return io.BytesIO(b''.join((json.dumps(x)+'\n').encode() for x in [header|config,*packets]))


class CaptureCLI(unittest.TestCase):
    def test_signed_and_lost(self):
        data, report = recover(stream([(0,bytes.fromhex('000080'))]),1)
        self.assertEqual(report['erased_intervals'],[(0,1)])
        self.assertEqual(report['channels'],[dict(peak=8388608,rms=8388608.0,clipped=1)])
        with wave.open(io.BytesIO(data),'rb') as wav:
            self.assertEqual(wav.getparams()[:4],(1,3,44100,2))

    def test_simulated_big_endian(self):
        with patch.object(sys,'byteorder','big'):
            data,_ = recover(stream([(0,b'abc')]),1)
            self.assertEqual(data[44:],bytes(3)+b'abc')

    def test_input_errors(self):
        valid = stream([]).read()
        for bad in [b'', b'{}', valid+b'{"seq":0,"data":"%%"}',valid+b'123',
                    valid+b'{"seq":0,"seq":1,"data":"YWJj"}',valid+b' '*140001,
                    valid+b'{"seq":0,"data":false}',valid+b'{"missing":1}',
                    stream([(0,b'abc'),(0,b'xyz')]).read()]:
            with self.assertRaises(ValueError):
                recover(io.BytesIO(bad),2)

    def test_demo_and_recapture(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'demo'
            def run(*args):
                return subprocess.run([sys.executable,'-B',ROOT/'tools/recover_capture.py',*args],
                                      cwd=tmp,capture_output=True,timeout=20)
            first = run('--demo',out)
            self.assertEqual(first.returncode,0,first.stderr)
            report = json.loads(first.stdout)
            self.assertEqual((report['frames'],report['valid_frames']),(96000,95808))
            self.assertEqual(report['erased_intervals'],[[0,48],[25680,25776],[95952,96000]])
            self.assertEqual(report['demo_reference'],'PASS')
            copy = Path(tmp)/'recovered'
            capture = out/'packets.jsonl'
            self.assertEqual(run('--input',capture,copy).returncode,0)
            self.assertEqual((out/'recovered.wav').read_bytes(),(copy/'recovered.wav').read_bytes())
            self.assertNotEqual(run('--input',capture,copy).returncode,0)
            bad = Path(tmp)/'excessive'
            self.assertNotEqual(run('--input',capture,'--max-gap','1',bad).returncode,0)
            self.assertFalse(bad.exists())

    def test_failed_write_allows_retry(self):
        from tools.recover_capture import save
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'export'
            original = Path.open
            def broken(path, *args, **kwargs):
                if path.name=='metrics.json':
                    raise OSError('simulated write failure')
                return original(path,*args,**kwargs)
            with patch.object(Path,'open',broken),self.assertRaisesRegex(OSError,'simulated'):
                save(output,b'abc',{})
            self.assertFalse(output.exists())
            save(output,b'abc',{})
            self.assertTrue((output/'metrics.json').exists())
            with self.assertRaises(FileExistsError):
                save(output,b'def',{})
            self.assertEqual((output/'recovered.wav').read_bytes(),b'abc')
