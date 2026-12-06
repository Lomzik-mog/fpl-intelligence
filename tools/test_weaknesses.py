import unittest

import pandas as pd

import weaknesses as w


def _player(**kw):
    base = {
        "fpl_id": 1, "web_name": "Test", "team": "Leeds",
        "team_short": "LEE", "pos": "DEF", "price": 5.0,
        "status": "a", "chance": 100, "news": "",
        "p_start": 0.9, "minutes_sq": 80.0, "xP": 3.0,
        "starts_l4": 4, "l4_gws": 4, "mins_l4": 320,
    }
    base.update(kw)
    return base


def _squad(*players):
    return {"players": list(players), "bank": 5.0, "value": 100.0,
            "fts": 2, "rules": {"team_limit": 3}}


def _horizon(ids, xp=20.0):
    return pd.DataFrame([
        {"fpl_id": i, "xp_horizon": xp, "xp_gw15": xp / 5}
        for i in ids
    ])


class TestMinutesDiagnosis(unittest.TestCase):
    """Регресс: p_start — прогноз, starts_l4 — факт."""

    def test_started_all_but_low_p_start_is_not_no_minutes(self):
        # Justin: 4 старта из 4, но SQ даёт 62%.
        p = _player(p_start=0.62, starts_l4=4, l4_gws=4, minutes_sq=57)
        findings = w.diagnose(_squad(p), _horizon([1]), pd.DataFrame())
        kinds = [f["kind"] for f in findings]
        self.assertNotIn("мало минут", kinds)
        self.assertIn("SQ занижает минуты", kinds)

    def test_started_all_severity_is_attention(self):
        p = _player(p_start=0.62, starts_l4=4, l4_gws=4)
        findings = w.diagnose(_squad(p), _horizon([1]), pd.DataFrame())
        f = next(x for x in findings if x["kind"] == "SQ занижает минуты")
        self.assertEqual(f["severity"], "внимание")

    def test_low_p_start_and_few_starts_is_real_problem(self):
        # Kroupi: 2 старта из 4 и 67% — здесь диагноз заслужен.
        p = _player(p_start=0.67, starts_l4=2, l4_gws=4, minutes_sq=57)
        findings = w.diagnose(_squad(p), _horizon([1]), pd.DataFrame())
        f = next(x for x in findings if x["kind"] == "мало минут")
        self.assertEqual(f["severity"], "критично")
        self.assertIn("2 из 4", f["detail"])

    def test_no_start_data_still_flags(self):
        # Без истории стартов опираемся на p_start — но формулируем
        # как оценку модели, а не как факт.
        p = _player(p_start=0.4, starts_l4=None, l4_gws=None)
        findings = w.diagnose(_squad(p), _horizon([1]), pd.DataFrame())
        f = next(x for x in findings if x["kind"] == "мало минут")
        self.assertIn("модель ожидает", f["detail"])

    def test_healthy_starter_no_minutes_finding(self):
        p = _player(p_start=0.95, starts_l4=4, l4_gws=4)
        findings = w.diagnose(_squad(p), _horizon([1]), pd.DataFrame())
        self.assertFalse([x for x in findings if "минут" in x["kind"]])


class TestNoDoubleCounting(unittest.TestCase):
    def test_weak_horizon_suppressed_when_minutes_flagged(self):
        # Игрок с плохими минутами не должен получать ещё и «слабый горизонт»:
        # это следствие одной и той же причины.
        players = [
            _player(fpl_id=1, web_name="Bad", p_start=0.4, starts_l4=1,
                    l4_gws=4, minutes_sq=30),
        ] + [
            _player(fpl_id=i, web_name=f"Ok{i}", p_start=0.95,
                    starts_l4=4, l4_gws=4)
            for i in range(2, 8)
        ]
        hz = pd.DataFrame([
            {"fpl_id": 1, "xp_horizon": 2.0},
            *[{"fpl_id": i, "xp_horizon": 20.0} for i in range(2, 8)],
        ])
        findings = w.diagnose(_squad(*players), hz, pd.DataFrame())
        bad = [f for f in findings if f["fpl_id"] == 1]
        self.assertIn("мало минут", [f["kind"] for f in bad])
        self.assertNotIn("слабый горизонт", [f["kind"] for f in bad])

    def test_weak_horizon_still_reported_without_minutes_issue(self):
        players = [
            _player(fpl_id=1, web_name="Low", p_start=0.95, starts_l4=4,
                    l4_gws=4),
        ] + [
            _player(fpl_id=i, web_name=f"Ok{i}", p_start=0.95)
            for i in range(2, 8)
        ]
        hz = pd.DataFrame([
            {"fpl_id": 1, "xp_horizon": 2.0},
            *[{"fpl_id": i, "xp_horizon": 20.0} for i in range(2, 8)],
        ])
        findings = w.diagnose(_squad(*players), hz, pd.DataFrame())
        kinds = [f["kind"] for f in findings if f["fpl_id"] == 1]
        self.assertIn("слабый горизонт", kinds)


class TestInjury(unittest.TestCase):
    def test_suspended_is_critical(self):
        p = _player(status="s", chance=0, news="Suspended until 20 Dec")
        findings = w.diagnose(_squad(p), _horizon([1]), pd.DataFrame())
        f = next(x for x in findings if x["kind"] == "травма/риск")
        self.assertEqual(f["severity"], "критично")

    def test_doubtful_with_high_chance_is_attention(self):
        p = _player(status="d", chance=90)
        findings = w.diagnose(_squad(p), _horizon([1]), pd.DataFrame())
        f = next(x for x in findings if x["kind"] == "травма/риск")
        self.assertEqual(f["severity"], "внимание")


if __name__ == "__main__":
    unittest.main()
