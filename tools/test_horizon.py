"""Регрессионные тесты планировщика: поле, сила соперника, пропущенные."""
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import horizon as hz  # noqa: E402
import xp_model as xm  # noqa: E402

# Клуб: (xG, xGA, матчи). Strong много забивает, Weak — мало.
RATES = {
    "own": (1.4, 1.3, 10),
    "strong": (2.4, 0.8, 10),
    "weak": (0.8, 2.0, 10),
}
LEAGUE = hz._league_average(RATES)
MINS = 80.0
P60 = 0.8


def lam_against(opp, is_home):
    """Ожидаемые голы соперника, посчитанные независимо от horizon."""
    factor = xm.AWAY_ADV if is_home else xm.HOME_ADV
    return factor * RATES[opp][0] * RATES["own"][1] / LEAGUE


def defence_xp(lam, mins=MINS):
    """Сухарь + пропущенные для защитника по формулам xp_model."""
    return (P60 * math.exp(-lam) * xm.CS_PTS["DEF"]
            - xm.e_floor_poisson(lam * mins / 90, 2))


def defender(base_opp, base_home, **extra):
    """Защитник, у которого есть только оборонительные очки."""
    lam = lam_against(base_opp, base_home)
    p_cs = math.exp(-lam)
    rec = {
        "fpl_id": 1, "web_name": "D", "team": "own", "pos": "DEF",
        "minutes_sq": MINS, "fixture_count": 1, "p_cs_avg": p_cs,
        "xp_cs": P60 * p_cs * xm.CS_PTS["DEF"],
        "xp_conceded": -xm.e_floor_poisson(lam * MINS / 90, 2),
    }
    rec.update(extra)
    return rec


def fixture_xp(rec, opp, is_home):
    return hz._xp_for_fixture(
        rec, rec["minutes_sq"], "own", opp, is_home, RATES, LEAGUE, 1
    )


class TestDefenceByVenue(unittest.TestCase):
    def test_same_fixture_reproduces_base_xp(self):
        """Тот же матч, что в базовом расчёте, не должен менять прогноз."""
        for opp in ("strong", "weak"):
            for home in (True, False):
                with self.subTest(opp=opp, home=home):
                    rec = defender(opp, home)
                    self.assertAlmostEqual(
                        fixture_xp(rec, opp, home),
                        rec["xp_cs"] + rec["xp_conceded"], places=9)

    def test_other_fixture_matches_direct_calculation(self):
        """Перенос на любой матч равен прямому расчёту по его lambda."""
        for base in (("strong", True), ("weak", False)):
            for opp in ("strong", "weak"):
                for home in (True, False):
                    with self.subTest(base=base, opp=opp, home=home):
                        self.assertAlmostEqual(
                            fixture_xp(defender(*base), opp, home),
                            defence_xp(lam_against(opp, home)), places=9)

    def test_away_to_strong_is_worse_than_away_to_weak(self):
        rec = defender("weak", True)
        self.assertLess(fixture_xp(rec, "strong", False),
                        fixture_xp(rec, "weak", False))

    def test_away_is_worse_than_home_against_same_club(self):
        rec = defender("weak", True)
        for opp in ("strong", "weak"):
            with self.subTest(opp=opp):
                self.assertLess(fixture_xp(rec, opp, False),
                                fixture_xp(rec, opp, True))


class TestConcededFallback(unittest.TestCase):
    def test_unknown_base_probability_keeps_penalty(self):
        """Без пригодного p_cs_avg штраф остаётся базовым, без ошибок."""
        for p in (None, float("nan"), 0.0, 1.0):
            with self.subTest(p=p):
                rec = defender("weak", True, p_cs_avg=p, xp_cs=0.0)
                self.assertAlmostEqual(
                    fixture_xp(rec, "strong", False), rec["xp_conceded"])

    def test_missing_fixture_count_means_one_match(self):
        """Старые CSV без fixture_count считаются как одиночный тур."""
        full = fixture_xp(defender("weak", True), "strong", False)
        for n in (None, float("nan")):
            with self.subTest(n=n):
                rec = defender("weak", True, fixture_count=n)
                self.assertAlmostEqual(
                    fixture_xp(rec, "strong", False), full)

    def test_zero_minutes_does_not_crash(self):
        rec = defender("weak", True, minutes_sq=0.0, xp_cs=0.0,
                       xp_conceded=-0.1)
        self.assertAlmostEqual(fixture_xp(rec, "strong", False), -0.1)


class TestBuildHorizon(unittest.TestCase):
    TEAMS = {1: "own", 2: "strong", 3: "weak"}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "latest").mkdir()
        (self.dir / "markstats").mkdir()
        self._write("latest/bootstrap.json", {
            "teams": [{"id": i, "name": n} for i, n in self.TEAMS.items()]})
        self._write("latest/fixtures.json", [
            {"event": 1, "team_h": 1, "team_a": 3},
            {"event": 2, "team_h": 2, "team_a": 1},
        ])

    def _write(self, name, obj):
        (self.dir / name).write_text(json.dumps(obj), encoding="utf-8")

    def test_away_fixture_from_calendar(self):
        """Выезд из календаря доходит до расчёта с верной lambda."""
        per_gw, _, _ = hz.build_horizon(
            self.dir, pd.DataFrame([defender("weak", True)]), 1, 2,
            team_rates=RATES)
        xp = per_gw.set_index("gw")["xp"]
        self.assertAlmostEqual(
            xp[1], defence_xp(lam_against("weak", True)), places=3)
        self.assertAlmostEqual(
            xp[2], defence_xp(lam_against("strong", False)), places=3)

    def test_rates_are_used_without_as_of(self):
        """Без as_of_utc ставки клубов раньше молча терялись."""
        self._write("markstats/matches_latest.json", [
            {"homeTeam": "own", "awayTeam": "strong",
             "homeXG": 1.0, "awayXG": 2.5},
            {"homeTeam": "weak", "awayTeam": "own",
             "homeXG": 0.7, "awayXG": 1.8},
            {"homeTeam": "strong", "awayTeam": "weak",
             "homeXG": 2.3, "awayXG": 0.6},
        ])
        per_gw, _, meta = hz.build_horizon(
            self.dir, pd.DataFrame([defender("weak", True)]), 1, 2)
        self.assertEqual(meta["lam_matches"], 3)
        xp = per_gw.set_index("gw")["xp"]
        self.assertLess(xp[2], xp[1])


if __name__ == "__main__":
    unittest.main()
