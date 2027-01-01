"""Optional independent dense NumPy checks for the reviewed solver."""
import os
os.environ["OPENBLAS_NUM_THREADS"]="1"
import math
import random
import statistics
import time
import tracemalloc
import unittest
from fractions import Fraction
from decimal import Decimal
import numpy as np
from pathlib import Path
import sys

sys.dont_write_bytecode = True  # Keep the evidence inventory unchanged.
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'evidence/lab/candidate'))
from heat_rod import solve

def dense(initial,L,a,t,m):
    n=len(initial)-2
    D=np.diag([-2.0]*n)
    for i in range(n-1):
        D[i,i+1]=D[i+1,i]=1.0
    beta=a*t*((n+1)/L)**2/(2*m)
    boundary=np.zeros(n)
    boundary[0]+=initial[0]
    boundary[-1]+=initial[-1]
    # A v[k+1] = B v[k] + 2 beta * boundary
    A=np.eye(n)-beta*D
    B=np.eye(n)+beta*D
    v=np.array(initial[1:-1],dtype=np.float64)
    for _ in range(m):
        v=np.linalg.solve(A,B@v + (2*beta)*boundary)
    return np.array([initial[0],*v,initial[-1]])

def error_grid(n,steps,discrete):
    # Three independent frequencies, superposed on a steady linear profile.
    L=2.5
    a=0.07
    t=0.65
    x=np.linspace(0.0,1.0,n+1)
    A=3.0-8.0*x
    T=A.copy()
    for k,c in [(1,0.8),(2,-0.3),(4,1.45)]:
        shape=np.sin(k*math.pi*x)
        A+=c*shape
        omega=2*n/L*math.sin(k*math.pi/(2*n)) if discrete else k*math.pi/L
        T+=c*shape*math.exp(-a*t*omega**2)
    u=solve(A.tolist(),L,a,t,steps)
    return max(abs(np.array(u)-T))

class IntChild(int): pass
class FloatChild(float): pass

class Heat(unittest.TestCase):
    def test_seeded_dense(self):
        rng=random.Random(73409)
        worst=(0,0)
        errors=[]
        for case in range(240):
            n=rng.choice([1,2,3,5,9,14,20,24,32,47])
            init=[rng.uniform(-10,10) for _ in range(n+2)]
            u=init[:] if case%2 else tuple(init)
            L,a,steps=10**rng.uniform(-2,2),10**rng.uniform(-4,1),rng.choice([1,2,4,7,15,25])
            r=10**rng.uniform(-5,3.5)
            t=r*steps*(L/(n+1))**2/a
            exact=dense(init,L,a,t,steps)
            got=solve(u,L,a,t,steps)
            self.assertIsInstance(got,list)
            self.assertEqual(len(got),n+2)
            self.assertIsNot(got,u)
            self.assertEqual(init,list(u))
            self.assertEqual((got[0],got[-1]),(init[0],init[-1]))
            self.assertTrue(all(type(x) is float and math.isfinite(x) for x in got))
            e=np.max(np.abs(exact-got)).item()
            worst=max(worst,(e,case))
            errors.append(e)
            self.assertLess(e,2e-10, (case,L,a,t,steps,r))
        print(f'dense n=240, seed 73409, max abs difference {worst[0]:.4g} at case {worst[1]}, median {statistics.median(errors):.4g}')

    def test_single_node(self):
        for L,a,t,m in [(2,3,0.25,1),(2,3,1,3),(2,1,1,1),(1.6,1e5,1,100),(1,1,1e-5,100000)]:
            r=a*t/m*(2/L)**2
            u=[-2,1.25,-6]
            target=-4.0+5.25*((1-r)/(1+r))**m
            v=solve(u,L,a,t,m)
            self.assertAlmostEqual(v[1],target,delta=1e-9)

    def test_spatial_refinement(self):
        errors=[error_grid(n,1024,False) for n in (24,48,96,192)]
        ratios=[a/b for a,b in zip(errors,errors[1:])]
        print('spatial abs error',errors,'ratios',ratios)
        self.assertTrue(all(3.75<r<4.25 for r in ratios))

    def test_temporal_refinement(self):
        errors=[error_grid(64,m,True) for m in (4,8,16,32)]
        ratios=[a/b for a,b in zip(errors,errors[1:])]
        print('temporal abs error',errors,'ratios',ratios)
        self.assertTrue(all(3.75<r<4.25 for r in ratios))

    def test_bad(self):
        numeric=[None,1+0j,Decimal('0.5'),Fraction(3,4),float('inf'),float('-inf'),float('nan'),False,True,10**5000,IntChild(4),FloatChild(0.8)]
        cases=[[[],(2,3),None,'1234',iter([1,2,3]),[1]*10002,*([0,x,1] for x in numeric)],
               [*numeric,-0.0,-1,1e-280],[*numeric,-0.0,-1],[*numeric,-1],[*numeric,0,7.0,100001]]
        count=0
        for pos,values in enumerate(cases):
            for j,bad in enumerate(values):
                args=[[4,5,6],1,1,1,1]
                args[pos]=bad
                with self.subTest(pos=pos,j=j):
                    with self.assertRaises(ValueError):
                        solve(*args)
                count+=1
        for u,L,a,t,m in [([0,1,0],1e250,1,1,1),([0,1,0],1,1e-280,1e-280,1),([0,1,0],1,1e200,1e150,1),([0]*203,1,1,1,100000)]:
            with self.subTest(L=L,a=a,t=t,m=m):
                with self.assertRaises(ValueError):
                    solve(u,L,a,t,m)
            count+=1
        print('invalid inputs checked',count)

    def test_zero(self):
        for ini in ([1,2,3],(1,2,1),[1]*10001):
            out=solve(ini,1e-250,1e-250,0,1)
            self.assertEqual(list(ini),out)
            self.assertIsNot(ini,out)
            self.assertTrue(all(type(x) is float for x in out))

    def test_storage(self):
        peaks=[]
        for n in (2500,5000,10000):
            u=[x/n for x in range(n+1)]
            tracemalloc.start()
            v=solve(u,n,1.0,.25,2)
            peak=tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            peaks.append(peak)
            self.assertLess(max(abs(a-b) for a,b in zip(u,v,strict=True)),2e-12)
        print('tracemalloc peak bytes n=2500/5000/10000 intervals',peaks)
        self.assertLess(peaks[-1],6*peaks[0])

    def test_max_work(self):
        t=time.monotonic()
        v=solve([2.0]*8002,8001,.1,.05,2500)
        print('20,000,000 node-steps in',round(time.monotonic()-t,3),'s')
        self.assertLess(max(abs(2-x) for x in v),2e-9)

    def test_representable_dimensionless_coeff(self):
        # Same r=1 despite intermediate overflow/underflow in naïve α*t/L².
        for L,a,t in [(2e-200,1e-200,1e-200),(2e200,1e200,1e200),(2e-150,1e-200,1e-100)]:
            with self.subTest(L=L):
                self.assertAlmostEqual(solve([1.0,0.0,3.0],L,a,t,1)[1],2.0,places=12)

    def test_overflowing_result(self):
        # r=3, mid = 1.5 * average(ends) - .5 * original(mid) => 3e308.
        with self.assertRaises(ValueError): solve([1.5e308,-1.5e308,1.5e308],2,3,1,1)

if __name__=='__main__':
    unittest.main(verbosity=2)
