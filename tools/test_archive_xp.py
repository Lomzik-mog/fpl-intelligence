import json
import tempfile
import unittest
from pathlib import Path
import pandas as pd
import xp_model as xm
import minutes_source as msrc


def _inputs():
    elements = {1: {"id": 1, "web_name": "X", "team": 1, "element_type": 3,
                    "saves": 0, "minutes": 900, "yellow_cards": 0, "red_cards": 0}}
    team_names = {1: "A", 2: "B"}
    fixtures = [{"event": 13, "team_h": 1, "team_a": 2}]
    ms_p = pd.DataFrame([{"Player": "X", "Team": "A", "xG": 0.5,
                          "Open-Play xGA": 0.2, "SP xGA": 0.0}])
    ms_t = pd.DataFrame([{"Team": "A", "xG (11v11)": 2.0, "xGA (11v11)": 1.0},
                         {"Team": "B", "xG (11v11)": 1.0, "xGA (11v11)": 2.0}])
    pmap = pd.DataFrame([{"fpl_id": 1, "ms_name": "X", "status": "Matched"}])
    return elements, team_names, fixtures, ms_p, ms_t, pmap


def _mins():
    pseudo = {"fpl_id": 1, "sideline_quant": {"available": True,
              "expected_minutes_gw": 90, "start_prob_mean": 1.0, "start60_prob_mean": 0.9}}
    return {1: msrc.resolve_minutes(pseudo)}


class TestXPArchive(unittest.TestCase):
    def test_core_components(self):
        rows = xm.compute_xp_rows(*_inputs(), _mins())
        r = rows[0]
        self.assertAlmostEqual(r["xp_goals"], 2.5, places=3)   # 0.5 xG * 5 (MID)
        self.assertAlmostEqual(r["xp_assists"], 0.6, places=3) # 0.2 xA * 3
        self.assertAlmostEqual(r["xp_app"], 1.9, places=3)     # 2*0.9 + 0.1
        self.assertAlmostEqual(r["xP"], 5.48, places=2)        # + CS 0.9*e^-0.633

    def test_no_minutes_is_none(self):
        rows = xm.compute_xp_rows(*_inputs(), {})
        self.assertIsNone(rows[0]["xP"])

    def test_xp_map_from_sq_tmp(self):
        elements, team_names, fixtures, ms_p, ms_t, pmap = _inputs()
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "latest").mkdir()
            (d / "markstats").mkdir()
            boot = {"elements": list(elements.values()),
                    "teams": [{"id": 1, "name": "A"}, {"id": 2, "name": "B"}],
                    "events": [{"id": 13, "is_next": True}]}
            (d / "latest" / "bootstrap.json").write_text(json.dumps(boot), encoding="utf-8")
            (d / "latest" / "fixtures.json").write_text(json.dumps(fixtures), encoding="utf-8")
            ms_p.to_csv(d / "markstats" / "pl_perf_latest.csv", index=False)
            ms_t.to_csv(d / "markstats" / "team_perf_latest.csv", index=False)
            pmap.to_csv(d / "player_map.csv", sep=";", index=False)
            sq = [{"player_id": 1, "sq_e_mins_gw": 90,
                   "sq_p_start_mean": 1.0, "sq_p_start60_mean": 0.9}]
            m = xm.xp_map_from_sq(d, 13, sq)
            self.assertAlmostEqual(m[1]["xP"], 5.48, places=2)


if __name__ == "__main__":
    unittest.main()
