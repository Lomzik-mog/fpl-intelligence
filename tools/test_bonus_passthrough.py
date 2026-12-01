import unittest
try:
    import minutes_source as msrc
except ImportError:
    from tools import minutes_source as msrc


class TestBonusPassthrough(unittest.TestCase):
    def _row(self, **extra):
        sq = {"available": True, "expected_minutes_gw": 80.0,
              "start_prob_mean": 0.9, "start60_prob_mean": 0.85}
        sq.update(extra)
        return {"fpl_id": 1, "position": "MID", "sideline_quant": sq}

    def test_passes_bonus_and_defcon(self):
        r = msrc.resolve_minutes(self._row(bonus_gw=0.42, defcon_gw=0.2))
        self.assertAlmostEqual(r["bonus_gw"], 0.42)
        self.assertAlmostEqual(r["defcon_gw"], 0.2)

    def test_missing_fields_are_none(self):
        r = msrc.resolve_minutes(self._row())
        self.assertIsNone(r["bonus_gw"])
        self.assertIsNone(r["defcon_gw"])

    def test_unavailable_sq_keeps_keys(self):
        r = msrc.resolve_minutes({"fpl_id": 2, "sideline_quant": None})
        self.assertIsNone(r["bonus_gw"])
        self.assertIsNone(r["defcon_gw"])
        self.assertEqual(r["reason"], "sq_unavailable")

    def test_rejects_nonnumeric_and_bool(self):
        r = msrc.resolve_minutes(self._row(bonus_gw="abc", defcon_gw=True))
        self.assertIsNone(r["bonus_gw"])
        self.assertIsNone(r["defcon_gw"])


if __name__ == "__main__":
    unittest.main()
