import math
import unittest
import random
from heat_rod import solve


def example(n):
    x=[i/n for i in range(n+1)]
    initial=[7+5*y+math.sin(math.pi*y) for y in x]
    final=solve(initial,2,.6,.4,n)
    target=[7+5*y+math.exp(-.06*math.pi**2)*math.sin(math.pi*y) for y in x]
    return max(abs(a-b) for a,b in zip(final,target,strict=True))


class Thermal(unittest.TestCase):
    def test_exact_and_convergence(self):
        a,b,c=[example(n) for n in (20,40,80)]
        self.assertLess(c,5e-5)
        self.assertTrue(3.8<a/b<4.2 and 3.8<b/c<4.2)

    def test_discrete_modes(self):
        for n,k,steps in [(8,1,1),(11,10,3),(6,3,4),(22,15,70)]:
            shape=[math.sin(math.pi*k*i/n) for i in range(n+1)]
            r=.4*.07/steps*(n/2)**2
            z=2*r*math.sin(math.pi*k/(2*n))**2
            gain=((1-z)/(1+z))**steps
            temperatures=solve(shape,2,.4,.07,steps)
            self.assertLess(max(abs(a*gain-b) for a,b in zip(shape,temperatures,strict=True)),2e-12)

    def test_balance_every_node(self):
        rng=random.Random(119)
        for n in range(2,43):
            u=[rng.uniform(-2,2) for _ in range(n+1)]
            copy=list(u)
            v=solve(u,1.5,.1,.008,1)
            r=.008*.1*(n/1.5)**2
            self.assertEqual(u,copy)
            self.assertEqual([v[0],v[-1]],[u[0],u[-1]])
            self.assertTrue(all(type(x) is float for x in v))
            for i in range(1,n):
                d=lambda x:x[i-1]-2*x[i]+x[i+1]
                self.assertAlmostEqual(v[i]-u[i],r*(d(u)+d(v))/2,places=11)

    def test_linear_equilibrium(self):
        u=[2+7*i for i in range(9)]
        v=solve(tuple(u),.02,1,2,100)
        self.assertLess(max(abs(a-b) for a,b in zip(u,v,strict=True)),1e-8)

    def test_zero_time(self):
        u=[1,-8,3]
        v=solve(u,1,1,0,1)
        self.assertEqual(v,u)
        self.assertIsNot(v,u)
        self.assertTrue(all(type(x) is float for x in v))

    def test_invalid(self):
        for i,bad in enumerate([[None,[1,2],[0]*10002,[1,False,2],[1,math.nan,1],[0,'2',3]],
                                [0,-2,False,math.inf,1e-300],[False,math.nan,0,-1],
                                [-1,True,'1',math.inf],[1.0,True,0,100001]]):
            for value in bad:
                args=[[0,1,0],1,1,.5,1]
                args[i]=value
                with self.assertRaises(ValueError):
                    solve(*args)
        with self.assertRaises(ValueError):
            solve([0]*10001,1,1,1,3000)

    def test_long_rod(self):
        n=10000
        v=solve([0]+[1]*(n-1)+[0],n,1,.5,5)
        self.assertEqual(len(v),n+1)
        self.assertTrue(0<v[1]<1 and abs(v[n//2]-1)<1e-10)
