"""Reproduce the error and convergence study for a unit-length rod."""
import csv
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True  # Keep the evidence inventory unchanged.

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'evidence/lab/candidate'))
from heat_rod import solve


def study():
    # Non-zero endpoints plus one eigenfunction, diffusivity 0.1 and time 1.
    previous=None
    for n in (10,20,40,80,160,320):
        x=[i/n for i in range(n+1)]
        initial=[10+20*y+5*math.sin(math.pi*y) for y in x]
        exact=[10+20*y+5*math.sin(math.pi*y)*math.exp(-.1*math.pi**2) for y in x]
        u=solve(initial,1,.1,1,n)
        error=max(abs(a-b) for a,b in zip(u,exact,strict=True))
        order=math.log2(previous/error) if previous else None
        if previous and not 1.95<order<2.05:
            raise ValueError('refinement failed')
        yield [n,n,u[n//2],exact[n//2],error,order]
        previous=error


if __name__=='__main__':
    out=csv.writer(sys.stdout,lineterminator='\n')
    out.writerow(['intervals','time_steps','midpoint','exact_midpoint','max_abs_error','observed_order'])
    out.writerows(study())
