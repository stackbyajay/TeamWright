import unittest
from heat_rod import solve


class Rod(unittest.TestCase):
    def test_center(self):
        self.assertAlmostEqual(solve([0,1,0],2,1,0.5,1)[1],1/3,places=12)

    def test_fixed_boundaries(self):
        result=solve([10,10,30],2,1,1,1)
        self.assertEqual(result,[10,20,30])

    def test_bad_step(self):
        with self.assertRaises(ValueError):
            solve([0,1,0],1,1,1,False)
