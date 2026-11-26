from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.sideline_quant import aggregate_player_rows, load_snapshot, normalize_payload


def make_row(player_id=10, fixture_id=100, gameweek=12, **overrides):
    item = {
        "player_id": player_id,
        "fixture_id": fixture_id,
        "gameweek": gameweek,
        "xP": 4.25,
        "e_mins": 76.5,
        "p_start": 0.88,
        "p_start60": 0.79,
        "p_start_sub": 0.09,
        "p_cameo": 0.02,
        "p_unused": 0.01,
        "p_ge_6": 0.31,
        "p_ge_10": 0.08,
        "gw_sigma": 3.2,
        "gw_p10": 1.0,
        "gw_p90": 9.0,
        "xg_mean": 0.22,
        "xa_mean": 0.14,
        "status": "a",
        "news": "FPL-owned field; must not be persisted",
        "price_tenths": 90,
        "total_points": 42,
        "owned_pct": 12.3,
    }
    item.update(overrides)
    return item


def make_payload(rows):
    return {
        "schema_version": "1.0",
        "generated_at": "2026-11-26T03:38:17Z",
        "deadline": "2026-11-27T18:30:00Z",
        "gameweek": 12,
        "n_players": len({int(item["player_id"]) for item in rows}),
        "n_rows": len(rows),
        "n_sims": 10000,
        "model_accuracy": {"mae": 2.4, "rmse": 3.1, "n": 2035},
        "rows": rows,
    }


class SidelineQuantTests(unittest.TestCase):
    def test_normalizes_and_drops_fpl_owned_fields(self):
        result = normalize_payload(make_payload([make_row()]))
        self.assertEqual(result["metadata"]["gameweek"], 12)
        self.assertEqual(result["metadata"]["n_players"], 1)
        self.assertIn("xP", result["rows"][0])
        for field in ("status", "news", "price_tenths", "total_points", "owned_pct"):
            self.assertNotIn(field, result["rows"][0])

    def test_accepts_nested_rows_collection(self):
        source = make_payload([make_row()])
        source["data"] = {"rows": source.pop("rows")}
        normalized = normalize_payload(source)
        self.assertEqual(len(normalized["rows"]), 1)

    def test_rejects_duplicate_player_fixture_pair(self):
        with self.assertRaisesRegex(ValueError, "Повтор"):
            normalize_payload(make_payload([make_row(), make_row()]))

    def test_rejects_row_gameweek_mismatch(self):
        with self.assertRaisesRegex(ValueError, "не совпадает"):
            normalize_payload(make_payload([make_row(gameweek=11)]))

    def test_rejects_wrong_declared_row_count(self):
        source = make_payload([make_row()])
        source["n_rows"] = 2
        with self.assertRaisesRegex(ValueError, "n_rows"):
            normalize_payload(source)

    def test_percent_probabilities_are_normalized_and_recorded(self):
        result = normalize_payload(make_payload([make_row(p_start=88, p_start60=79)]))
        self.assertAlmostEqual(result["rows"][0]["p_start"], 0.88)
        self.assertIn("p_start", result["metadata"]["probability_fields_percent_normalized"])

    def test_rejects_invalid_probabilities(self):
        with self.assertRaisesRegex(ValueError, "вне диапазона"):
            normalize_payload(make_payload([make_row(p_start=150)]))

    def test_rejects_minutes_over_single_fixture_limit(self):
        with self.assertRaisesRegex(ValueError, "0–90"):
            normalize_payload(make_payload([make_row(e_mins=91)]))

    def test_double_gameweek_adds_xp_and_minutes_but_averages_start_probability(self):
        first = make_row(fixture_id=100, xP=4.0, e_mins=70, p_start=0.8, p_start60=0.7)
        second = make_row(fixture_id=101, xP=3.0, e_mins=55, p_start=0.6, p_start60=0.5)
        first.update(gw_sigma=4.0, gw_p10=2.0, gw_p90=10.0, p_ge_6=0.5, p_ge_10=0.1)
        second.update(gw_sigma=4.0, gw_p10=2.0, gw_p90=10.0, p_ge_6=0.5, p_ge_10=0.1)
        normalized = normalize_payload(make_payload([first, second]))
        aggregate = aggregate_player_rows(normalized["rows"])[0]
        self.assertEqual(aggregate["sq_fixture_count"], 2)
        self.assertAlmostEqual(aggregate["sq_xP_gw"], 7.0)
        self.assertAlmostEqual(aggregate["sq_e_mins_gw"], 125.0)
        self.assertAlmostEqual(aggregate["sq_p_start_mean"], 0.7)
        self.assertAlmostEqual(aggregate["sq_p_ge_6"], 0.5)

    def test_rejects_inconsistent_gameweek_level_dgw_fields(self):
        first = make_row(fixture_id=100)
        second = make_row(fixture_id=101, gw_sigma=4.0)
        with self.assertRaisesRegex(ValueError, "различается"):
            aggregate_player_rows([first, second])

    def test_snapshot_checks_target_gameweek(self):
        normalized = normalize_payload(make_payload([make_row()]))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "snapshot.json"
            path.write_text(json.dumps(normalized), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "не совпадает"):
                load_snapshot(path, target_gw=13)


if __name__ == "__main__":
    unittest.main()
