import unittest

import pandas as pd

import slump_fix as sf


def _row(pid, name, gw, xp, pos="DEF", team="ARS", opp="CHE",
         is_home=True, blank=False):
    return {
        "fpl_id": pid, "web_name": name, "team": team, "pos": pos,
        "gw": gw, "xp": xp, "opp": opp, "is_home": is_home,
        "dgw": False, "blank": blank,
    }


def _squad(ids):
    return {"players": [{"fpl_id": i} for i in ids], "fts": 3}


class TestCandidatesForGameweek(unittest.TestCase):
    def _data(self):
        # Состав: игрок 1 (DEF), слабый в GW17.
        return pd.DataFrame([
            _row(1, "Mine", 17, 2.0),
            _row(2, "Good", 17, 5.0),
            _row(3, "Weak", 17, 1.0),
            # Остаток горизонта.
            _row(2, "Good", 18, 5.0),
            _row(3, "Weak", 18, 1.0),
        ])

    def test_only_same_position(self):
        data = pd.DataFrame([
            _row(1, "Mine", 17, 2.0, pos="DEF"),
            _row(2, "Defender", 17, 5.0, pos="DEF"),
            _row(3, "Forward", 17, 9.0, pos="FWD"),
        ])
        cands, _ = sf.candidates_for_gameweek(_squad([1]), data, 17, 1)
        names = [c["web_name"] for c in cands]
        self.assertIn("Defender", names)
        self.assertNotIn("Forward", names)

    def test_excludes_own_players(self):
        cands, _ = sf.candidates_for_gameweek(_squad([1]), self._data(), 17, 1)
        self.assertNotIn("Mine", [c["web_name"] for c in cands])

    def test_ranks_by_combined_score(self):
        # Good лучше и в туре, и после — должен быть первым.
        cands, _ = sf.candidates_for_gameweek(_squad([1]), self._data(), 17, 1)
        self.assertEqual(cands[0]["web_name"], "Good")

    def test_score_weighs_target_week_above_rest(self):
        # A: 6.0 в туре, 1.0 после -> 6.0 + 0.6*1.0 = 6.6
        # B: 4.0 в туре, 5.0 после -> 4.0 + 0.6*5.0 = 7.0
        data = pd.DataFrame([
            _row(1, "Mine", 17, 2.0),
            _row(2, "Spike", 17, 6.0), _row(2, "Spike", 18, 1.0),
            _row(3, "Steady", 17, 4.0), _row(3, "Steady", 18, 5.0),
        ])
        cands, _ = sf.candidates_for_gameweek(_squad([1]), data, 17, 1)
        scores = {c["web_name"]: c["score"] for c in cands}
        self.assertAlmostEqual(scores["Spike"], 6.6, places=2)
        self.assertAlmostEqual(scores["Steady"], 7.0, places=2)

    def test_delta_target_computed(self):
        cands, _ = sf.candidates_for_gameweek(_squad([1]), self._data(), 17, 1)
        good = next(c for c in cands if c["web_name"] == "Good")
        self.assertAlmostEqual(good["delta_target"], 3.0, places=2)

    def test_missing_gameweek(self):
        cands, note = sf.candidates_for_gameweek(
            _squad([1]), self._data(), 99, 1
        )
        self.assertEqual(cands, [])
        self.assertIn("GW99", note)

    def test_missing_outgoing_player(self):
        cands, note = sf.candidates_for_gameweek(
            _squad([1]), self._data(), 17, 42
        )
        self.assertEqual(cands, [])
        self.assertIn("не играет", note)

    def test_empty_data(self):
        cands, note = sf.candidates_for_gameweek(
            _squad([1]), pd.DataFrame(), 17, 1
        )
        self.assertEqual(cands, [])
        self.assertIn("нет данных", note)

    def test_limit_respected(self):
        rows = [_row(1, "Mine", 17, 1.0)]
        rows += [_row(100 + i, f"P{i}", 17, float(i)) for i in range(10)]
        cands, _ = sf.candidates_for_gameweek(
            _squad([1]), pd.DataFrame(rows), 17, 1, limit=3
        )
        self.assertEqual(len(cands), 3)


class TestPlanForSlumps(unittest.TestCase):
    def _data(self):
        return pd.DataFrame([
            _row(1, "Mine", 17, 2.0),
            _row(2, "Better", 17, 5.0),
        ])

    def _slump(self, verdict="менять"):
        return {
            "fpl_id": 1, "player": "Mine", "pos": "DEF",
            "start_gw": 17, "end_gw": 18, "length": 2,
            "lost": 8.0, "verdict": verdict, "sell_before_gw": 17,
        }

    def test_builds_plan_for_actionable_slump(self):
        plans, note = sf.plan_for_slumps(
            [self._slump()], _squad([1]), self._data()
        )
        self.assertEqual(len(plans), 1)
        self.assertTrue(plans[0]["candidates"])
        self.assertIn("1", note)

    def test_skips_wait_slumps(self):
        plans, note = sf.plan_for_slumps(
            [self._slump("переждать")], _squad([1]), self._data()
        )
        self.assertEqual(plans, [])
        self.assertIn("переждать", note)

    def test_empty_slumps(self):
        plans, note = sf.plan_for_slumps([], _squad([1]), self._data())
        self.assertEqual(plans, [])
        self.assertIn("нет", note)


class TestBestReplacementForWeek(unittest.TestCase):
    def _data(self):
        return pd.DataFrame([
            _row(1, "Mine", 17, 2.0),
            _row(2, "Star", 17, 9.0),
            _row(3, "Good", 17, 5.0),
        ])

    def test_returns_top_outside_squad(self):
        cands, _ = sf.best_replacement_for_week(_squad([1]), self._data(), 17)
        names = [c["web_name"] for c in cands]
        self.assertIn("Star", names)
        self.assertNotIn("Mine", names)
        self.assertEqual(names[0], "Star")

    def test_respects_personal_exclusions(self):
        class FakeCfg(dict):
            pass

        cfg = FakeCfg({"exclude_buy": ["Star"]})
        # Подменяем проверку запрета, чтобы не зависеть от файла настроек.
        import personal_config
        original = personal_config.is_excluded
        personal_config.is_excluded = lambda name, c=None: name == "Star"
        try:
            cands, note = sf.best_replacement_for_week(
                _squad([1]), self._data(), 17, config=cfg
            )
        finally:
            personal_config.is_excluded = original
        names = [c["web_name"] for c in cands]
        self.assertNotIn("Star", names)
        self.assertIn("запрет", note)

    def test_empty_data(self):
        cands, note = sf.best_replacement_for_week(
            _squad([1]), pd.DataFrame(), 17
        )
        self.assertEqual(cands, [])
        self.assertIn("нет данных", note)


if __name__ == "__main__":
    unittest.main()
