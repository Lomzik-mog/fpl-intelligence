import json, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
try:
    import pipeline_health as ph
except ImportError:
    from tools import pipeline_health as ph

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def _w(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj), encoding="utf-8")


def _fixture(root):
    _w(root / "latest" / "bootstrap.json", {"events": [
        {"id": 12, "deadline_time": "2026-11-27T18:30:00Z"},
        {"id": 13, "is_next": True, "deadline_time": "2026-12-01T18:30:00Z"}]})
    _w(root / "latest" / "fixtures.json", [
        {"event": 12, "finished": True}, {"event": 13, "finished": False}])
    _w(root / "forecasts" / "gw13" / "a.json", {"snapshot": {
        "target_gw": 13, "is_pre_match": True, "generated_at_utc": "2026-12-01T08:00:00Z"}})
    _w(root / "actuals" / "gw12" / "actuals_gw12.json", {"players": []})
    _w(root / "backtest" / "backtest_summary.json", {"aggregate": {"gameweeks": [12]}})
    (root / "xp").mkdir(parents=True, exist_ok=True)
    (root / "xp" / "gw13.csv").write_text("xP\n1\n", encoding="utf-8")


class TestHealth(unittest.TestCase):
    def test_all_good(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); _fixture(root)
            r = ph.build_health(root, NOW)
            self.assertTrue(r["ok"], r["problems"])

    def test_missing_exam_detected(self):
        # GW12 имеет и снимок, и факты, значит экзамен по нему обязателен.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); _fixture(root)
            _w(root / "forecasts" / "gw12" / "a.json", {"snapshot": {
                "target_gw": 12, "is_pre_match": True,
                "generated_at_utc": "2026-11-26T08:00:00Z"}})
            _w(root / "backtest" / "backtest_summary.json", {"aggregate": {"gameweeks": []}})
            r = ph.build_health(root, NOW)
            self.assertFalse(r["ok"])
            self.assertTrue(any("экзамен" in p for p in r["problems"]))

    def test_gw_without_snapshot_is_not_exam_failure(self):
        # Регрессия 06.12.2026: туры без предматчевого снимка (1..11)
        # невозможно проверить, поэтому они не должны красить отчёт.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); _fixture(root)
            r = ph.build_health(root, NOW)
            self.assertNotIn(12, r["checks"]["examinable_gws"])
            self.assertIn(12, r["checks"]["exam_skipped_no_snapshot"])
            self.assertEqual(r["checks"]["exam_missing"], [])

    def test_empty_xp_file_detected(self):
        # Файл существует, но xP пустой — именно эта дыра скрыла поломку
        # фида Sideline Quant на GW14-GW15.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); _fixture(root)
            (root / "xp" / "gw13.csv").write_text(
                "web_name,xP\nA,\nB,\nC,\n", encoding="utf-8")
            r = ph.build_health(root, NOW)
            self.assertFalse(r["ok"])
            self.assertTrue(any("почти пустой" in p for p in r["problems"]))
            self.assertEqual(r["checks"]["next_gw_xp_fill_ratio"], 0.0)

    def test_partially_filled_xp_below_threshold_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); _fixture(root)
            (root / "xp" / "gw13.csv").write_text(
                "web_name,xP\nA,1.0\nB,\nC,\n", encoding="utf-8")
            r = ph.build_health(root, NOW)
            self.assertFalse(r["ok"])
            self.assertAlmostEqual(r["checks"]["next_gw_xp_fill_ratio"], 1 / 3, places=3)

    def test_stale_sideline_quant_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); _fixture(root)
            _w(root / "latest" / "sideline_quant_meta.json", {
                "gameweek": 13, "generated_at": "2026-11-25T03:00:00Z", "status": "updated"})
            r = ph.build_health(root, NOW)
            self.assertFalse(r["ok"])
            self.assertTrue(any("Sideline Quant" in p for p in r["problems"]))

    def test_sideline_quant_unavailable_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); _fixture(root)
            _w(root / "latest" / "sideline_quant_meta.json", {
                "gameweek": 13, "generated_at": "2026-12-01T03:00:00Z", "status": "unavailable"})
            r = ph.build_health(root, NOW)
            self.assertFalse(r["ok"])
            self.assertTrue(any("недоступен" in p for p in r["problems"]))

    def test_stale_snapshot_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); _fixture(root)
            r = ph.build_health(root, datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
            self.assertFalse(r["ok"])


if __name__ == "__main__":
    unittest.main()
