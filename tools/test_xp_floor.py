import math
import unittest
try:
    import xp_model as xm
except ImportError:
    from tools import xp_model as xm


class TestFloorPoisson(unittest.TestCase):
    def test_zero_and_none(self):
        self.assertEqual(xm.e_floor_poisson(0.0, 2), 0.0)
        self.assertEqual(xm.e_floor_poisson(None, 3), 0.0)
        self.assertEqual(xm.e_floor_poisson(-1.0, 2), 0.0)

    def test_matches_closed_form_k2(self):
        for lam in (0.3, 0.8, 1.1864, 1.4, 1.949, 2.5, 4.0):
            closed = (lam - (1 - math.exp(-2 * lam)) / 2) / 2
            self.assertAlmostEqual(xm.e_floor_poisson(lam, 2), closed, places=9)

    def test_never_exceeds_linear(self):
        for k in (2, 3):
            for lam in (0.5, 1.0, 2.0, 3.5, 6.0):
                self.assertLess(xm.e_floor_poisson(lam, k), lam / k)

    def test_monotone_in_lambda(self):
        for k in (2, 3):
            vals = [xm.e_floor_poisson(x, k) for x in (0.2, 0.6, 1.2, 2.4, 4.8)]
            self.assertEqual(vals, sorted(vals))

    def test_large_lambda_limit(self):
        lam = 40.0
        self.assertAlmostEqual(xm.e_floor_poisson(lam, 2), (lam - 0.5) / 2, places=6)


if __name__ == "__main__":
    unittest.main()
