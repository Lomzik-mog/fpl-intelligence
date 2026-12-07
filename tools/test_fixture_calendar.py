import unittest

import pandas as pd

import fixture_calendar as fc


def _row(pid, name, gw, xp, opp="CHE", is_home=True, blank=False,
         pos="MID", team="ARS"):
    return {
        "fpl_id": pid, "web_name": name, "team": team, "pos": pos,
        "gw": gw, "xp": xp, "opp": opp, "is_home": is_home,
        "dgw": False, "blank": blank,
    }


def _squad(ids):
    return {"players": [{"fpl_id": i} for i in ids], "fts": 3}


class TestFindSlumps(unittest.TestCase):
    def test_detects_two_weak_gameweeks(self):
        # 5.0, 5.0, 2.0, 2.0, 5.0 -> среднее 3.8, порог 3.34,
        # два слабых тура подряд = серия.
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 5.0), _row(1, "A", 16, 5.0),
            _row(1, "A", 17, 2.0), _row(1, "A", 18, 2.0),
            _row(1, "A", 19, 5.0),
        ])
        slumps, _ = fc.find_slumps(_squad([1]), per_gw)
        self.assertEqual(len(slumps), 1)
        self.assertEqual(slumps[0]["start_gw"], 17)
        self.assertEqual(slumps[0]["end_gw"], 18)
        self.assertEqual(slumps[0]["length"], 2)

    def test_single_weak_gameweek_ignored(self):
        per_gw = pd.DataFrame([
            _row(1, "A", gw, xp) for gw, xp in
            [(15, 5.0), (16, 5.0), (17, 2.0), (18, 5.0), (19, 5.0)]
        ])
        slumps, _ = fc.find_slumps(_squad([1]), per_gw)
        self.assertEqual(slumps, [])

    def test_sell_before_streak_starts(self):
        per_gw = pd.DataFrame([
            _row(1, "A", gw, xp) for gw, xp in
            [(15, 5.0), (16, 5.0), (17, 2.0), (18, 2.0), (19, 5.0)]
        ])
        slumps, _ = fc.find_slumps(_squad([1]), per_gw)
        # Продавать надо ДО первого слабого тура, а не после.
        self.assertEqual(slumps[0]["sell_before_gw"], 17)

    def test_streak_broken_by_gap_not_joined(self):
        # Слабые туры 17 и 19 не подряд по нумерации.
        per_gw = pd.DataFrame([
            _row(1, "A", gw, xp) for gw, xp in
            [(15, 5.0), (16, 5.0), (17, 2.0), (19, 2.0)]
        ])
        slumps, _ = fc.find_slumps(_squad([1]), per_gw)
        self.assertEqual(slumps, [])

    def test_blank_counted_as_weak(self):
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 5.0), _row(1, "A", 16, 5.0),
            _row(1, "A", 17, 0.0, blank=True),
            _row(1, "A", 18, 0.0, blank=True),
        ])
        slumps, _ = fc.find_slumps(_squad([1]), per_gw)
        self.assertEqual(len(slumps), 1)
        self.assertEqual(slumps[0]["lost"], 10.0)

    def test_verdict_waits_when_loss_small(self):
        # Потеря 2 xP за серию не оправдывает трансфер.
        per_gw = pd.DataFrame([
            _row(1, "A", gw, xp) for gw, xp in
            [(15, 5.0), (16, 5.0), (17, 4.0), (18, 4.0), (19, 5.0)]
        ])
        slumps, _ = fc.find_slumps(_squad([1]), per_gw)
        if slumps:
            self.assertEqual(slumps[0]["verdict"], "переждать")

    def test_only_squad_players(self):
        per_gw = pd.DataFrame([
            _row(1, "Mine", gw, xp) for gw, xp in
            [(15, 5.0), (16, 5.0), (17, 5.0), (18, 5.0)]
        ] + [
            _row(99, "Other", gw, xp) for gw, xp in
            [(15, 5.0), (16, 5.0), (17, 2.0), (18, 2.0)]
        ])
        slumps, _ = fc.find_slumps(_squad([1]), per_gw)
        self.assertEqual(slumps, [])

    def test_empty_data(self):
        slumps, note = fc.find_slumps(_squad([1]), pd.DataFrame())
        self.assertEqual(slumps, [])
        self.assertIn("нет данных", note)

    def test_no_squad(self):
        per_gw = pd.DataFrame([_row(1, "A", 15, 5.0)])
        slumps, note = fc.find_slumps({"players": []}, per_gw)
        self.assertEqual(slumps, [])
        self.assertIn("нет данных", note)

    def test_horizon_limits_scope(self):
        per_gw = pd.DataFrame([
            _row(1, "A", gw, xp) for gw, xp in
            [(15, 5.0), (16, 5.0), (17, 2.0), (18, 2.0), (19, 5.0)]
        ])
        slumps, _ = fc.find_slumps(_squad([1]), per_gw, horizon=2)
        self.assertEqual(slumps, [])


class TestWeakestGameweeks(unittest.TestCase):
    def test_finds_lowest_total(self):
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 5.0), _row(2, "B", 15, 5.0),
            _row(1, "A", 16, 1.0), _row(2, "B", 16, 1.0),
            _row(1, "A", 17, 5.0), _row(2, "B", 17, 5.0),
        ])
        rows = fc.weakest_gameweeks(_squad([1, 2]), per_gw)
        self.assertEqual(rows[0]["gw"], 16)
        self.assertEqual(rows[0]["total_xp"], 2.0)

    def test_vs_average_shows_shortfall(self):
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 6.0), _row(1, "A", 16, 2.0),
        ])
        rows = fc.weakest_gameweeks(_squad([1]), per_gw)
        self.assertLess(rows[0]["vs_average"], 0)

    def test_lists_worst_players_per_gameweek(self):
        per_gw = pd.DataFrame([
            _row(1, "Best", 15, 9.0), _row(2, "Worst", 15, 1.0),
            _row(3, "Mid", 15, 4.0),
        ])
        rows = fc.weakest_gameweeks(_squad([1, 2, 3]), per_gw)
        self.assertEqual(rows[0]["hardest"][0]["player"], "Worst")

    def test_top_limits_results(self):
        per_gw = pd.DataFrame([
            _row(1, "A", gw, float(gw)) for gw in (15, 16, 17, 18)
        ])
        rows = fc.weakest_gameweeks(_squad([1]), per_gw, top=2)
        self.assertEqual(len(rows), 2)

    def test_empty(self):
        self.assertEqual(fc.weakest_gameweeks(_squad([1]), pd.DataFrame()), [])


class TestCalendarGrid(unittest.TestCase):
    def test_pivot_has_player_rows_and_gw_columns(self):
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 5.0), _row(1, "A", 16, 4.0),
            _row(2, "B", 15, 3.0), _row(2, "B", 16, 6.0),
        ])
        grid = fc.calendar_grid(_squad([1, 2]), per_gw)
        self.assertIn("Игрок", grid.columns)
        self.assertIn("GW15", grid.columns)
        self.assertIn("GW16", grid.columns)
        self.assertEqual(len(grid), 2)

    def test_sorted_by_total(self):
        per_gw = pd.DataFrame([
            _row(1, "Low", 15, 1.0), _row(2, "High", 15, 9.0),
        ])
        grid = fc.calendar_grid(_squad([1, 2]), per_gw)
        self.assertEqual(grid.iloc[0]["Игрок"], "High")

    def test_empty(self):
        self.assertTrue(fc.calendar_grid(_squad([1]), pd.DataFrame()).empty)


class TestSlumpWindows(unittest.TestCase):
    def _slump(self, name, gw, lost, verdict="менять"):
        return {"player": name, "sell_before_gw": gw, "lost": lost,
                "verdict": verdict}

    def test_groups_by_gameweek(self):
        slumps = [self._slump("A", 17, 6.0), self._slump("B", 17, 5.0)]
        windows, _ = fc.slump_windows(slumps)
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0]["count"], 2)

    def test_sorted_by_loss_within_window(self):
        slumps = [self._slump("Small", 17, 1.0), self._slump("Big", 17, 9.0)]
        windows, _ = fc.slump_windows(slumps)
        self.assertEqual(windows[0]["players"][0], "Big")

    def test_waits_are_excluded(self):
        slumps = [self._slump("A", 17, 9.0, verdict="переждать")]
        windows, note = fc.slump_windows(slumps)
        self.assertEqual(windows, [])
        self.assertIn("переждать", note)

    def test_fts_shortage_mentioned(self):
        slumps = [self._slump("A", 17, 9.0), self._slump("B", 17, 8.0)]
        _, note = fc.slump_windows(slumps, fts=1)
        self.assertIn("трансферов 1", note)

    def test_no_slumps(self):
        windows, note = fc.slump_windows([])
        self.assertEqual(windows, [])
        self.assertIn("некого", note)


if __name__ == "__main__":
    unittest.main()
