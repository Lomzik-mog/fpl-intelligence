from __future__ import annotations

import unittest

import pandas as pd

from tools.minutes_comparison import build_minutes_comparison, summarize_minutes_comparison


def sample_frame():
    return pd.DataFrame([
        # Same fixture count: comparable.
        {"id": 1, "target_fixture_count": 1, "expected_minutes_gw": 80.0,
         "start_probability_per_fixture": 85.0, "sq_fixture_count": 1,
         "sq_e_mins_gw": 75.0, "sq_p_start_mean": 0.80},
        # Double GW: total minutes compared only because both cover two fixtures.
        {"id": 2, "target_fixture_count": 2, "expected_minutes_gw": 145.0,
         "start_probability_per_fixture": 90.0, "sq_fixture_count": 2,
         "sq_e_mins_gw": 120.0, "sq_p_start_mean": 0.75},
        # Blank GW: not included in comparisons.
        {"id": 3, "target_fixture_count": 0, "expected_minutes_gw": 0.0,
         "start_probability_per_fixture": 0.0, "sq_fixture_count": float("nan"),
         "sq_e_mins_gw": float("nan"), "sq_p_start_mean": float("nan")},
        # Provider row missing: do not replace with zero.
        {"id": 4, "target_fixture_count": 1, "expected_minutes_gw": 45.0,
         "start_probability_per_fixture": 40.0, "sq_fixture_count": float("nan"),
         "sq_e_mins_gw": float("nan"), "sq_p_start_mean": float("nan")},
        # Fixture coverage mismatch: not comparable.
        {"id": 5, "target_fixture_count": 2, "expected_minutes_gw": 120.0,
         "start_probability_per_fixture": 70.0, "sq_fixture_count": 1,
         "sq_e_mins_gw": 80.0, "sq_p_start_mean": 0.80},
        # Our own minutes are unknown: not comparable.
        {"id": 6, "target_fixture_count": 1, "expected_minutes_gw": float("nan"),
         "start_probability_per_fixture": float("nan"), "sq_fixture_count": 1,
         "sq_e_mins_gw": 60.0, "sq_p_start_mean": 0.60},
    ])


class MinutesComparisonTests(unittest.TestCase):
    def setUp(self):
        self.result = build_minutes_comparison(sample_frame())

    def test_only_equal_fixture_coverage_is_compared(self):
        self.assertEqual(self.result["minutes_comparable"].tolist(), [True, True, False, False, False, False])

    def test_expected_minutes_delta_direction(self):
        self.assertAlmostEqual(self.result.loc[0, "minutes_diff_ours_minus_sq"], 5.0)
        self.assertAlmostEqual(self.result.loc[1, "minutes_diff_ours_minus_sq"], 25.0)

    def test_double_gameweek_total_minutes_compared(self):
        self.assertEqual(self.result.loc[1, "minutes_comparison_status"], "Сравнение доступно")
        self.assertEqual(self.result.loc[1, "sq_fixture_count"], 2)

    def test_blank_gameweek_not_counted_as_agreement(self):
        self.assertEqual(self.result.loc[2, "minutes_comparison_status"], "Blank GW")
        self.assertFalse(bool(self.result.loc[2, "minutes_comparable"]))

    def test_missing_provider_row_is_not_zero(self):
        self.assertEqual(self.result.loc[3, "minutes_comparison_status"], "Нет строки Sideline Quant")
        self.assertTrue(pd.isna(self.result.loc[3, "minutes_diff_ours_minus_sq"]))

    def test_fixture_count_mismatch_blocks_comparison(self):
        self.assertEqual(self.result.loc[4, "minutes_comparison_status"], "Разное число матчей")
        self.assertTrue(pd.isna(self.result.loc[4, "minutes_abs_diff"]))

    def test_missing_own_projection_blocks_comparison(self):
        self.assertEqual(self.result.loc[5, "minutes_comparison_status"], "Нет прогноза нашей модели")

    def test_start_probability_difference_is_percentage_points(self):
        self.assertAlmostEqual(self.result.loc[0, "start_probability_diff_pp_ours_minus_sq"], 5.0)
        self.assertAlmostEqual(self.result.loc[1, "start_probability_diff_pp_ours_minus_sq"], 15.0)

    def test_summary_is_inter_model_agreement_not_accuracy(self):
        summary = summarize_minutes_comparison(self.result)
        self.assertEqual(summary["players_comparable"], 2)
        self.assertEqual(summary["over_20_minutes"], 1)
        self.assertEqual(summary["within_10_minutes"], 1)
        self.assertEqual(summary["players_with_target_fixtures"], 5)

    def test_rejects_mixed_or_invalid_probability_scales(self):
        broken = sample_frame()
        broken.loc[0, "start_probability_per_fixture"] = 8500
        with self.assertRaisesRegex(ValueError, "0 до 100"):
            build_minutes_comparison(broken)


if __name__ == "__main__":
    unittest.main()
