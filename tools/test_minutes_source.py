import unittest
import minutes_source as ms

def row(sq=None, own=None, tfc=1, pos="MID", pid=1):
    r = {"fpl_id": pid, "web_name": "X", "position": pos, "target_fixture_count": tfc}
    if sq is not None: r["sideline_quant"] = sq
    if own is not None: r["own_model"] = own
    return r

class TestResolver(unittest.TestCase):
    def test_sq_primary(self):
        r = ms.resolve_minutes(row(sq={"available": True, "expected_minutes_gw": 85,
                                       "start_prob_mean": 0.9, "start60_prob_mean": 0.8}))
        self.assertEqual(r["source"], "sideline_quant")
        self.assertEqual(r["expected_minutes_gw"], 85)
        self.assertEqual(r["start_prob"], 0.9)
        self.assertEqual(r["reason"], "ok")
    def test_no_sq_is_none_not_own(self):
        r = ms.resolve_minutes(row(sq=None, own={"expected_minutes_gw": 90, "start_prob_any_gw": 0.95}))
        self.assertIsNone(r["expected_minutes_gw"])
        self.assertIsNone(r["source"])
        self.assertEqual(r["reason"], "sq_unavailable")
    def test_unavailable_flag(self):
        r = ms.resolve_minutes(row(sq={"available": False, "expected_minutes_gw": 80}))
        self.assertEqual(r["reason"], "sq_unavailable")
    def test_missing_minutes(self):
        r = ms.resolve_minutes(row(sq={"available": True}))
        self.assertEqual(r["reason"], "sq_minutes_missing")
    def test_bad_prob_becomes_none(self):
        r = ms.resolve_minutes(row(sq={"available": True, "expected_minutes_gw": 80, "start_prob_mean": 1.4}))
        self.assertEqual(r["expected_minutes_gw"], 80)
        self.assertIsNone(r["start_prob"])
    def test_policy_constants(self):
        self.assertEqual(ms.PRIMARY_SOURCE, "sideline_quant")
        self.assertFalse(ms.FALLBACK_TO_OWN)
    def test_table_counts(self):
        snap = {"players": [row(sq={"available": True, "expected_minutes_gw": 80}, pid=1),
                            row(sq=None, pid=2),
                            row(sq={"available": True}, pid=3)]}
        t = ms.build_minutes_table(snap)
        self.assertEqual(t["total"], 3)
        self.assertEqual(t["with_sq"], 1)
        self.assertEqual(t["reasons"]["sq_unavailable"], 1)
        self.assertEqual(t["reasons"]["sq_minutes_missing"], 1)

if __name__ == "__main__":
    unittest.main()
