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
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); _fixture(root)
            _w(root / "backtest" / "backtest_summary.json", {"aggregate": {"gameweeks": []}})
            r = ph.build_health(root, NOW)
            self.assertFalse(r["ok"])
            self.assertTrue(any("экзамен" in p for p in r["problems"]))

    def test_stale_snapshot_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); _fixture(root)
            r = ph.build_health(root, datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
            self.assertFalse(r["ok"])


if __name__ == "__main__":
    unittest.main()
