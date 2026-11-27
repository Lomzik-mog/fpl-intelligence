import math
import unittest
import xp_model as xm


class TestXP(unittest.TestCase):
    def test_alias(self):
        self.assertEqual(xm.team_alias("C. Palace"), "Crystal Palace")
        self.assertEqual(xm.team_alias("Nottm Forest"), "Nott'm Forest")
        self.assertEqual(xm.team_alias("Man City"), "Man City")

    def test_goal_points(self):
        self.assertEqual(xm.GOAL_PTS, {"GKP": 6, "DEF": 6, "MID": 5, "FWD": 4})
        self.assertEqual(xm.CS_PTS["MID"], 1)
        self.assertEqual(xm.CS_PTS["FWD"], 0)

    def test_appearance(self):
        self.assertAlmostEqual(xm.appearance_points(1.0, 0.9), 2 * 0.9 + 0.1)
        self.assertAlmostEqual(xm.appearance_points(0.5, 0.4), 0.9)
        self.assertIsNone(xm.appearance_points(None, 0.4))

    def test_poisson_cs(self):
        self.assertAlmostEqual(xm.p_clean_sheet(1.2), math.exp(-1.2))
        self.assertIsNone(xm.p_clean_sheet(None))

    def test_lambda_neutral(self):
        L = 1.4
        lh, la = xm.lam_pair(L, L, L, L, L, h=1.0, a=1.0)
        self.assertAlmostEqual(lh, L)
        self.assertAlmostEqual(la, L)

    def test_lambda_strong_home(self):
        L = 1.5
        lh, la = xm.lam_pair(3.0, 0.5, 0.5, 3.0, L)
        self.assertGreater(lh, la)

    def test_per90(self):
        self.assertAlmostEqual(xm.per90(6, 450), 1.2)
        self.assertIsNone(xm.per90(6, 0))


if __name__ == "__main__":
    unittest.main()
