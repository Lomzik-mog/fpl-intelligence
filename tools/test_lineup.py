import unittest

import lineup


def _p(pid, pos, xp):
    return {"fpl_id": pid, "pos": pos, "xp": xp}


class TestFormations(unittest.TestCase):
    def test_only_valid_formations(self):
        for f in lineup.FORMATIONS:
            self.assertEqual(sum(f.values()), 11)
            self.assertEqual(f["GKP"], 1)
            self.assertGreaterEqual(f["DEF"], 3)
            self.assertLessEqual(f["DEF"], 5)
            self.assertGreaterEqual(f["MID"], 2)
            self.assertLessEqual(f["MID"], 5)
            self.assertGreaterEqual(f["FWD"], 1)
            self.assertLessEqual(f["FWD"], 3)

    def test_known_formation_count(self):
        # 1-3-4-3, 1-3-5-2, 1-4-3-3, 1-4-4-2, 1-4-5-1, 1-5-2-3,
        # 1-5-3-2, 1-5-4-1 — восемь допустимых раскладок.
        self.assertEqual(len(lineup.FORMATIONS), 8)


class TestPickStartingXI(unittest.TestCase):
    def _full_squad(self, xps=None):
        # 2 GKP, 5 DEF, 5 MID, 3 FWD
        players = []
        pid = 1
        defaults = {"GKP": 3.0, "DEF": 3.0, "MID": 3.0, "FWD": 3.0}
        for pos, n in [("GKP", 2), ("DEF", 5), ("MID", 5), ("FWD", 3)]:
            for i in range(n):
                xp = defaults[pos] if xps is None else xps.get(pid, defaults[pos])
                players.append(_p(pid, pos, xp))
                pid += 1
        return players

    def test_picks_eleven(self):
        xi, bench, total, form = lineup.pick_starting_xi(self._full_squad())
        self.assertEqual(len(xi), 11)
        self.assertEqual(len(bench), 4)
        self.assertIsNotNone(form)

    def test_prefers_higher_xp(self):
        players = self._full_squad()
        # Делаем защитника с id=3 лучшим в составе.
        for p in players:
            if p["fpl_id"] == 3:
                p["xp"] = 20.0
        xi, _, _, _ = lineup.pick_starting_xi(players)
        self.assertIn(3, [p["fpl_id"] for p in xi])

    def test_respects_formation_limits(self):
        # Шесть отличных форвардов не пройдут: максимум 3 в основе.
        players = [_p(i, "FWD", 10.0) for i in range(1, 7)]
        players += [_p(i, "DEF", 1.0) for i in range(10, 15)]
        players += [_p(i, "MID", 1.0) for i in range(20, 24)]
        players += [_p(30, "GKP", 1.0)]
        xi, _, _, form = lineup.pick_starting_xi(players)
        self.assertEqual(form["FWD"], 3)

    def test_bench_is_the_rest(self):
        players = self._full_squad()
        xi, bench, _, _ = lineup.pick_starting_xi(players)
        xi_ids = {p["fpl_id"] for p in xi}
        bench_ids = {p["fpl_id"] for p in bench}
        self.assertEqual(xi_ids & bench_ids, set())
        self.assertEqual(len(xi_ids | bench_ids), 15)

    def test_empty_squad(self):
        xi, bench, total, form = lineup.pick_starting_xi([])
        self.assertEqual(xi, [])
        self.assertEqual(bench, [])
        self.assertEqual(total, 0.0)
        self.assertIsNone(form)

    def test_incomplete_squad_does_not_crash(self):
        # Нет вратаря — формацию не собрать, но падать нельзя.
        players = [_p(1, "DEF", 3.0), _p(2, "MID", 3.0)]
        xi, bench, total, form = lineup.pick_starting_xi(players)
        self.assertIsNone(form)
        self.assertEqual(len(xi), 2)

    def test_highest_total_wins(self):
        # Все защитники сильнее полузащитников: оптимально взять 5 защитников.
        players = []
        pid = 1
        for i in range(5):
            players.append(_p(pid, "DEF", 10.0)); pid += 1
        for i in range(5):
            players.append(_p(pid, "MID", 1.0)); pid += 1
        for i in range(3):
            players.append(_p(pid, "FWD", 2.0)); pid += 1
        players.append(_p(pid, "GKP", 1.0)); pid += 1
        players.append(_p(pid, "GKP", 0.5))
        xi, _, _, form = lineup.pick_starting_xi(players)
        self.assertEqual(form["DEF"], 5)


class TestCaptaincyGain(unittest.TestCase):
    def test_doubles_best_player(self):
        players = [_p(1, "MID", 5.0), _p(2, "MID", 3.0)]
        self.assertAlmostEqual(lineup.captaincy_gain(players), 13.0, places=2)

    def test_uses_multipliers_when_given(self):
        players = [_p(1, "MID", 5.0), _p(2, "MID", 3.0)]
        self.assertAlmostEqual(
            lineup.captaincy_gain(players, {1: 1, 2: 2}), 11.0, places=2
        )

    def test_bench_scores_nothing(self):
        players = [_p(1, "MID", 5.0), _p(2, "MID", 3.0)]
        self.assertAlmostEqual(
            lineup.captaincy_gain(players, {1: 1, 2: 0}), 5.0, places=2
        )

    def test_empty(self):
        self.assertEqual(lineup.captaincy_gain([]), 0.0)


class TestCompareToCurrent(unittest.TestCase):
    def test_detects_lost_points(self):
        """Типичная ошибка: сильный игрок на скамейке."""
        players = [
            _p(1, "GKP", 3.0), _p(2, "GKP", 1.0),
            _p(3, "DEF", 5.0), _p(4, "DEF", 4.0), _p(5, "DEF", 3.0),
            _p(6, "MID", 6.0), _p(7, "MID", 5.0), _p(8, "MID", 2.0),
            _p(9, "MID", 2.0), _p(10, "MID", 1.0),
            _p(11, "FWD", 4.0), _p(12, "FWD", 3.0), _p(13, "FWD", 1.0),
            _p(14, "DEF", 1.0), _p(15, "DEF", 1.0),
        ]
        # Слабый полузащитник в основе, сильный — на скамейке.
        mult = {i: 1 for i in [1, 3, 4, 5, 6, 8, 9, 11, 12, 14]}
        mult[6] = 2  # капитан
        mult[7] = 0  # сильный на скамейке
        r = lineup.compare_to_current(players, mult)
        self.assertGreater(r["gain"], 0)
        self.assertIn(7, [p["fpl_id"] for p in r["bench_up"]])

    def test_no_gain_when_already_optimal(self):
        players = [
            _p(1, "GKP", 3.0), _p(2, "GKP", 1.0),
            _p(3, "DEF", 5.0), _p(4, "DEF", 4.0), _p(5, "DEF", 3.0),
            _p(6, "MID", 6.0), _p(7, "MID", 5.0), _p(8, "MID", 2.0),
            _p(9, "MID", 2.0), _p(10, "MID", 1.0),
            _p(11, "FWD", 4.0), _p(12, "FWD", 3.0), _p(13, "FWD", 1.0),
            _p(14, "DEF", 1.0), _p(15, "DEF", 1.0),
        ]
        best_xi, _, _, _ = lineup.pick_starting_xi(players)
        mult = {p["fpl_id"]: 0 for p in players}
        for p in best_xi:
            mult[p["fpl_id"]] = 1
        # Капитан — лучший по xP, как и выбирает captaincy_gain без множителей.
        best_id = max(best_xi, key=lambda p: p["xp"])["fpl_id"]
        mult[best_id] = 2
        r = lineup.compare_to_current(players, mult)
        self.assertAlmostEqual(r["gain"], 0.0, places=2)

    def test_empty_squad(self):
        self.assertIsNone(lineup.compare_to_current([], {}))


class TestSwapPairs(unittest.TestCase):
    def test_pairs_match_position(self):
        """Менять вратаря на защитника нельзя — пары должны совпадать."""
        players = [
            _p(1, "GKP", 3.0), _p(2, "GKP", 5.0),
            _p(3, "DEF", 5.0), _p(4, "DEF", 4.0), _p(5, "DEF", 3.0),
            _p(6, "MID", 6.0), _p(7, "MID", 5.0), _p(8, "MID", 2.0),
            _p(9, "MID", 2.0), _p(10, "MID", 1.0),
            _p(11, "FWD", 4.0), _p(12, "FWD", 3.0), _p(13, "FWD", 1.0),
            _p(14, "DEF", 1.0), _p(15, "DEF", 1.0),
        ]
        # Слабый вратарь в основе, сильный на скамейке.
        mult = {p["fpl_id"]: 1 for p in players}
        mult[1], mult[2] = 1, 0
        r = lineup.compare_to_current(players, mult)
        for pair in r["swaps"]["pairs"]:
            self.assertEqual(
                pair["up"]["pos"], pair["down"]["pos"],
                "пара поднят/опущен должна быть одной позиции",
            )

    def test_stronger_keeper_promoted(self):
        players = [
            _p(1, "GKP", 3.0), _p(2, "GKP", 5.0),
            _p(3, "DEF", 5.0), _p(4, "DEF", 4.0), _p(5, "DEF", 3.0),
            _p(6, "MID", 6.0), _p(7, "MID", 5.0), _p(8, "MID", 2.0),
            _p(9, "MID", 2.0), _p(10, "MID", 1.0),
            _p(11, "FWD", 4.0), _p(12, "FWD", 3.0), _p(13, "FWD", 1.0),
            _p(14, "DEF", 1.0), _p(15, "DEF", 1.0),
        ]
        mult = {p["fpl_id"]: 1 for p in players}
        mult[2] = 0
        r = lineup.compare_to_current(players, mult)
        self.assertIn(2, [p["fpl_id"] for p in r["bench_up"]])
        self.assertIn(1, [p["fpl_id"] for p in r["xi_down"]])

    def test_unpaired_players_are_reported(self):
        """Игроки без пары по позиции не теряются в отчёте."""
        ups = [{"fpl_id": 1, "pos": "DEF", "xp": 5.0}]
        downs = [{"fpl_id": 2, "pos": "MID", "xp": 1.0}]
        sw = lineup._pair_swaps(ups, downs)
        self.assertEqual(sw["pairs"], [])
        self.assertEqual([p["fpl_id"] for p in sw["left_up"]], [1])
        self.assertEqual([p["fpl_id"] for p in sw["left_down"]], [2])

    def test_each_player_used_once(self):
        ups = [
            {"fpl_id": 1, "pos": "DEF", "xp": 5.0},
            {"fpl_id": 2, "pos": "DEF", "xp": 4.0},
        ]
        downs = [{"fpl_id": 3, "pos": "DEF", "xp": 1.0}]
        sw = lineup._pair_swaps(ups, downs)
        self.assertEqual(len(sw["pairs"]), 1)
        self.assertEqual(len(sw["left_up"]), 1)


if __name__ == "__main__":
    unittest.main()
