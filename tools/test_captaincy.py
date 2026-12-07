import json
import shutil
import tempfile
import unittest
from pathlib import Path
import pandas as pd
import captaincy as cap


def _xp():
    return pd.DataFrame([
        {"fpl_id": 1, "web_name": "A", "team": "T1", "pos": "MID", "opponents": "X",
         "xP": 5.0, "p_start": 0.9, "p60": 0.8, "xp_cs": 0.5, "ownership": 15, "price": 12.0},
        {"fpl_id": 2, "web_name": "B", "team": "T2", "pos": "DEF", "opponents": "Y",
         "xP": 4.0, "p_start": 0.95, "p60": 0.9, "xp_cs": 3.0, "ownership": 8, "price": 6.0},
        {"fpl_id": 3, "web_name": "C", "team": "T3", "pos": "FWD", "opponents": "Z",
         "xP": 3.5, "p_start": 0.6, "p60": 0.5, "xp_cs": 0, "ownership": 25, "price": 9.0},
        {"fpl_id": 4, "web_name": "D", "team": "T4", "pos": "MID", "opponents": "W",
         "xP": 4.5, "p_start": 0.85, "p60": 0.75, "xp_cs": 0.2, "ownership": 5, "price": 10.0},
    ])


class TestCaptaincy(unittest.TestCase):
    def test_top_by_xp(self):
        d = cap.captaincy(_xp(), min_p_start=0.7, top_n=3)
        self.assertEqual(len(d), 3)
        self.assertEqual(d.iloc[0]["web_name"], "A")
        self.assertIn("floor", d.columns)
        self.assertIn("ceiling", d.columns)
        self.assertIn("risk_label", d.columns)

    def test_filters_low_p_start(self):
        d = cap.captaincy(_xp(), min_p_start=0.7, top_n=10)
        self.assertNotIn(3, d["fpl_id"].values if "fpl_id" in d.columns else [])

    def test_risk_def_higher_than_mid(self):
        d = cap.captaincy(_xp(), min_p_start=0.7, top_n=10)
        a_risk = d[d["web_name"] == "A"].iloc[0]["risk"]
        b_risk = d[d["web_name"] == "B"].iloc[0]["risk"]
        self.assertGreater(b_risk, a_risk)


class TestDifferentials(unittest.TestCase):
    def test_filters_ownership(self):
        d = cap.differentials(_xp(), max_ownership=20.0, min_p_start=0.5, top_n=10)
        self.assertTrue((d["ownership"] <= 20).all())
        self.assertNotIn("C", d["web_name"].values)

    def test_diff_score_formula(self):
        d = cap.differentials(_xp(), max_ownership=20.0, min_p_start=0.5, top_n=10)
        row = d[d["web_name"] == "A"].iloc[0]
        expected = 5.0 * (1 - 15/100) * 0.9
        self.assertAlmostEqual(row["diff_score"], expected, places=1)


class TestDetectTargetGW(unittest.TestCase):
    def mkdtemp(self):
        """Временный каталог, который удалится после теста.

        Раньше каталоги копились в рабочей папке проекта: они создаются
        под другим SID, и убрать их потом нельзя без прав администратора.
        """
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        return tmp

    def _make_bootstrap(self, events):
        tmp = self.mkdtemp()
        (tmp / "latest").mkdir()
        boot = {"events": events, "elements": [], "teams": []}
        (tmp / "latest" / "bootstrap.json").write_text(json.dumps(boot), encoding="utf-8")
        return tmp

    def test_is_next_event(self):
        tmp = self._make_bootstrap([
            {"id": 11, "is_current": True, "is_next": False},
            {"id": 12, "is_current": False, "is_next": True},
        ])
        self.assertEqual(cap._detect_target_gw(tmp), 12)

    def test_fallback_to_current_plus_one(self):
        tmp = self._make_bootstrap([
            {"id": 11, "is_current": True, "is_next": False},
        ])
        self.assertEqual(cap._detect_target_gw(tmp), 12)

    def test_missing_bootstrap_raises(self):
        tmp = self.mkdtemp()
        with self.assertRaises(FileNotFoundError):
            cap._detect_target_gw(tmp)

    def test_no_events_raises(self):
        tmp = self._make_bootstrap([])
        with self.assertRaises(ValueError):
            cap._detect_target_gw(tmp)


class TestLoadXPAndBootstrap(unittest.TestCase):
    def mkdtemp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        return tmp

    def _setup(self, gw=12, with_xp=True):
        tmp = self.mkdtemp()
        (tmp / "latest").mkdir()
        boot = {
            "events": [{"id": gw, "is_next": True}],
            "elements": [{"id": 1, "web_name": "X", "team": 1, "element_type": 3,
                          "selected_by_percent": 10, "now_cost": 100}],
            "teams": [{"id": 1, "name": "T"}]
        }
        (tmp / "latest" / "bootstrap.json").write_text(json.dumps(boot), encoding="utf-8")
        (tmp / "xp").mkdir(exist_ok=True)
        if with_xp:
            xp = pd.DataFrame([{"fpl_id": 1, "web_name": "X", "team": "T", "pos": "MID",
                                "opponents": "Y", "xP": 5.0, "p_start": 0.9, "p60": 0.8,
                                "xp_cs": 0.5}])
            xp.to_csv(tmp / "xp" / f"gw{gw:02d}.csv", index=False, encoding="utf-8-sig")
        return tmp

    def test_auto_detect_gw(self):
        tmp = self._setup(gw=12)
        xp, gw, err = cap.load_xp_and_bootstrap(tmp)
        self.assertIsNone(err)
        self.assertEqual(gw, 12)
        self.assertEqual(len(xp), 1)

    def test_explicit_gw(self):
        tmp = self._setup(gw=12)
        xp, gw, err = cap.load_xp_and_bootstrap(tmp, target_gw=12)
        self.assertIsNone(err)
        self.assertEqual(gw, 12)

    def test_missing_xp_file(self):
        tmp = self._setup(gw=12, with_xp=False)
        xp, gw, err = cap.load_xp_and_bootstrap(tmp, target_gw=12)
        self.assertIsNotNone(err)
        self.assertIn("нет xP для GW12", err)

    def test_missing_xp_dir(self):
        tmp = self.mkdtemp()
        (tmp / "latest").mkdir()
        (tmp / "latest" / "bootstrap.json").write_text(json.dumps({
            "events": [{"id": 12, "is_next": True}],
            "elements": [], "teams": []
        }), encoding="utf-8")
        xp, gw, err = cap.load_xp_and_bootstrap(tmp)
        self.assertIsNotNone(err)
        self.assertIn("нет папки data/xp", err)
