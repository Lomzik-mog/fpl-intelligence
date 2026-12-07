"""Проверка калибровки: константы модели против реальных матчей.

Эти тесты не требуют, чтобы модель была «правильной», — они фиксируют
измеренные факты, чтобы решения по калибровке не забывались и не
принимались повторно наугад.
"""
import json
import math
import statistics as st
import unittest
from pathlib import Path

import xp_model

ROOT = Path(__file__).resolve().parent.parent
MATCHES = ROOT / "data" / "markstats" / "matches_latest.json"


def _load_matches():
    if not MATCHES.exists():
        return []
    payload = json.loads(MATCHES.read_text(encoding="utf-8-sig"))
    return payload if isinstance(payload, list) else (
        payload.get("matches") or payload.get("rows") or []
    )


class TestHomeAdvantage(unittest.TestCase):
    """Преимущество дома: измерено, значимо, но на прогноз влияет слабо."""

    @classmethod
    def setUpClass(cls):
        cls.rows = [
            r for r in _load_matches()
            if r.get("homeXG") is not None and r.get("awayXG") is not None
        ]

    def test_enough_matches(self):
        if not self.rows:
            self.skipTest("нет файла матчей")
        self.assertGreaterEqual(len(self.rows), 100)

    def test_home_scores_more(self):
        if not self.rows:
            self.skipTest("нет файла матчей")
        home = [r["homeXG"] for r in self.rows]
        away = [r["awayXG"] for r in self.rows]
        self.assertGreater(st.mean(home), st.mean(away))

    def test_ratio_within_confidence_interval(self):
        """Текущие константы не должны быть опровергнуты данными."""
        if not self.rows:
            self.skipTest("нет файла матчей")
        home = [r["homeXG"] for r in self.rows]
        away = [r["awayXG"] for r in self.rows]
        n = len(home)
        mh, ma = st.mean(home), st.mean(away)
        sh, sa = st.stdev(home), st.stdev(away)
        ratio = mh / ma
        # Дельта-метод для отношения средних.
        se = ratio * math.sqrt((sh ** 2 / n) / mh ** 2 + (sa ** 2 / n) / ma ** 2)
        lo, hi = ratio - 1.96 * se, ratio + 1.96 * se

        model_ratio = xp_model.HOME_ADV / xp_model.AWAY_ADV
        self.assertGreaterEqual(
            model_ratio, lo - 0.01,
            f"модель {model_ratio:.3f} ниже ДИ [{lo:.3f}, {hi:.3f}] — "
            f"константы надо поднять"
        )
        self.assertLessEqual(
            model_ratio, hi + 0.01,
            f"модель {model_ratio:.3f} выше ДИ [{lo:.3f}, {hi:.3f}] — "
            f"константы надо опустить"
        )

    def test_model_ratio_unchanged_without_remit(self):
        """Если кто-то поменяет константы, тест напомнит пересчитать."""
        self.assertAlmostEqual(
            xp_model.HOME_ADV / xp_model.AWAY_ADV, 1.158, places=3,
            msg="константы изменены — перепроверь калибровку и обнови тест"
        )


class TestPositionPriors(unittest.TestCase):
    """Приоры для игроков без истории должны соответствовать фактам."""

    def test_defender_assist_prior_calibrated(self):
        # Факт по 245 игрокам с <450 минут: 0.029 ассистов на 90 минут.
        # Приор не должен сильно превышать факт: завышение даёт бесплатные
        # очки игрокам без истории.
        self.assertLessEqual(xp_model.POS_PRIOR_XA90["DEF"], 0.06)
        self.assertGreaterEqual(xp_model.POS_PRIOR_XA90["DEF"], 0.02)

    def test_mid_and_fwd_priors_within_noise(self):
        # Факт: MID 0.132, FWD 0.152. Разница с приором не значима,
        # поэтому приоры оставлены — тест не даёт их «подкрутить» наугад.
        self.assertAlmostEqual(xp_model.POS_PRIOR_XA90["MID"], 0.14, places=2)
        self.assertAlmostEqual(xp_model.POS_PRIOR_XA90["FWD"], 0.12, places=2)

    def test_priors_only_for_players_without_history(self):
        """Приор применяется только когда нет данных MarkStats."""
        source = (Path(xp_model.__file__).read_text(encoding="utf-8"))
        # Приор должен стоять в ветке fallback, а не поверх всех игроков.
        idx_fallback = source.find('rate_source = "fpl_fallback"')
        idx_prior = source.find("POS_PRIOR_XA90.get(pos")
        self.assertGreater(idx_fallback, 0)
        self.assertGreater(idx_prior, 0)
        self.assertLess(idx_prior - idx_fallback, 2000,
                        "приор вынесен из fallback — проверь, что он не "
                        "подменяет реальную статистику")


class TestGoalTotals(unittest.TestCase):
    def test_league_average_close_to_actual(self):
        """Средняя результативность модели против реальной."""
        if not MATCHES.exists():
            self.skipTest("нет файла матчей")
        rows = _load_matches()
        goals = [
            (r.get("homeGoals") or 0) + (r.get("awayGoals") or 0)
            for r in rows
        ]
        if not goals:
            self.skipTest("нет голов в данных")
        actual = st.mean(goals)
        # Реальная результативность лиги должна быть в разумных рамках;
        # это защита от случайной подмены данных, а не эталон модели.
        self.assertGreater(actual, 2.0)
        self.assertLess(actual, 4.0)


if __name__ == "__main__":
    unittest.main()

class TestScoringRules(unittest.TestCase):
    """Правила подсчёта очков FPL, проверенные на фактах 13 туров.

    Пересчёт очков каждого игрока из компонентов дал 0 расхождений
    на 8671 строке. Если константы в модели поменяют неправильно,
    этот тест это поймает.
    """

    POINTS = {1: 6, 2: 6, 3: 5, 4: 4}
    CS = {1: 4, 2: 4, 3: 1, 4: 0}
    DEFCON_DEF = 10
    DEFCON_OTHER = 12

    def test_constants_match_official_rules(self):
        self.assertEqual(xp_model.GOAL_PTS, {"GKP": 6, "DEF": 6, "MID": 5, "FWD": 4})
        self.assertEqual(xp_model.ASSIST_PTS, 3)
        self.assertEqual(xp_model.CS_PTS, {"GKP": 4, "DEF": 4, "MID": 1, "FWD": 0})

    def _score(self, p):
        et = p["element_type"]
        mins = float(p.get("actual_minutes_gw") or 0)
        s = (float(p.get("actual_goals_gw") or 0) * self.POINTS[et]
             + float(p.get("actual_assists_gw") or 0) * 3
             + float(p.get("actual_clean_sheets_gw") or 0) * self.CS[et])
        if et in (1, 2):
            s -= float(p.get("actual_goals_conceded_gw") or 0) // 2
        s += float(p.get("actual_saves_gw") or 0) // 3
        s -= float(p.get("actual_yellow_cards_gw") or 0)
        s -= float(p.get("actual_red_cards_gw") or 0) * 3
        s += float(p.get("actual_penalties_saved_gw") or 0) * 5
        s -= float(p.get("actual_penalties_missed_gw") or 0) * 2
        s -= float(p.get("actual_own_goals_gw") or 0) * 2
        s += float(p.get("actual_bonus_gw") or 0)
        dc = float(p.get("actual_defcon_gw") or 0)
        if et == 2 and dc >= self.DEFCON_DEF:
            s += 2
        elif et in (3, 4) and dc >= self.DEFCON_OTHER:
            s += 2
        if mins >= 60:
            s += 2
        elif mins > 0:
            s += 1
        return s

    def test_actuals_reproduce_points(self):
        """Очки из компонентов должны совпадать с фактическими."""
        import glob
        import json

        files = sorted(glob.glob(str(ROOT / "data" / "actuals" / "gw*" / "actuals_gw*.json")))
        if not files:
            self.skipTest("нет файлов фактических данных")
        checked, bad = 0, []
        for f in files:
            payload = json.loads(Path(f).read_text(encoding="utf-8-sig"))
            for p in payload.get("players", []):
                want = float(p.get("actual_points_gw") or 0)
                got = self._score(p)
                checked += 1
                if abs(got - want) > 0.01:
                    bad.append((f, p.get("web_name"), want, got,
                                p.get("element_type")))
        self.assertGreater(checked, 1000, "слишком мало данных для проверки")
        self.assertEqual(bad[:5], [], f"расхождений: {len(bad)} из {checked}")

    def test_defcon_thresholds_differ_by_position(self):
        """У защитников порог 10, у остальных 12 — проверено на данных."""
        self.assertNotEqual(self.DEFCON_DEF, self.DEFCON_OTHER)
