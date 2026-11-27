import unittest
import forecast_backtest as fb


def _snap():
    return {"players": [
        {"fpl_id": 1, "position": "MID", "target_fixture_count": 1,
         "own_model": {"expected_minutes_gw": 80, "expected_points_gw": 5},
         "sideline_quant": {"available": True, "expected_minutes_gw": 85, "xp_gw": 4}},
        {"fpl_id": 2, "position": "DEF", "target_fixture_count": 1,
         "own_model": {"expected_minutes_gw": 90, "expected_points_gw": 3},
         "sideline_quant": {"available": True, "expected_minutes_gw": 90, "xp_gw": 3}},
        {"fpl_id": 3, "position": "FWD", "target_fixture_count": 1,
         "own_model": {"expected_minutes_gw": 70},
         "sideline_quant": {"available": True, "expected_minutes_gw": 75, "xp_gw": 5}},
    ]}


def _act():
    return {1: {"actual_minutes_gw": 90, "actual_points_gw": 6},
            2: {"actual_minutes_gw": 90, "actual_points_gw": 2},
            3: {"actual_minutes_gw": 60, "actual_points_gw": 5}}


class TestPointsMetrics(unittest.TestCase):
    def test_rows_carry_points(self):
        rows = fb.join_rows(_snap(), _act())
        r = {x["fpl_id"]: x for x in rows}
        self.assertEqual(r[1]["own_expected_points"], 5)
        self.assertEqual(r[1]["sq_expected_points"], 4)
        self.assertEqual(r[1]["actual_points_gw"], 6)
        self.assertIsNone(r[3]["own_expected_points"])

    def test_points_known_numbers(self):
        b = fb.compute_block(fb.join_rows(_snap(), _act()))
        own = b["points"]["own"]           # errs -1,+1
        self.assertEqual(own["n"], 2)
        self.assertAlmostEqual(own["mae"], 1.0, places=3)
        self.assertAlmostEqual(own["bias"], 0.0, places=3)
        sq = b["points"]["sideline_quant"]  # errs -2,+1,0
        self.assertEqual(sq["n"], 3)
        self.assertAlmostEqual(sq["mae"], 1.0, places=3)
        self.assertAlmostEqual(sq["bias"], -1 / 3, places=3)
        self.assertEqual(b["counts"]["points_intersection"], 2)
        self.assertAlmostEqual(b["points"]["sideline_quant_intersection"]["mae"], 1.5, places=3)

    def test_missing_actual_points_excluded(self):
        act = _act()
        act[1] = {"actual_minutes_gw": 90}   # no points
        b = fb.compute_block(fb.join_rows(_snap(), act))
        self.assertEqual(b["points"]["own"]["n"], 1)   # only id2


if __name__ == "__main__":
    unittest.main()
