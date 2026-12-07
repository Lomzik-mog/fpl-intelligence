import unittest

import pandas as pd

import captain as cap


def _row(pid, name, gw, xp, pos="MID", team="ARS", opp="CHE",
         is_home=True, dgw=False, blank=False):
    return {
        "fpl_id": pid, "web_name": name, "team": team, "pos": pos,
        "gw": gw, "xp": xp, "opp": opp, "is_home": is_home,
        "dgw": dgw, "blank": blank,
    }


def _squad(ids):
    return {"players": [{"fpl_id": i} for i in ids]}


class TestCaptainSelection(unittest.TestCase):
    def test_picks_highest_xp(self):
        per_gw = pd.DataFrame([
            _row(1, "Best", 15, 8.0), _row(2, "Meh", 15, 4.0),
        ])
        plan, _ = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertEqual(plan[0]["captain"], "Best")
        self.assertEqual(plan[0]["vice"], "Meh")

    def test_only_squad_players(self):
        per_gw = pd.DataFrame([
            _row(1, "Mine", 15, 3.0), _row(99, "NotMine", 15, 9.0),
        ])
        plan, _ = cap.build_captain_plan(_squad([1]), per_gw)
        self.assertEqual(plan[0]["captain"], "Mine")

    def test_goalkeeper_never_captain(self):
        # Вратарь с высоким xP не должен попадать в капитаны.
        per_gw = pd.DataFrame([
            _row(1, "Keeper", 15, 9.0, pos="GKP"),
            _row(2, "Striker", 15, 5.0, pos="FWD"),
        ])
        plan, _ = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertEqual(plan[0]["captain"], "Striker")

    def test_blank_gameweek_skipped(self):
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 5.0), _row(2, "B", 15, 4.0),
            _row(1, "A", 16, 5.0, blank=True),
            _row(2, "B", 16, 4.0, blank=True),
        ])
        plan, _ = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertEqual([p["gw"] for p in plan], [15])

    def test_empty_data(self):
        plan, note = cap.build_captain_plan(_squad([1]), pd.DataFrame())
        self.assertEqual(plan, [])
        self.assertIn("нет данных", note)

    def test_no_squad(self):
        per_gw = pd.DataFrame([_row(1, "A", 15, 5.0)])
        plan, note = cap.build_captain_plan({"players": []}, per_gw)
        self.assertEqual(plan, [])
        self.assertIn("нет данных", note)

    def test_horizon_limits_gameweeks(self):
        per_gw = pd.DataFrame([
            _row(1, "A", gw, 5.0) for gw in (15, 16, 17, 18, 19)
        ])
        plan, _ = cap.build_captain_plan(_squad([1]), per_gw, horizon=3)
        self.assertEqual(len(plan), 3)


class TestConfidence(unittest.TestCase):
    def test_big_gap_is_confident(self):
        per_gw = pd.DataFrame([
            _row(1, "Best", 15, 9.0), _row(2, "Far", 15, 5.0),
        ])
        plan, _ = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertEqual(plan[0]["confidence"], "уверенно")

    def test_close_gap_is_risky(self):
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 5.0), _row(2, "B", 15, 4.9),
        ])
        plan, _ = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertEqual(plan[0]["confidence"], "рискованно")

    def test_mid_gap_is_borderline(self):
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 5.5), _row(2, "B", 15, 5.0),
        ])
        plan, _ = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertEqual(plan[0]["confidence"], "на грани")


class TestPositionWarning(unittest.TestCase):
    def test_defender_flagged(self):
        per_gw = pd.DataFrame([
            _row(1, "Def", 15, 6.0, pos="DEF"),
            _row(2, "Mid", 15, 5.0, pos="MID"),
        ])
        plan, note = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertTrue(plan[0]["risky_position"])
        self.assertIn("защитника", note)

    def test_forward_not_flagged(self):
        per_gw = pd.DataFrame([
            _row(1, "Fwd", 15, 6.0, pos="FWD"),
            _row(2, "Mid", 15, 5.0, pos="MID"),
        ])
        plan, note = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertFalse(plan[0]["risky_position"])
        self.assertNotIn("защитника", note)


class TestRotationValue(unittest.TestCase):
    def test_single_captain_note(self):
        per_gw = pd.DataFrame([
            _row(1, "Best", gw, 8.0) for gw in (15, 16, 17)
        ] + [
            _row(2, "Alt", gw, 4.0) for gw in (15, 16, 17)
        ])
        _, note = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertIn("один на все", note)

    def test_rotation_gain_positive_when_alternating(self):
        # A лучше в нечётных турах, B — в чётных.
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 9.0), _row(2, "B", 15, 3.0),
            _row(1, "A", 16, 3.0), _row(2, "B", 16, 9.0),
        ])
        plan, note = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertEqual([p["captain"] for p in plan], ["A", "B"])
        summary = cap.captain_summary(plan)
        self.assertGreater(summary["gain"], 0)

    def test_summary_empty_plan(self):
        self.assertEqual(cap.captain_summary([]), {})


class TestReason(unittest.TestCase):
    def test_reason_mentions_home_and_opponent(self):
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 8.0, opp="SPURS", is_home=True),
            _row(2, "B", 15, 4.0),
        ])
        plan, _ = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertIn("дома", plan[0]["reason"])
        self.assertIn("SPURS", plan[0]["reason"])

    def test_reason_mentions_away(self):
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 8.0, is_home=False),
            _row(2, "B", 15, 4.0),
        ])
        plan, _ = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertIn("в гостях", plan[0]["reason"])

    def test_reason_mentions_double_gameweek(self):
        per_gw = pd.DataFrame([
            _row(1, "A", 15, 8.0, dgw=True),
            _row(2, "B", 15, 4.0),
        ])
        plan, _ = cap.build_captain_plan(_squad([1, 2]), per_gw)
        self.assertIn("двойной тур", plan[0]["reason"])


if __name__ == "__main__":
    unittest.main()
