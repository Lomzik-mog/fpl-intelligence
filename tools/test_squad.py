import unittest

import squad


class TestFreeTransfers(unittest.TestCase):
    def test_no_history(self):
        fts, note = squad.free_transfers_from_history([])
        self.assertIsNone(fts)
        self.assertIn("неизвестно", note)

    def test_start_of_season(self):
        rows = [{"event": 1, "event_transfers": 0}]
        fts, _ = squad.free_transfers_from_history(rows)
        self.assertEqual(fts, 1)

    def test_accumulates_by_one(self):
        rows = [
            {"event": 1, "event_transfers": 0},
            {"event": 2, "event_transfers": 0},
            {"event": 3, "event_transfers": 0},
        ]
        fts, _ = squad.free_transfers_from_history(rows)
        # 1 + 1 + 1
        self.assertEqual(fts, 3)

    def test_capped_at_max(self):
        rows = [{"event": i, "event_transfers": 0} for i in range(1, 12)]
        fts, _ = squad.free_transfers_from_history(rows, {"max_extra_free_transfers": 4})
        self.assertEqual(fts, 4)

    def test_spending_reduces(self):
        rows = [
            {"event": 1, "event_transfers": 0},
            {"event": 2, "event_transfers": 0},
            {"event": 3, "event_transfers": 2},
        ]
        fts, _ = squad.free_transfers_from_history(rows)
        # 1 -> 2 -> 3, потратили 2 = 1. Первый тур не начисляет.
        self.assertEqual(fts, 1)

    def test_never_negative(self):
        rows = [
            {"event": 1, "event_transfers": 0},
            {"event": 2, "event_transfers": 5},
        ]
        fts, _ = squad.free_transfers_from_history(rows)
        self.assertEqual(fts, 0)

    def test_wildcard_spend_counts(self):
        # Уайлдкард тратит много игроков, но FT не уходит в минус.
        rows = [
            {"event": 1, "event_transfers": 0},
            {"event": 2, "event_transfers": 9},
        ]
        fts, _ = squad.free_transfers_from_history(rows)
        self.assertEqual(fts, 0)

    def test_history_starting_late(self):
        # История может не содержать GW1 (FPL обрезает или запрос упал).
        # Тогда первый тур истории НЕ даёт бонус, но траты учитываются.
        rows = [
            {"event": 5, "event_transfers": 2},
            {"event": 6, "event_transfers": 0},
        ]
        fts, _ = squad.free_transfers_from_history(rows)
        # старт 1, GW5: без бонуса, минус 2 = 0; GW6: +1 = 1
        self.assertEqual(fts, 1)

    def test_unsorted_history(self):
        rows = [
            {"event": 3, "event_transfers": 0},
            {"event": 1, "event_transfers": 0},
            {"event": 2, "event_transfers": 0},
        ]
        fts, _ = squad.free_transfers_from_history(rows)
        self.assertEqual(fts, 3)

    def test_saving_banks_but_capped(self):
        # Копим 6 туров без трат: должно упереться в потолок 4.
        rows = [{"event": i, "event_transfers": 0} for i in range(1, 8)]
        fts, _ = squad.free_transfers_from_history(rows)
        self.assertEqual(fts, 4)


class TestSellPrice(unittest.TestCase):
    def test_no_profit(self):
        self.assertEqual(squad.sell_price(5.0, 5.0), 5.0)

    def test_price_drop_is_full(self):
        self.assertEqual(squad.sell_price(6.0, 5.0), 5.0)

    def test_half_of_growth_kept(self):
        # Вырос на 0.6, половина прибыли уходит боту: 5.0 + 0.3
        self.assertAlmostEqual(squad.sell_price(5.0, 5.6), 5.3, places=2)

    def test_growth_rounds_down(self):
        # 5.0 -> 5.1, половина 0.05 округляется вниз до 5.0
        self.assertAlmostEqual(squad.sell_price(5.0, 5.1), 5.0, places=2)


class TestLimits(unittest.TestCase):
    RULES = {"squad_size": 15, "team_limit": 3}

    def _mk(self, pos, team):
        return {"pos": pos, "team": team}

    def test_valid_squad(self):
        players = (
            [self._mk("GKP", f"T{i}") for i in range(2)]
            + [self._mk("DEF", f"T{i}") for i in range(5)]
            + [self._mk("MID", f"M{i}") for i in range(5)]
            + [self._mk("FWD", f"F{i}") for i in range(3)]
        )
        self.assertEqual(squad.check_limits(players, self.RULES), [])

    def test_wrong_size(self):
        problems = squad.check_limits([self._mk("GKP", "A")], self.RULES)
        self.assertTrue(any("вместо 15" in p for p in problems))

    def test_too_many_from_one_club(self):
        players = (
            [self._mk("GKP", "A"), self._mk("GKP", "B")]
            + [self._mk("DEF", "A") for _ in range(5)]
            + [self._mk("MID", "A") for _ in range(5)]
            + [self._mk("FWD", "A") for _ in range(3)]
        )
        problems = squad.check_limits(players, self.RULES)
        self.assertTrue(any("лимит 3" in p for p in problems))

    def test_position_balance(self):
        players = (
            [self._mk("GKP", "A"), self._mk("GKP", "B")]
            + [self._mk("DEF", "C"), self._mk("DEF", "D")]
            + [self._mk("MID", f"M{i}") for i in range(8)]
            + [self._mk("FWD", f"F{i}") for i in range(3)]
        )
        problems = squad.check_limits(players, self.RULES)
        self.assertTrue(any(p.startswith("DEF") for p in problems))
        self.assertTrue(any(p.startswith("MID") for p in problems))


class TestRules(unittest.TestCase):
    def test_rules_from_bootstrap(self):
        rules = squad.load_rules("data")
        if "_source" not in rules:
            self.skipTest("bootstrap недоступен")
        self.assertEqual(rules["squad_size"], 15)
        self.assertEqual(rules["team_limit"], 3)
        self.assertEqual(rules["sell_on_fee"], 0.5)


class TestHistoryParsing(unittest.TestCase):
    """Регресс: FPL отдаёт историю как dict с ключом current."""

    def test_dict_shape_is_parsed(self):
        import json
        import tempfile
        from pathlib import Path
        import pandas as pd

        hist = {
            "current": [
                {"event": 1, "event_transfers": 0},
                {"event": 2, "event_transfers": 0},
                {"event": 3, "event_transfers": 1},
            ],
            "past": [],
            "chips": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "latest").mkdir()
            (d / "latest" / "my_history.json").write_text(
                json.dumps(hist), encoding="utf-8")
            # Минимальный bootstrap: только правила и пустые списки.
            (d / "latest" / "bootstrap.json").write_text(json.dumps({
                "elements": [], "teams": [], "events": [],
                "game_settings": {"max_extra_free_transfers": 4},
            }), encoding="utf-8")
            (d / "latest" / "my_picks.json").write_text(json.dumps({
                "picks": [], "entry_history": {"bank": 0, "value": 0, "event": 3},
            }), encoding="utf-8")

            state = squad.build_squad(d, pd.DataFrame())
            # 1 -> 2 -> 3, минус 1 потраченный = 2
            self.assertEqual(state["fts"], 2)

    def test_missing_history_gives_none(self):
        import json
        import tempfile
        from pathlib import Path
        import pandas as pd

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "latest").mkdir()
            (d / "latest" / "bootstrap.json").write_text(json.dumps({
                "elements": [], "teams": [], "events": [],
                "game_settings": {"max_extra_free_transfers": 4},
            }), encoding="utf-8")
            (d / "latest" / "my_picks.json").write_text(json.dumps({
                "picks": [], "entry_history": {"bank": 0, "value": 0, "event": 3},
            }), encoding="utf-8")

            state = squad.build_squad(d, pd.DataFrame())
            self.assertIsNone(state["fts"])
            self.assertIn("неизвестно", state["ft_note"])


if __name__ == "__main__":
    unittest.main()
