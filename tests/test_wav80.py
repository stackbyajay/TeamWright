"""Regression and failure controls. No live requests."""
from pathlib import Path
import json
import struct
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from aura import diagnosis65, evaluation57
from tools import demo80, scan_wav as cli, wav80 as w


def chunk(name, data):
    return struct.pack('<4sI',name,len(data))+data+(b'\0' if len(data)%2 else b'')


def fmt(tag=1,n=2,hz=44100,rate=176400,align=4,bits=16):
    return chunk(b'fmt ',struct.pack('<HHIIHH',tag,n,hz,rate,align,bits))


def wave(*chunks):
    content=b'WAVE'+b''.join(chunks)
    return b'RIFF'+struct.pack('<I',len(content))+content


DATA=chunk(b'data',struct.pack('<hhhh',32767,-32768,-32767,0))


class Wave(unittest.TestCase):
    def bad(self, raw):
        with self.assertRaises(ValueError):
            cli.decode(raw)

    def test_signed(self):
        samples,ch,hz=cli.decode(wave(fmt(),DATA))
        self.assertEqual((samples.tolist(),ch,hz),([32767,-32768,-32767,0],2,44100))

    def test_odd_padding(self):
        self.assertEqual(cli.decode(wave(chunk(b'JUNK',b'x'),fmt(),DATA))[0].tolist()[-2],-32767)

    def test_empty(self):
        self.assertEqual(cli.decode(wave(fmt(),chunk(b'data',b'')))[0].tolist(),[])

    def test_partial(self):
        self.bad(wave(fmt(),chunk(b'data',b'\0\0')))

    def test_chunks(self):
        for parts in [(fmt(),),(DATA,fmt()),(fmt(),fmt(),DATA),(fmt(),DATA,DATA),(fmt(),DATA,b'bad')]:
            self.bad(wave(*parts))

    def test_truncated(self):
        good=wave(fmt(),DATA)
        for i in range(len(good)):
            self.bad(good[:i])
        self.bad(wave(fmt(),DATA[:-1]))
        self.bad(good+b'\0')

    def test_pcm_only(self):
        for bad in [fmt(tag=3),fmt(bits=15),fmt(bits=8),fmt(n=0),fmt(n=33),fmt(hz=0),
                    fmt(hz=400000,rate=1600000),fmt(rate=8),fmt(align=2)]:
            self.bad(wave(bad,DATA))

    def test_cap(self):
        with patch.object(cli,'LIMIT',32):
            self.bad(wave(fmt(),DATA))

    def substitute(self, answer):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'sample.wav'
            path.write_bytes(wave(fmt(),DATA))
            with patch.dict('sys.modules',dict(channel_samples=SimpleNamespace(channel_samples=None),
                            rail_frames=SimpleNamespace(rail_frames=None),
                            scan_rails=SimpleNamespace(scan_rails=lambda *args:answer))):
                return cli.analyse(path)

    def test_reject_noninteger(self):
        for i in [True,False,1.0,None]:
            with self.assertRaises(ValueError):
                self.substitute([[i],[]])

    def test_reject_malformed(self):
        for result in [[],[[],[],[]],[(),[]],[[2],[]],[[-1],[]],[[1,0],[]],[[0,0],[]]]:
            with self.assertRaises(ValueError):
                self.substitute(result)

    def test_valid_indices(self):
        self.assertEqual(self.substitute([[0],[0]])['rail_frames'],[[0],[0]])


class Contract(unittest.TestCase):
    def test_diagnose_first(self):
        text=demo80.REFERENCE[w.C]
        self.assertEqual(diagnosis65.validate(text,w.case()['diagnosis']),w.GOLD)
        for key,val in dict(block=1,local=1,cause='A',expected=2,probe=0).items():
            with self.assertRaises(ValueError):
                diagnosis65.validate('DIAGNOSIS = '+json.dumps(dict(w.GOLD,**{key:val})),w.case()['diagnosis'])

    def test_original_public_failures(self):
        sources={k:v for k,v in w.BASE.items() if k!=w.C}
        for k in (w.A,w.B):
            self.assertEqual(evaluation57.public_helper(w.case(),k,sources[k])['status'],'FAIL')
        sources.update({k:demo80.REFERENCE[k] for k in (w.A,w.B)})
        self.assertEqual(evaluation57.public_observations(w.case(),sources)['observations'][w.D]['status'],'FAIL')

    def test_reference(self):
        parts={k:v for k,v in demo80.REFERENCE.items() if k!=w.C}
        self.assertEqual(evaluation57.grade(w.case(),parts)['passed'],15)

    def test_reject_ignoring_helpers(self):
        parts={k:v for k,v in demo80.REFERENCE.items() if k!=w.C}
        parts[w.D]='''def scan_rails(samples, channels):
    rail_frames(channel_samples(samples,channels,0))
    return [[i for i,v in enumerate(samples[k::channels]) if v in [-32768,32767]] for k in range(channels)]
'''
        self.assertNotEqual(evaluation57.grade(w.case(),parts)['status'],'PASS')

    def test_wrong_diagnosis_withholds_consumer(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            files=dict(demo80.REFERENCE,diagnosis='DIAGNOSIS = '+json.dumps(dict(w.GOLD,cause='D')))
            result=demo80.trial(home,files)
            self.assertEqual(result['blocked'],'c')
            self.assertFalse((home/'run/outbox/d-1.json').exists())
            self.assertFalse((home/'product').exists())

    def test_offline_mission(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=demo80.trial(Path(tmp))
            self.assertEqual((result['tasks'],result['rerun'],result['agreement_source']),(4,'PASS','demo_replay'))
