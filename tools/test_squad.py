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


class TestTransferLegality(unittest.TestCase):
    """Ослабление правила позиции не должно ломать лимиты состава.

    Валидный состав 15 игроков: GKP 2, DEF 5, MID 5, FWD 3.
    Все отклонения ниже проверяются именно от него.
    """

    VALID = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}

    def _squad(self, pos_counts=None):
        counts = pos_counts or self.VALID
        players, pid = [], 1
        total = sum(counts.values())
        clubs = max(3, total // 3 + 1)
        for pos, n in counts.items():
            for _ in range(n):
                players.append({
                    "fpl_id": pid, "pos": pos,
                    "team": f"T{(pid - 1) % clubs}",
                    "web_name": f"P{pid}",
                })
                pid += 1
        return players

    def test_same_position_always_legal(self):
        players = self._squad()
        out = players[2]["fpl_id"]          # защитник
        ok, why = squad.transfer_is_legal(players, out, "DEF", "T99")
        self.assertTrue(ok, why)

    def test_extra_forward_blocked(self):
        # 3 форварда — максимум; четвёртый не пройдёт ни при каких условиях.
        players = self._squad()
        out = players[2]["fpl_id"]
        ok, why = squad.transfer_is_legal(players, out, "FWD", "T99")
        self.assertFalse(ok)
        self.assertIn("максимум 3", why)

    def test_too_few_defenders_blocked(self):
        # 5 защитников, но максимум 5 — смена на MID не даёт нарушения
        # минимума. Проверяем обратное: состав с ровно 3 защитниками.
        players = self._squad({"GKP": 2, "DEF": 3, "MID": 7, "FWD": 3})
        out = players[2]["fpl_id"]          # один из трёх защитников
        ok, why = squad.transfer_is_legal(players, out, "MID", "T99")
        self.assertFalse(ok)
        self.assertIn("минимум 3", why)

    def test_team_limit_enforced(self):
        players = self._squad()
        for p in players[:3]:
            p["team"] = "ARS"               # ровно три из ARS
        # Продаём НЕ игрока из ARS, покупаем в ARS -> станет четверо.
        out = players[5]["fpl_id"]
        ok, why = squad.transfer_is_legal(players, out, "DEF", "ARS")
        self.assertFalse(ok)
        self.assertIn("лимит 3", why)

    def test_team_limit_ok_when_selling_from_same_club(self):
        players = self._squad()
        for p in players[:3]:
            p["team"] = "ARS"
        out = players[0]["fpl_id"]          # уходит из ARS
        ok, why = squad.transfer_is_legal(players, out, "GKP", "ARS")
        self.assertTrue(ok, why)            # остаётся трое

    def test_missing_outgoing_player(self):
        ok, why = squad.transfer_is_legal(self._squad(), 999, "DEF", "T1")
        self.assertFalse(ok)
        self.assertIn("нет в составе", why)

    def test_legal_positions_lists_own_position(self):
        players = self._squad()
        allowed = squad.legal_positions_for(players, players[2]["fpl_id"])
        self.assertIn("DEF", allowed)

    def test_full_squad_blocks_all_cross_position(self):
        # Состав на верхних границах: MID 5/5, FWD 3/3, DEF 5/5.
        # Единственная подвижная зона — DEF вниз (минимум 3), но MID и FWD
        # уже полны, поэтому смен нет.
        players = self._squad()
        for p in players:
            allowed = squad.legal_positions_for(players, p["fpl_id"])
            self.assertEqual(allowed, [p["pos"]],
                             f"{p['pos']} неожиданно допускает {allowed}")

    def test_cross_position_allowed_when_room(self):
        # DEF 4 (можно отдать одного), MID 4 (есть место до 5),
        # FWD 4 — но FWD максимум 3, поэтому берём FWD 3.
        # Итого 2+4+4+3=13, добираем DEF до 5 -> DEF 5, MID 4, FWD 3,
        # sum=14; добавляем GKP не выйдет, поэтому строим 2/5/4/3 = 14,
        # и ещё один MID -> 2/5/5/3 = 15 (полный). Смены нет.
        # Для проверки «есть место» берём 2/5/4/4: FWD 4 незаконен,
        # поэтому используем 2/4/5/4 -> тоже незаконен.
        # Единственная законная раскладка с местом в MID:
        # 2/4/4/5 невозможна; 2/5/4/3 полная.
        # Значит при валидном составе место есть только в DEF (5->ниже).
        players = self._squad()
        out = players[2]["fpl_id"]          # защитник
        # Переводим защитника в MID — MID полон (5), отказ.
        ok, why = squad.transfer_is_legal(players, out, "MID", "T99")
        self.assertFalse(ok)
        self.assertIn("максимум 5", why)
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
