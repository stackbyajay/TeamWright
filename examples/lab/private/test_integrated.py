import math
import unittest
from evidence_page import render
from heat_rod import solve


class Report(unittest.TestCase):
    def test_publish_measured_error(self):
        n=32
        u=[math.sin(math.pi*i/n) for i in range(n+1)]
        observed=solve(u,1,.1,1,64)
        error=abs(observed[n//2]-math.exp(-.1*math.pi**2))
        row=dict(id='thermal-32',name='Midpoint 32',suite='Thermal',ms=None,
                 status='PASS' if error<.0005 else 'FAIL',detail=f'Measured error {error:.8f}')
        page=render([row])
        self.assertEqual(row['status'],'PASS')
        self.assertIn(row['detail'],page)
