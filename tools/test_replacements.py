import unittest

import pandas as pd

import replacements as rp


def _finding(pid, name, severity="критично"):
    return {
        "fpl_id": pid, "player": name, "team": "LEE", "pos": "DEF",
        "price": 5.0, "kind": "слабый горизонт", "severity": severity,
    }


def _squad(fts=3, players=None):
    return {
        "players": players or [],
        "bank": 10.0, "value": 100.0, "fts": fts,
        "rules": {"team_limit": 3},
        "_prices": {},
    }


def _candidates(rows):
    return pd.DataFrame(rows)


def _cand(pid, name, price, xp):
    return {
        "fpl_id": pid, "web_name": name, "team": "ARS", "pos": "DEF",
        "xp_horizon": xp, "excluded": False, "legal": True, "price": price,
    }


class TestHitCost(unittest.TestCase):
    """Штраф −4 снимается один раз, выгода копится за горизонт."""

    def test_free_transfer_has_no_cost(self):
        squad = _squad(fts=2, players=[
            {"fpl_id": 1, "web_name": "Out", "team": "LEE", "pos": "DEF",
             "price": 5.0, "sell": 5.0, "xp_horizon": 10.0}
        ])
        cands = _candidates([_cand(2, "In", 5.0, 20.0)])
        plan, _ = rp.plan_transfers(
            [_finding(1, "Out")], squad, pd.DataFrame(), cands,
            {"hit_cost": 4, "horizon_gws": 5},
        )
        self.assertEqual(plan[0]["hit_cost"], 0)
        self.assertTrue(plan[0]["within_fts"])

    def test_extra_transfer_pays_hit(self):
        # При одном свободном трансфере и двух слабых местах второй пункт
        # плана уже требует штрафа.
        players = [
            {"fpl_id": 1, "web_name": "A", "team": "LEE", "pos": "DEF",
             "price": 5.0, "sell": 5.0, "xp_horizon": 10.0},
            {"fpl_id": 2, "web_name": "B", "team": "LEE", "pos": "DEF",
             "price": 5.0, "sell": 5.0, "xp_horizon": 10.0},
        ]
        cands = _candidates([
            _cand(10, "In1", 5.0, 20.0),
            _cand(11, "In2", 5.0, 20.0),
        ])
        plan, _ = rp.plan_transfers(
            [_finding(1, "A"), _finding(2, "B")], _squad(fts=1, players=players),
            pd.DataFrame(), cands, {"hit_cost": 4, "horizon_gws": 5},
        )
        self.assertTrue(plan[0]["within_fts"])
        self.assertFalse(plan[1]["within_fts"])
        self.assertEqual(plan[1]["hit_cost"], 4)

    def test_hit_worth_it_when_delta_exceeds_cost(self):
        # Прирост 30 за 5 туров = 6/тур, штраф 4 — окупается.
        players = [
            {"fpl_id": 1, "web_name": "A", "team": "LEE", "pos": "DEF",
             "price": 4.0, "sell": 4.0, "xp_horizon": 5.0},
            {"fpl_id": 2, "web_name": "B", "team": "LEE", "pos": "DEF",
             "price": 4.0, "sell": 4.0, "xp_horizon": 5.0},
        ]
        cands = _candidates([
            _cand(10, "Good", 4.0, 40.0),
            _cand(11, "Great", 4.0, 38.0),
        ])
        plan, _ = rp.plan_transfers(
            [_finding(1, "A"), _finding(2, "B")], _squad(fts=1, players=players),
            pd.DataFrame(), cands, {"hit_cost": 4, "horizon_gws": 5},
        )
        second = plan[1]
        self.assertFalse(second["within_fts"])
        self.assertTrue(second["worth_hit"])
        self.assertGreater(second["net"], 0)

    def test_hit_not_worth_it_when_delta_small(self):
        # Прирост 12 за горизонт окупает −4, а вот прирост 2 — нет.
        players = [
            {"fpl_id": 1, "web_name": "A", "team": "LEE", "pos": "DEF",
             "price": 4.0, "sell": 4.0},
            {"fpl_id": 2, "web_name": "B", "team": "LEE", "pos": "DEF",
             "price": 4.0, "sell": 4.0},
        ]
        # Уходящие дают по 2.0 за тур: 10 за 5 туров. per_gw — построчно.
        per_gw = pd.DataFrame([
            {"fpl_id": pid, "xp": 2.0}
            for pid in (1, 2) for _ in range(5)
        ])
        cands = _candidates([
            _cand(10, "Good", 4.0, 40.0),
            _cand(11, "Marginal", 4.0, 12.0),  # прирост всего 2 за горизонт
        ])
        squad = _squad(fts=1, players=players)
        squad["bank"] = 30.0  # бюджет не должен быть узким местом теста
        plan, _ = rp.plan_transfers(
            [_finding(1, "A"), _finding(2, "B")], squad, per_gw,
            cands, {"hit_cost": 4, "horizon_gws": 5},
        )
        self.assertFalse(plan[1]["worth_hit"])
        self.assertLess(plan[1]["net"], 0)

    def test_delta_per_gw_is_horizon_share(self):
        squad = _squad(fts=3, players=[
            {"fpl_id": 1, "web_name": "Out", "team": "LEE", "pos": "DEF",
             "price": 5.0, "sell": 5.0, "xp_horizon": 10.0}
        ])
        cands = _candidates([_cand(2, "In", 5.0, 20.0)])
        plan, _ = rp.plan_transfers(
            [_finding(1, "Out")], squad, pd.DataFrame(), cands,
            {"hit_cost": 4, "horizon_gws": 5},
        )
        # 10 прироста за 5 туров = 2 за тур
        self.assertAlmostEqual(plan[0]["delta_per_gw"], 2.0, places=2)


class TestNoDuplicateBuys(unittest.TestCase):
    def test_same_player_not_offered_twice(self):
        players = [
            {"fpl_id": i, "web_name": f"Out{i}", "team": "LEE", "pos": "DEF",
             "price": 4.0, "sell": 4.0, "xp_horizon": 5.0}
            for i in (1, 2, 3)
        ]
        cands = _candidates([
            _cand(10, "Best", 4.0, 30.0),
            _cand(11, "Second", 4.0, 20.0),
            _cand(12, "Third", 4.0, 15.0),
        ])
        plan, _ = rp.plan_transfers(
            [_finding(1, "Out1"), _finding(2, "Out2"), _finding(3, "Out3")],
            _squad(fts=3, players=players), pd.DataFrame(), cands,
            {"hit_cost": 4, "horizon_gws": 5},
        )
        picked = [p["variants"][0]["web_name"] for p in plan if p["variants"]]
        self.assertEqual(len(picked), len(set(picked)))

    def test_duplicate_blocked_even_beyond_fts(self):
        # Раньше «занято» помечалось только для свободных трансферов,
        # и один кандидат предлагался на все места подряд.
        players = [
            {"fpl_id": i, "web_name": f"Out{i}", "team": "LEE", "pos": "DEF",
             "price": 4.0, "sell": 4.0, "xp_horizon": 5.0}
            for i in (1, 2, 3)
        ]
        cands = _candidates([
            _cand(10, "Best", 4.0, 30.0),
            _cand(11, "Second", 4.0, 20.0),
        ])
        plan, _ = rp.plan_transfers(
            [_finding(1, "Out1"), _finding(2, "Out2"), _finding(3, "Out3")],
            _squad(fts=1, players=players), pd.DataFrame(), cands,
            {"hit_cost": 4, "horizon_gws": 5},
        )
        picked = [p["variants"][0]["web_name"] for p in plan if p["variants"]]
        self.assertEqual(len(picked), len(set(picked)))


class TestPlanNote(unittest.TestCase):
    def test_note_counts_worthwhile_hits(self):
        players = [
            {"fpl_id": i, "web_name": f"Out{i}", "team": "LEE", "pos": "DEF",
             "price": 4.0, "sell": 4.0, "xp_horizon": 5.0}
            for i in (1, 2)
        ]
        cands = _candidates([
            _cand(10, "Good", 4.0, 60.0),
            _cand(11, "Weak", 4.0, 6.0),
        ])
        _, note = rp.plan_transfers(
            [_finding(1, "Out1"), _finding(2, "Out2")],
            _squad(fts=1, players=players), pd.DataFrame(), cands,
            {"hit_cost": 4, "horizon_gws": 5},
        )
        self.assertIn("окупается", note)


if __name__ == "__main__":
    unittest.main()
