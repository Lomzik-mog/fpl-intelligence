import json
import tempfile
import unittest
from pathlib import Path
import forecast_actuals as fa


def _live(tmp, stats):
    d = Path(tmp)
    (d / "history").mkdir(parents=True, exist_ok=True)
    (d / "history" / "live_gw10.json").write_text(json.dumps(
        {"elements": [{"id": 1, "stats": stats, "explain": []}]}), encoding="utf-8")
    return d


class TestPointsFields(unittest.TestCase):
    def test_points_extracted(self):
        stats = {"minutes": 90, "starts": 1, "total_points": 7, "goals_scored": 1,
                 "assists": 0, "clean_sheets": 0, "bonus": 2, "bps": 30, "saves": 0,
                 "goals_conceded": 1, "yellow_cards": 0, "red_cards": 0,
                 "penalties_saved": 0, "penalties_missed": 0, "own_goals": 0,
                 "defensive_contribution": 9, "clearances_blocks_interceptions": 7,
                 "tackles": 2, "recoveries": 5,
                 "expected_goals": "0.55", "expected_assists": "0.10",
                 "expected_goals_conceded": "1.20"}
        with tempfile.TemporaryDirectory() as tmp:
            d = _live(tmp, stats)
            doc = fa.build_gw_actuals(d, 10)
            r = doc["players"][0]
            self.assertEqual(r["actual_points_gw"], 7)
            self.assertEqual(r["actual_goals_gw"], 1)
            self.assertEqual(r["actual_bonus_gw"], 2)
            self.assertEqual(r["actual_defcon_gw"], 9)
            self.assertAlmostEqual(r["actual_xg_gw"], 0.55)
            self.assertAlmostEqual(r["actual_xgc_gw"], 1.2)
            self.assertEqual(r["actual_minutes_gw"], 90)

    def test_missing_points_are_none_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _live(tmp, {"minutes": 0, "starts": 0})
            r = fa.build_gw_actuals(d, 10)["players"][0]
            self.assertIsNone(r["actual_points_gw"])
            self.assertIsNone(r["actual_xg_gw"])

    def test_nan_and_bool_rejected(self):
        out = fa._points_fields({"total_points": float("nan"), "bonus": True,
                                 "expected_goals": "abc"})
        self.assertIsNone(out["actual_points_gw"])
        self.assertIsNone(out["actual_bonus_gw"])
        self.assertIsNone(out["actual_xg_gw"])


if __name__ == "__main__":
    unittest.main()
