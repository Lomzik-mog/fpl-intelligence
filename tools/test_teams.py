"""Тесты единой карты названий клубов (tools/teams.py).

Названия взяты из реальных источников проекта на 06.12.2026:
  - FPL bootstrap teams[].name
  - data/markstats/team_perf_latest.csv -> "Team"
  - data/latest/odds_E0.csv -> HomeTeam/AwayTeam
"""
import unittest

import teams

FPL_NAMES = [
    "Arsenal", "Aston Villa", "Bournemouth", "Brentford", "Brighton", "Chelsea",
    "Coventry City", "Crystal Palace", "Everton", "Fulham", "Hull City",
    "Ipswich Town", "Leeds", "Liverpool", "Man City", "Man Utd", "Newcastle",
    "Nott'm Forest", "Spurs", "Sunderland",
]

MARKSTATS_NAMES = [
    "Man City", "Arsenal", "Nottm Forest", "Leeds", "Sunderland", "Man Utd",
    "Bournemouth", "Brentford", "Liverpool", "Fulham", "Brighton", "Aston Villa",
    "Spurs", "Chelsea", "Everton", "Coventry", "Newcastle", "Hull", "C. Palace",
    "Ipswich",
]

ODDS_NAMES = [
    "Arsenal", "Aston Villa", "Bournemouth", "Brentford", "Brighton", "Chelsea",
    "Coventry", "Crystal Palace", "Everton", "Fulham", "Hull", "Ipswich",
    "Leeds", "Liverpool", "Man City", "Man United", "Newcastle",
    "Nott'm Forest", "Sunderland", "Tottenham",
]


class TestNormalize(unittest.TestCase):
    def test_strips_punctuation_and_case(self):
        self.assertEqual(teams.normalize("Nott'm Forest"), "nott m forest")
        self.assertEqual(teams.normalize("MAN  CITY"), "man city")

    def test_removes_diacritics(self):
        self.assertEqual(teams.normalize("Atlético"), "atletico")

    def test_handles_none_and_empty(self):
        self.assertEqual(teams.normalize(None), "")
        self.assertEqual(teams.normalize(""), "")


class TestCanonical(unittest.TestCase):
    def test_palace_variants_collapse(self):
        self.assertEqual(teams.canonical("C. Palace"), teams.canonical("Crystal Palace"))

    def test_forest_variants_collapse(self):
        for name in ("Nottm Forest", "Nott'm Forest", "Nottingham Forest"):
            self.assertEqual(teams.canonical(name), "nottm forest")

    def test_spurs_and_tottenham_collapse(self):
        self.assertEqual(teams.canonical("Spurs"), teams.canonical("Tottenham"))

    def test_short_and_long_city_names_collapse(self):
        self.assertEqual(teams.canonical("Coventry"), teams.canonical("Coventry City"))
        self.assertEqual(teams.canonical("Hull"), teams.canonical("Hull City"))
        self.assertEqual(teams.canonical("Ipswich"), teams.canonical("Ipswich Town"))

    def test_manchester_split(self):
        self.assertNotEqual(teams.canonical("Man Utd"), teams.canonical("Man City"))
        self.assertEqual(teams.canonical("Man United"), teams.canonical("Man Utd"))


class TestMatchAll(unittest.TestCase):
    def test_all_fpl_teams_match_markstats(self):
        pairs, missing = teams.match_all(FPL_NAMES, MARKSTATS_NAMES, "FPL", "MarkStats")
        self.assertEqual(missing, [])
        self.assertEqual(len(pairs), 20)

    def test_all_fpl_teams_match_odds(self):
        pairs, missing = teams.match_all(FPL_NAMES, ODDS_NAMES, "FPL", "odds")
        self.assertEqual(missing, [])
        self.assertEqual(len(pairs), 20)

    def test_missing_teams_are_reported_not_swallowed(self):
        pairs, missing = teams.match_all(FPL_NAMES, ["Arsenal"], "FPL", "partial")
        self.assertEqual(pairs, {"Arsenal": "Arsenal"})
        self.assertEqual(len(missing), 19)
        self.assertIn("Crystal Palace", missing)

    def test_collision_raises(self):
        with self.assertRaises(ValueError):
            teams.build_lookup(["Spurs", "Tottenham"], "test")

    def test_empty_inputs(self):
        pairs, missing = teams.match_all([], [], "a", "b")
        self.assertEqual(pairs, {})
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
