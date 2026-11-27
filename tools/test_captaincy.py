import unittest
import pandas as pd
import captaincy as cap


def _xp():
    return pd.DataFrame([
        {"fpl_id": 1, "web_name": "A", "team": "T1", "pos": "MID", "opponents": "X",
         "xP": 5.0, "p_start": 0.9, "p60": 0.8, "xp_cs": 0.5, "ownership": 15, "price": 12.0},
        {"fpl_id": 2, "web_name": "B", "team": "T2", "pos": "DEF", "opponents": "Y",
         "xP": 4.0, "p_start": 0.95, "p60": 0.9, "xp_cs": 3.0, "ownership": 8, "price": 6.0},
        {"fpl_id": 3, "web_name": "C", "team": "T3", "pos": "FWD", "opponents": "Z",
         "xP": 3.5, "p_start": 0.6, "p60": 0.5, "xp_cs": 0, "ownership": 25, "price": 9.0},
        {"fpl_id": 4, "web_name": "D", "team": "T4", "pos": "MID", "opponents": "W",
         "xP": 4.5, "p_start": 0.85, "p60": 0.75, "xp_cs": 0.2, "ownership": 5, "price": 10.0},
    ])


class TestCaptaincy(unittest.TestCase):
    def test_top_by_xp(self):
        d = cap.captaincy(_xp(), min_p_start=0.7, top_n=3)
        self.assertEqual(len(d), 3)
        self.assertEqual(d.iloc[0]["web_name"], "A")  # xP 5.0
        self.assertIn("floor", d.columns)
        self.assertIn("ceiling", d.columns)
        self.assertIn("risk_label", d.columns)

    def test_filters_low_p_start(self):
        d = cap.captaincy(_xp(), min_p_start=0.7, top_n=10)
        self.assertNotIn(3, d["fpl_id"].values if "fpl_id" in d.columns else [])

    def test_risk_def_higher_than_mid(self):
        d = cap.captaincy(_xp(), min_p_start=0.7, top_n=10)
        a_risk = d[d["web_name"] == "A"].iloc[0]["risk"]
        b_risk = d[d["web_name"] == "B"].iloc[0]["risk"]
        self.assertGreater(b_risk, a_risk)  # DEF с CS 3.0 рискованнее MID


class TestDifferentials(unittest.TestCase):
    def test_filters_ownership(self):
        d = cap.differentials(_xp(), max_ownership=20.0, min_p_start=0.5, top_n=10)
        self.assertTrue((d["ownership"] <= 20).all())
        self.assertNotIn("C", d["web_name"].values)  # ownership 25

    def test_diff_score_formula(self):
        d = cap.differentials(_xp(), max_ownership=20.0, min_p_start=0.5, top_n=10)
        row = d[d["web_name"] == "A"].iloc[0]
        expected = 5.0 * (1 - 15/100) * 0.9
        self.assertAlmostEqual(row["diff_score"], expected, places=1)


if __name__ == "__main__":
    unittest.main()
