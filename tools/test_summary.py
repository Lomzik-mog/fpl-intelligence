import unittest

import pandas as pd

import summary


def _player(pid, pos, mult=1, name=None):
    return {
        "fpl_id": pid,
        "web_name": name or f"P{pid}",
        "pos": pos,
        "multiplier": mult,
    }


def _squad(players, fts=1, error=None):
    return {"players": players, "fts": fts, "error": error, "bank": 1.0}


def _per_gw(xps, gw=15):
    rows = []
    for pid, xp in xps.items():
        rows.append({"fpl_id": pid, "gw": gw, "xp": xp})
    return pd.DataFrame(rows)


class TestGuards(unittest.TestCase):
    def test_error_state(self):
        r = summary.build_summary(
            _squad([], error="нет файла"), pd.DataFrame(), pd.DataFrame()
        )
        self.assertEqual(r["items"], [])
        self.assertFalse(r["has_action"])
        self.assertIn("Состав не загружен", r["headline"])

    def test_empty_per_gw(self):
        r = summary.build_summary(_squad([_player(1, "MID")]), pd.DataFrame(),
                                  pd.DataFrame())
        self.assertIn("Нет данных прогноза", r["headline"])

    def test_empty_squad(self):
        r = summary.build_summary(_squad([]), pd.DataFrame(),
                                  _per_gw({1: 5.0}))
        self.assertIn("нет игроков", r["headline"])

    def test_none_per_gw(self):
        r = summary.build_summary(_squad([_player(1, "MID")]), pd.DataFrame(), None)
        self.assertEqual(r["items"], [])


class TestLineupItem(unittest.TestCase):
    def _squad_with_bench_star(self):
        # 15 игроков: сильный на скамейке, слабый в основе.
        players = [
            _player(1, "GKP", 1), _player(2, "GKP", 0),
            _player(3, "DEF", 1), _player(4, "DEF", 1), _player(5, "DEF", 1),
            _player(6, "MID", 1), _player(7, "MID", 1), _player(8, "MID", 1),
            _player(9, "MID", 1), _player(10, "MID", 0),
            _player(11, "FWD", 1), _player(12, "FWD", 1), _player(13, "FWD", 0),
            _player(14, "DEF", 0), _player(15, "DEF", 0),
        ]
        xps = {i: 3.0 for i in range(1, 16)}
        xps[10] = 9.0   # сильный полузащитник на скамейке
        xps[13] = 9.0   # сильный форвард на скамейке
        xps[14] = 8.0
        return players, xps

    def test_detects_lost_points(self):
        players, xps = self._squad_with_bench_star()
        r = summary.build_summary(
            _squad(players), pd.DataFrame(), _per_gw(xps)
        )
        lineup = [i for i in r["items"] if i["kind"] == "lineup"]
        self.assertEqual(len(lineup), 1)
        self.assertGreater(lineup[0]["value"], 0)
        self.assertEqual(lineup[0]["severity"], "действие")

    def test_headline_prioritises_lineup(self):
        players, xps = self._squad_with_bench_star()
        r = summary.build_summary(
            _squad(players), pd.DataFrame(), _per_gw(xps)
        )
        self.assertIn("переставь основу", r["headline"])

    def test_no_lineup_item_when_optimal(self):
        # Легальный состав 3-4-3, все сильнейшие уже в основе.
        players = [
            _player(1, "GKP", 1), _player(2, "GKP", 0),
            _player(3, "DEF", 1), _player(4, "DEF", 1), _player(5, "DEF", 1),
            _player(6, "DEF", 0), _player(7, "DEF", 0),
            _player(8, "MID", 1), _player(9, "MID", 1), _player(10, "MID", 1),
            _player(11, "MID", 1), _player(12, "MID", 0),
            _player(13, "FWD", 1), _player(14, "FWD", 1), _player(15, "FWD", 1),
        ]
        # В основе — сильнейшие, на скамейке — слабейшие. Капитан получает
        # множитель 2, иначе сравнение с лучшей основой всегда покажет
        # разницу в размер xP капитана.
        xps = {1: 4.0, 2: 1.0,
               3: 5.0, 4: 4.5, 5: 4.0, 6: 1.0, 7: 1.0,
               8: 6.0, 9: 5.5, 10: 5.0, 11: 4.5, 12: 1.0,
               13: 6.0, 14: 5.0, 15: 4.0}
        players[7]["multiplier"] = 2  # id=8, лучший по xP — капитан
        r = summary.build_summary(
            _squad(players), pd.DataFrame(), _per_gw(xps)
        )
        self.assertEqual([i for i in r["items"] if i["kind"] == "lineup"], [])

    def test_horizon_value_sums_weeks(self):
        players, xps = self._squad_with_bench_star()
        pg = pd.concat([_per_gw(xps, gw=g) for g in (15, 16)], ignore_index=True)
        r = summary.build_summary(_squad(players), pd.DataFrame(), pg)
        lineup = [i for i in r["items"] if i["kind"] == "lineup"][0]
        # За два тура суммарные потери должны быть больше, чем за один.
        self.assertGreater(lineup["horizon_value"], lineup["value"])


class TestTransferItems(unittest.TestCase):
    def _plan(self, **kw):
        base = {
            "finding": {"player": "Old", "kind": "мало минут"},
            "variants": [{"web_name": "New", "fpl_id": 99}],
            "within_fts": True,
            "worth_hit": False,
            "delta_per_gw": 0.8,
            "hit_cost": 0,
            "priority": 1,
            "xi_gain": 3.5,
        }
        base.update(kw)
        return [base]

    def test_free_transfer_is_action(self):
        items = summary._transfer_items(self._plan())
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["severity"], "действие")
        self.assertIn("свободный", items[0]["detail"])

    def test_hit_that_pays_is_action(self):
        items = summary._transfer_items(
            self._plan(within_fts=False, worth_hit=True, hit_cost=4)
        )
        self.assertEqual(items[0]["severity"], "действие")
        self.assertIn("окупает", items[0]["detail"])

    def test_hit_that_does_not_pay_is_attention(self):
        items = summary._transfer_items(
            self._plan(within_fts=False, worth_hit=False, hit_cost=4)
        )
        self.assertEqual(items[0]["severity"], "внимание")

    def test_negative_xi_gain_is_flagged(self):
        items = summary._transfer_items(self._plan(xi_gain=-1.5))
        self.assertEqual(items[0]["severity"], "внимание")
        self.assertIn("слабее", items[0]["detail"])

    def test_tiny_gain_skipped(self):
        items = summary._transfer_items(self._plan(delta_per_gw=0.01))
        self.assertEqual(items, [])

    def test_no_variants_skipped(self):
        items = summary._transfer_items(self._plan(variants=[]))
        self.assertEqual(items, [])

    def test_empty_plan(self):
        self.assertEqual(summary._transfer_items([]), [])
        self.assertEqual(summary._transfer_items(None), [])


class TestCaptainItem(unittest.TestCase):
    def test_reads_real_fields(self):
        plan = ([{
            "gw": 15, "captain": "Isak", "captain_xp": 4.76,
            "confidence": "уверенно", "gap": 1.2, "reason": "дома",
        }], "пояснение")
        item = summary._captain_item(plan)
        self.assertEqual(item["title"], "Капитан GW15: Isak")
        self.assertIn("дома", item["detail"])
        self.assertEqual(item["severity"], "фон")

    def test_risky_is_attention(self):
        plan = ([{"gw": 15, "captain": "X", "captain_xp": 4.0,
                  "confidence": "рискованно"}], "")
        self.assertEqual(summary._captain_item(plan)["severity"], "внимание")

    def test_accepts_plain_list(self):
        item = summary._captain_item([{"gw": 16, "captain": "Y",
                                       "captain_xp": 5.0}])
        self.assertEqual(item["title"], "Капитан GW16: Y")

    def test_empty(self):
        self.assertIsNone(summary._captain_item(None))
        self.assertIsNone(summary._captain_item(([], "")))
        self.assertIsNone(summary._captain_item([]))


class TestSlumpItem(unittest.TestCase):
    def test_picks_worst(self):
        slumps = [
            {"player": "A", "start_gw": 17, "end_gw": 18, "lost": 1.0,
             "sell_before_gw": 17},
            {"player": "B", "start_gw": 16, "end_gw": 19, "lost": 5.0,
             "sell_before_gw": 16},
        ]
        item = summary._slump_item(slumps)
        self.assertIn("B", item["title"])
        self.assertEqual(item["severity"], "внимание")

    def test_small_loss_is_background(self):
        item = summary._slump_item([
            {"player": "A", "start_gw": 17, "end_gw": 18, "lost": 0.5,
             "sell_before_gw": 17}
        ])
        self.assertEqual(item["severity"], "фон")

    def test_none(self):
        self.assertIsNone(summary._slump_item(None))
        self.assertIsNone(summary._slump_item([]))


class TestHeadline(unittest.TestCase):
    def test_no_actions_with_items(self):
        items = [{"kind": "captain", "severity": "фон", "title": "x",
                  "detail": "", "value": 1}]
        self.assertIn("Срочных действий нет", summary._headline([], items))

    def test_nothing_at_all(self):
        self.assertIn("не найдено", summary._headline([], []))

    def test_first_transfer_when_no_lineup(self):
        actions = [{"kind": "transfer", "severity": "действие",
                    "title": "A → B", "detail": "", "value": 1}]
        self.assertIn("A → B", summary._headline(actions, actions))


class TestOrdering(unittest.TestCase):
    def test_lineup_comes_first(self):
        players, xps = TestLineupItem()._squad_with_bench_star()
        plan = [{
            "finding": {"player": "Old", "kind": "мало минут"},
            "variants": [{"web_name": "New", "fpl_id": 99}],
            "within_fts": True, "worth_hit": False,
            "delta_per_gw": 0.8, "hit_cost": 0, "priority": 1,
            "xi_gain": 3.5,
        }]
        r = summary.build_summary(
            _squad(players), pd.DataFrame(), _per_gw(xps), plan=plan
        )
        kinds = [i["kind"] for i in r["items"]]
        self.assertEqual(kinds[0], "lineup")
        self.assertIn("transfer", kinds)


if __name__ == "__main__":
    unittest.main()
