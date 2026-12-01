import math
import unittest
import pandas as pd
try:
    import xp_model as xm
except ImportError:
    from tools import xp_model as xm


class TestDGW(unittest.TestCase):
    def test_dgw_greater_than_single(self):
        """DGW should give more xP than Single GW with same p60"""
        elements = {1: {"web_name": "Test", "element_type": 2, "team": 10, "minutes": 900,
                        "saves": 0, "yellow_cards": 0, "red_cards": 0,
                        "expected_goals": 0.5, "expected_assists": 0.3}}
        team_names = {10: "A", 20: "B", 30: "C"}
        ms_p = pd.DataFrame(columns=["Player", "xG", "Open-Play xGA", "SP xGA"])
        ms_t = pd.DataFrame({"Team": ["A", "B", "C"],
                             "xG (11v11)": [1.5, 1.2, 1.0],
                             "xGA (11v11)": [1.2, 1.5, 1.0]})
        pmap = pd.DataFrame(columns=["fpl_id", "ms_name"])
        
        # Single GW
        fixtures_single = [{"team_h": 10, "team_a": 20}]
        mins_single = {1: {"expected_minutes_gw": 90.0, "start_prob": 0.9, "start60_prob": 0.6}}
        rows_single = xm.compute_xp_rows(elements, team_names, fixtures_single, ms_p, ms_t, pmap, mins_single)
        
        # DGW (2 matches)
        fixtures_dgw = [{"team_h": 10, "team_a": 20}, {"team_h": 30, "team_a": 10}]
        mins_dgw = {1: {"expected_minutes_gw": 180.0, "start_prob": 0.9, "start60_prob": 0.6}}
        rows_dgw = xm.compute_xp_rows(elements, team_names, fixtures_dgw, ms_p, ms_t, pmap, mins_dgw)
        
        # DGW xp_cs should be greater than Single (not halved!)
        self.assertGreater(rows_dgw[0]["xp_cs"], rows_single[0]["xp_cs"])
        # DGW total xP should be greater than Single
        self.assertGreater(rows_dgw[0]["xP"], rows_single[0]["xP"])


if __name__ == "__main__":
    unittest.main()
