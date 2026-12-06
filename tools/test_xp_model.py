import math
import unittest
import xp_model as xm


class TestXP(unittest.TestCase):
    def test_alias(self):
        # Контракт с 06.12.2026: team_alias возвращает канонический ключ
        # (нормализованное имя) из tools/teams, а не отображаемое имя FPL.
        self.assertEqual(xm.team_alias("C. Palace"), "crystal palace")
        self.assertEqual(xm.team_alias("Nottm Forest"), "nottm forest")
        self.assertEqual(xm.team_alias("Coventry"), "coventry city")
        self.assertEqual(xm.team_alias("Man City"), "man city")

    def test_alias_consistency_with_teams_module(self):
        import teams
        for name in ("C. Palace", "Coventry", "Hull", "Ipswich", "Nottm Forest"):
            self.assertEqual(xm.team_alias(name), teams.canonical(name))

    def test_goal_points(self):
        self.assertEqual(xm.GOAL_PTS, {"GKP": 6, "DEF": 6, "MID": 5, "FWD": 4})
        self.assertEqual(xm.CS_PTS["MID"], 1)
        self.assertEqual(xm.CS_PTS["FWD"], 0)

    def test_appearance(self):
        self.assertAlmostEqual(xm.appearance_points(1.0, 0.9), 2 * 0.9 + 0.1)
        self.assertAlmostEqual(xm.appearance_points(0.5, 0.4), 0.9)
        self.assertIsNone(xm.appearance_points(None, 0.4))

    def test_appearance_any_minutes_counts(self):
        # 1 очко за выход, +1 за 60+: выход без 60 минут не должен обнуляться.
        self.assertAlmostEqual(xm.appearance_points(0.5, 0.0), 0.5)
        self.assertAlmostEqual(xm.appearance_points(1.0, 1.0), 2.0)
        self.assertAlmostEqual(xm.appearance_points(0.0, 0.0), 0.0)

    def test_appearance_includes_cameo(self):
        # Регрессия 06.12.2026: резервист с p_start=0.106 и p_cameo=0.532
        # получал 0.185 вместо ~0.739 очков за выход. Выход со скамейки
        # обязан учитываться: P(выход) = p_start + p_cameo.
        p_start, p_cameo, p60 = 0.10620513823454548, 0.5316752756990182, 0.0955616062335138
        expected = (p_start + p_cameo) + p60
        self.assertAlmostEqual(xm.appearance_points(p_start, p60, p_cameo), expected)
        self.assertGreater(xm.appearance_points(p_start, p60, p_cameo),
                           xm.appearance_points(p_start, p60))

    def test_appearance_without_cameo_matches_old_behaviour(self):
        # Совместимость: если p_cameo не передан, считаем как раньше.
        self.assertAlmostEqual(xm.appearance_points(0.9, 0.85), 0.9 + 0.85)
        self.assertAlmostEqual(xm.appearance_points(0.9, 0.85, None), 0.9 + 0.85)

    def test_appearance_cameo_clamped(self):
        # p_cameo ограничен сверху остатком 1 - p_start, чтобы
        # P(выход) не превысила 1: 0.5 + min(0.9, 0.5) = 1.0, плюс 0.5 за 60+.
        self.assertAlmostEqual(xm.appearance_points(0.5, 0.5, 0.9), 1.5)
        self.assertAlmostEqual(xm.appearance_points(0.0, 0.0, 0.0), 0.0)
        # Максимум по всем состояниям — 2 очка.
        self.assertLessEqual(xm.appearance_points(1.0, 1.0, 1.0), 2.0)

    def test_appearance_clamps_inconsistent_input(self):
        # Если источник дал p60 > p_start, не выходим за границы и не
        # занижаем результат молча.
        self.assertAlmostEqual(xm.appearance_points(0.4, 0.9), 0.8)
        self.assertAlmostEqual(xm.appearance_points(1.5, 1.5), 2.0)
        self.assertAlmostEqual(xm.appearance_points(-0.2, 0.3), 0.0)

    def test_poisson_cs(self):
        self.assertAlmostEqual(xm.p_clean_sheet(1.2), math.exp(-1.2))
        self.assertIsNone(xm.p_clean_sheet(None))

    def test_cs_multi_single_fixture_matches_single(self):
        self.assertAlmostEqual(xm.p_clean_sheet_multi([0.3]), 0.3)

    def test_cs_multi_dgw_independent(self):
        # DGW: сухарь хотя бы в одном матче = 1-(1-p1)(1-p2), НЕ p1+p2.
        self.assertAlmostEqual(xm.p_clean_sheet_multi([0.3, 0.3]), 0.51)
        self.assertAlmostEqual(xm.p_clean_sheet_multi([0.6, 0.6]), 0.84)

    def test_cs_multi_never_exceeds_one(self):
        self.assertLessEqual(xm.p_clean_sheet_multi([0.9, 0.9, 0.9]), 1.0)

    def test_cs_multi_ignores_none(self):
        self.assertAlmostEqual(xm.p_clean_sheet_multi([None, 0.4]), 0.4)
        self.assertIsNone(xm.p_clean_sheet_multi([]))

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


class TestLookAhead(unittest.TestCase):
    """Срез клубных средних на момент прогноза (устранение look-ahead)."""

    MATCHES = [
        {"homeTeam": "Arsenal", "awayTeam": "Chelsea",
         "homeXG": 2.0, "awayXG": 1.0, "startTime": "2026-11-01T15:00:00"},
        {"homeTeam": "Chelsea", "awayTeam": "Arsenal",
         "homeXG": 3.0, "awayXG": 0.0, "startTime": "2026-12-05T15:00:00"},
        {"homeTeam": "Spurs", "awayTeam": "Leeds",
         "homeXG": 1.0, "awayXG": 1.0, "startTime": "2026-12-20T15:00:00"},
    ]

    def test_rates_use_only_finished_matches(self):
        rates, n = xm.rates_as_of(self.MATCHES, "2026-12-01T00:00:00")
        self.assertEqual(n, 1)
        # Arsenal: один матч, 2.0 забитых, 1.0 пропущенных
        self.assertAlmostEqual(rates["arsenal"][0], 2.0)
        self.assertAlmostEqual(rates["arsenal"][1], 1.0)

    def test_later_cutoff_adds_matches(self):
        early, n_early = xm.rates_as_of(self.MATCHES, "2026-12-01T00:00:00")
        late, n_late = xm.rates_as_of(self.MATCHES, "2026-12-10T00:00:00")
        self.assertLess(n_early, n_late)
        # второй матч: Arsenal забил 0 и пропустил 3
        self.assertAlmostEqual(late["arsenal"][0], 1.0)
        self.assertAlmostEqual(late["arsenal"][1], 2.0)

    def test_future_match_is_excluded(self):
        rates, n = xm.rates_as_of(self.MATCHES, "2026-12-10T00:00:00")
        self.assertEqual(n, 2)
        self.assertNotIn("leeds", rates)  # матч 20.12 ещё не сыгран

    def test_alias_applied_to_match_teams(self):
        rates, _ = xm.rates_as_of(self.MATCHES, "2026-12-25T00:00:00")
        self.assertIn("spurs", rates)
        self.assertIn("arsenal", rates)
        self.assertNotIn("Arsenal", rates)

    def test_bad_match_rows_skipped(self):
        matches = [
            {"homeTeam": "Arsenal", "awayTeam": "Chelsea",
             "homeXG": None, "awayXG": 1.0, "startTime": "2026-11-01T15:00:00"},
            {"homeTeam": "Arsenal", "awayTeam": "Chelsea",
             "homeXG": 1.0, "awayXG": 1.0, "startTime": "2026-11-08T15:00:00"},
        ]
        rates, n = xm.rates_as_of(matches, "2026-12-01T00:00:00")
        self.assertEqual(n, 2)          # обе строки прошли по дате
        self.assertEqual(rates["arsenal"][2], 1)  # но посчитан только валидный

    def test_empty_history_returns_empty(self):
        rates, n = xm.rates_as_of(self.MATCHES, "2026-01-01T00:00:00")
        self.assertEqual(n, 0)
        self.assertEqual(rates, {})


if __name__ == "__main__":
    unittest.main()
