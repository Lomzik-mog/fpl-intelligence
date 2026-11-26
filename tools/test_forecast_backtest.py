"""Unit-тесты Этапа 4: метрики на известных числах, пересечение, None, DGW, выбор снимка."""
import json
import math
import tempfile
import unittest
from pathlib import Path

import forecast_backtest as fb


class TestMetrics(unittest.TestCase):
    def test_minutes_known_numbers(self):
        pairs = [(10, 12), (20, 18), (30, 33)]  # ошибки: -2, +2, -3
        m = fb.minutes_metrics(pairs)
        self.assertEqual(m["n"], 3)
        self.assertAlmostEqual(m["mae"], 7 / 3, places=3)
        self.assertAlmostEqual(m["rmse"], math.sqrt(17 / 3), places=3)
        self.assertAlmostEqual(m["bias"], -1.0, places=3)

    def test_start_known_numbers(self):
        pairs = [(0.8, 1), (0.5, 0), (0.2, 0)]
        s = fb.start_metrics(pairs)
        self.assertAlmostEqual(s["brier"], 0.11, places=3)
        self.assertAlmostEqual(s["bias"], 0.5 / 3, places=3)

    def test_empty_returns_none_not_zero(self):
        self.assertIsNone(fb.minutes_metrics([])["mae"])
        self.assertIsNone(fb.start_metrics([])["brier"])

    def test_num_rejects_nan_bool_str(self):
        self.assertIsNone(fb._num(float("nan")))
        self.assertIsNone(fb._num(True))
        self.assertIsNone(fb._num("abc"))
        self.assertEqual(fb._num(90), 90.0)


class TestJoinAndIntersection(unittest.TestCase):
    def setUp(self):
        self.snap = {"target_gw": 12, "is_pre_match": True, "players": [
            {"fpl_id": 1, "position": "MID", "target_fixture_count": 1,
             "expected_minutes_gw": 80, "start_prob_any_gw": 0.9},
            {"fpl_id": 2, "position": "DEF", "target_fixture_count": 1,
             "expected_minutes_gw": 90, "start_prob_any_gw": 0.95,
             "sideline_quant": {"sq_e_mins_gw": 85, "sq_p_start_mean": 0.9}},
            {"fpl_id": 3, "position": "FWD", "target_fixture_count": 1,
             "expected_minutes_gw": 70, "start_prob_any_gw": 0.8,
             "sideline_quant": {"sq_e_mins_gw": 75, "sq_p_start_mean": 0.85}},
            {"fpl_id": 4, "position": "GKP", "target_fixture_count": 1,
             "sideline_quant": {"sq_e_mins_gw": 90, "sq_p_start_mean": 0.99}},
        ]}
        self.actuals = {
            1: {"actual_minutes_gw": 90, "actual_starts_gw": 1, "actual_any_start_gw": 1},
            2: {"actual_minutes_gw": 90, "actual_starts_gw": 1, "actual_any_start_gw": 1},
            3: {"actual_minutes_gw": 60, "actual_starts_gw": 1, "actual_any_start_gw": 1},
            4: {"actual_minutes_gw": 90, "actual_starts_gw": 1, "actual_any_start_gw": 1},
        }

    def test_fair_intersection(self):
        rows = fb.join_rows(self.snap, self.actuals)
        block = fb.compute_block(rows)
        c = block["counts"]
        self.assertEqual(c["own_minutes_valid"], 3)
        self.assertEqual(c["sq_minutes_valid"], 3)
        self.assertEqual(c["minutes_intersection"], 2)
        self.assertAlmostEqual(block["minutes"]["own_intersection"]["mae"], 5.0, places=3)
        self.assertAlmostEqual(block["minutes"]["sideline_quant_intersection"]["mae"], 10.0, places=3)

    def test_none_and_out_of_range_excluded(self):
        snap = {"players": [
            {"fpl_id": 1, "expected_minutes_gw": None, "start_prob_any_gw": 1.5},
            {"fpl_id": 2, "expected_minutes_gw": float("nan"), "start_prob_any_gw": 0.5},
        ]}
        actuals = {1: {"actual_minutes_gw": 90, "actual_any_start_gw": 1},
                   2: {"actual_minutes_gw": 90, "actual_any_start_gw": 1}}
        rows = fb.join_rows(snap, actuals)
        block = fb.compute_block(rows)
        self.assertEqual(block["counts"]["own_minutes_valid"], 0)
        self.assertEqual(block["counts"]["own_start_valid"], 1)

    def test_double_gw_uses_any_start(self):
        snap = {"players": [{"fpl_id": 9, "position": "MID", "target_fixture_count": 2,
                             "expected_minutes_gw": 170, "start_prob_any_gw": 0.9}]}
        actuals = {9: {"actual_minutes_gw": 180, "actual_starts_gw": 2, "actual_any_start_gw": 1}}
        rows = fb.join_rows(snap, actuals)
        self.assertEqual(rows[0]["gw_type"], "Double")
        block = fb.compute_block(rows)
        self.assertAlmostEqual(block["starts"]["own"]["brier"], 0.01, places=3)
        self.assertAlmostEqual(block["minutes"]["own"]["bias"], -10.0, places=3)

    def test_blank_gw(self):
        snap = {"players": [{"fpl_id": 5, "target_fixture_count": 0,
                             "expected_minutes_gw": 0, "start_prob_any_gw": 0.0}]}
        actuals = {5: {"actual_minutes_gw": 0, "actual_starts_gw": 0, "actual_any_start_gw": 0}}
        rows = fb.join_rows(snap, actuals)
        self.assertEqual(rows[0]["gw_type"], "Blank")
        block = fb.compute_block(rows)
        self.assertEqual(block["minutes"]["own"]["bias"], 0.0)
        self.assertEqual(block["starts"]["own"]["brier"], 0.0)

    def test_sq_start60_fallback_recorded(self):
        snap = {"players": [{"fpl_id": 7, "sideline_quant": {"sq_p_start60_mean": 0.7}}]}
        rows = fb.join_rows(snap, {})
        self.assertEqual(rows[0]["sq_start_source"], "start60_prob_mean")
        self.assertEqual(rows[0]["sq_start_prob"], 0.7)


class TestSnapshotSelectionAndE2E(unittest.TestCase):
    def test_selects_latest_pre_match(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "forecast_old.json").write_text(json.dumps(
                {"target_gw": 12, "is_pre_match": True, "generated_at_utc": "2026-11-20T10-00-00Z", "players": []}))
            (d / "forecast_new.json").write_text(json.dumps(
                {"target_gw": 12, "is_pre_match": True, "generated_at_utc": "2026-11-21T10-00-00Z", "players": []}))
            (d / "forecast_post.json").write_text(json.dumps(
                {"target_gw": 12, "is_pre_match": False, "generated_at_utc": "2026-11-22T10-00-00Z", "players": []}))
            snap, path = fb.select_snapshot(d, 12)
            self.assertEqual(path.name, "forecast_new.json")

    def test_end_to_end_writes_artifacts(self):
        with tempfile.TemporaryDirectory() as td:
            data = Path(td)
            fdir = data / "forecasts" / "gw12"
            fdir.mkdir(parents=True)
            (fdir / "forecast_x.json").write_text(json.dumps({
                "target_gw": 12, "is_pre_match": True, "generated_at_utc": "2026-11-21T10-00-00Z",
                "players": [{"fpl_id": 1, "position": "MID", "target_fixture_count": 1,
                             "expected_minutes_gw": 80, "start_prob_any_gw": 0.9,
                             "sideline_quant": {"sq_e_mins_gw": 85, "sq_p_start_mean": 0.9}}]}))
            adir = data / "actuals" / "gw12"
            adir.mkdir(parents=True)
            (adir / "actuals_gw12.json").write_text(json.dumps({
                "players": [{"fpl_id": 1, "actual_minutes_gw": 90,
                             "actual_starts_gw": 1, "actual_any_start_gw": 1}]}))
            reports, summary = fb.run_backtest(data, [12])
            self.assertEqual(len(reports), 1)
            self.assertTrue((data / "backtest" / "gw12_comparison.json").exists())
            self.assertTrue((data / "backtest" / "gw12_rows.csv").exists())
            self.assertTrue((data / "backtest" / "backtest_summary.json").exists())
            self.assertEqual(summary["aggregate"]["gameweeks"], [12])

    def test_missing_actuals_skips_without_crash(self):
        with tempfile.TemporaryDirectory() as td:
            data = Path(td)
            fdir = data / "forecasts" / "gw12"
            fdir.mkdir(parents=True)
            (fdir / "forecast_x.json").write_text(json.dumps(
                {"target_gw": 12, "is_pre_match": True, "generated_at_utc": "2026-11-21T10-00-00Z", "players": []}))
            reports, summary = fb.run_backtest(data, [12])
            self.assertEqual(reports, [])


if __name__ == "__main__":
    unittest.main()
