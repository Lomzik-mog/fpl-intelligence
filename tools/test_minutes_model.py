import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from tools.minutes_model import build_minutes_projection


def make_bootstrap(status="a", chance=None, minutes=360, starts=4):
    return {
        "teams": [{"id": 1, "name": "A"}, {"id": 2, "name": "B"}],
        "events": [
            {"id": gw, "finished": gw < 5}
            for gw in range(1, 6)
        ],
        "elements": [{
            "id": 10, "team": 1, "minutes": minutes, "starts": starts,
            "status": status, "chance_of_playing_next_round": chance,
        }],
    }


def make_fixtures(target_double=False, target_blank=False):
    fixtures = []
    for gw in range(1, 5):
        fixtures.append({"id": gw, "event": gw, "team_h": 1, "team_a": 2, "finished": True, "started": True})
    if not target_blank:
        fixtures.append({"id": 5, "event": 5, "team_h": 1, "team_a": 2, "finished": False, "started": False})
        if target_double:
            fixtures.append({"id": 6, "event": 5, "team_h": 1, "team_a": 2, "finished": False, "started": False})
    return fixtures


def write_live(history_dir: Path, gw: int, minutes: int, starts: int):
    payload = {"elements": [{"id": 10, "stats": {"minutes": minutes, "starts": starts}}]}
    (history_dir / f"live_gw{gw}.json").write_text(json.dumps(payload), encoding="utf-8")


class MinutesModelTests(unittest.TestCase):
    def test_season_baseline_without_live_history(self):
        with tempfile.TemporaryDirectory() as temp:
            frame, meta = build_minutes_projection(
                make_bootstrap(), make_fixtures(), temp, target_gw=5
            )
            row = frame.iloc[0]
            self.assertAlmostEqual(row["expected_minutes_per_fixture"], 90.0)
            self.assertAlmostEqual(row["expected_minutes_gw"], 90.0)
            self.assertEqual(row["confidence"], "Низкая · сезонная база")
            self.assertEqual(meta["players_with_recent_live_history"], 0)

    def test_started_fixture_in_unfinished_gw_counts_in_season_baseline(self):
        with tempfile.TemporaryDirectory() as temp:
            bootstrap = make_bootstrap(minutes=240, starts=3)
            bootstrap["events"][3]["finished"] = False
            fixtures = make_fixtures()
            fixtures[3]["finished"] = False
            fixtures[3]["started"] = True
            frame, _ = build_minutes_projection(
                bootstrap, fixtures, temp, target_gw=5
            )
            # 240 season minutes / 4 started team fixtures = 60, not 80
            # (which would result from incorrectly counting only 3 finished GWs).
            self.assertAlmostEqual(frame.iloc[0]["season_minutes_per_fixture"], 60.0)
            self.assertAlmostEqual(frame.iloc[0]["expected_minutes_gw"], 60.0)

    def test_recent_data_is_used_and_coverage_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            history = Path(temp)
            write_live(history, 4, 45, 0)
            write_live(history, 3, 90, 1)
            frame, _ = build_minutes_projection(
                make_bootstrap(), make_fixtures(), history, target_gw=5
            )
            row = frame.iloc[0]
            self.assertEqual(row["recent_sample_fixtures"], 2)
            self.assertEqual(row["recent_coverage_pct"], 40.0)
            self.assertLess(row["expected_minutes_per_fixture"], 90.0)
            self.assertGreater(row["expected_minutes_per_fixture"], 0.0)

    def test_double_gameweek_scales_projection_to_two_fixtures(self):
        with tempfile.TemporaryDirectory() as temp:
            frame, _ = build_minutes_projection(
                make_bootstrap(), make_fixtures(target_double=True), temp, target_gw=5
            )
            self.assertAlmostEqual(frame.iloc[0]["expected_minutes_gw"], 180.0)
            self.assertEqual(frame.iloc[0]["target_fixture_count"], 2)

    def test_blank_gameweek_has_zero_minutes(self):
        with tempfile.TemporaryDirectory() as temp:
            frame, _ = build_minutes_projection(
                make_bootstrap(), make_fixtures(target_blank=True), temp, target_gw=5
            )
            self.assertEqual(frame.iloc[0]["expected_minutes_gw"], 0.0)
            self.assertEqual(frame.iloc[0]["projection_status"], "Blank GW")

    def test_availability_probability_reduces_expected_minutes(self):
        with tempfile.TemporaryDirectory() as temp:
            frame, _ = build_minutes_projection(
                make_bootstrap(chance=50), make_fixtures(), temp, target_gw=5
            )
            row = frame.iloc[0]
            self.assertAlmostEqual(row["expected_minutes_gw"], 45.0)
            self.assertAlmostEqual(row["start_probability_per_fixture"], 50.0)

    def test_player_without_any_season_or_recent_minutes_has_no_baseline(self):
        with tempfile.TemporaryDirectory() as temp:
            frame, _ = build_minutes_projection(
                make_bootstrap(minutes=0, starts=0), make_fixtures(), temp, target_gw=5
            )
            row = frame.iloc[0]
            self.assertTrue(pd.isna(row["expected_minutes_gw"]))
            self.assertEqual(row["projection_status"], "No minute baseline")
            self.assertEqual(row["confidence"], "Нет данных")

    def test_unknown_injury_status_does_not_fake_zero_or_full_minutes(self):
        with tempfile.TemporaryDirectory() as temp:
            frame, _ = build_minutes_projection(
                make_bootstrap(status="d", chance=None), make_fixtures(), temp, target_gw=5
            )
            row = frame.iloc[0]
            self.assertTrue(pd.isna(row["expected_minutes_gw"]))
            self.assertEqual(row["projection_status"], "Availability unknown")


if __name__ == "__main__":
    unittest.main()

class TestRoleInPipeline(unittest.TestCase):
    """Своя модель минут — не источник минут для прогноза очков.

    Проверено на бэктесте GW12–13 (1349 строк):
      минуты   — своя MAE 12.30, SQ 12.42; разница в пределах шума
                 (бутстрэп 95% ДИ [-0.65, +0.36]), то есть не лучше и не хуже
      очки     — своя MAE 1.208, SQ 1.039; SQ точнее значимо (t=-4.44),
                 и смещение у неё почти нулевое (+0.014 против -0.269)
    Поэтому минуты в прогноз очков берутся из SQ (колонка minutes_sq),
    а этот модуль остаётся отдельным сравнением в интерфейсе.
    """

    def test_forecast_uses_sq_minutes(self):
        """Таблица прогноза должна нести минуты из SQ, а не свои."""
        import pandas as pd
        from pathlib import Path

        path = Path(__file__).resolve().parent.parent / "data" / "xp" / "gw15.csv"
        if not path.exists():
            self.skipTest("нет файла прогноза")
        df = pd.read_csv(path, encoding="utf-8-sig")
        self.assertIn("minutes_sq", df.columns)
        self.assertNotIn("minutes_own", df.columns)

    def test_module_is_not_imported_by_xp_model(self):
        """Прогноз очков не должен зависеть от этого модуля."""
        from pathlib import Path

        src = (Path(__file__).resolve().parent / "xp_model.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("minutes_model", src)
