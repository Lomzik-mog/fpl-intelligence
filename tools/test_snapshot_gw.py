import json, tempfile, unittest
from pathlib import Path
try:
    import minutes_source as msrc
except ImportError:
    from tools import minutes_source as msrc


class TestLatestSnapshotGW(unittest.TestCase):
    def _snap(self, root, gw, ts):
        d = root / "forecasts" / ("gw%02d" % gw)
        d.mkdir(parents=True, exist_ok=True)
        p = d / ("forecast_%s.json" % ts)
        p.write_text(json.dumps({"snapshot": {"generated_at_utc": ts, "is_pre_match": True}}), encoding="utf-8")
        return p

    def test_filters_by_target_gw(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._snap(root, 13, "2026-11-30T17-44-38Z")
            self._snap(root, 14, "2026-12-02T05-00-00Z")
            self.assertEqual(msrc.latest_snapshot(root, 13)[1].parent.name, "gw13")
            self.assertEqual(msrc.latest_snapshot(root, 14)[1].parent.name, "gw14")

    def test_none_when_target_missing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._snap(root, 13, "2026-11-30T17-44-38Z")
            self.assertIsNone(msrc.latest_snapshot(root, 14))

    def test_default_keeps_global_newest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._snap(root, 13, "2026-11-30T17-44-38Z")
            self._snap(root, 14, "2026-12-02T05-00-00Z")
            self.assertEqual(msrc.latest_snapshot(root)[1].parent.name, "gw14")

    def test_picks_newest_within_target(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._snap(root, 14, "2026-12-02T05-00-00Z")
            self._snap(root, 14, "2026-12-02T08-30-00Z")
            self.assertEqual(msrc.latest_snapshot(root, 14)[1].name, "forecast_2026-12-02T08-30-00Z.json")


if __name__ == "__main__":
    unittest.main()
