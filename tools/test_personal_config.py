import unittest

import personal_config as pc


class TestExclusion(unittest.TestCase):
    def setUp(self):
        self.cfg = {
            "exclude_buy": ["Erling Haaland"],
        }
        self.cfg["_excluded_norm"] = {pc._norm("Erling Haaland")}
        self.cfg["_excluded_surname"] = {pc._surname("Erling Haaland")}

    def test_full_name_excluded(self):
        self.assertTrue(pc.is_excluded("Erling Haaland", self.cfg))

    def test_web_name_excluded(self):
        # FPL в web_name пишет только фамилию — запрет обязан срабатывать.
        self.assertTrue(pc.is_excluded("Haaland", self.cfg))

    def test_case_and_spacing(self):
        for name in ("HAALAND", "haaland", "  Haaland  "):
            self.assertTrue(pc.is_excluded(name, self.cfg), name)

    def test_initials(self):
        self.assertTrue(pc.is_excluded("E. Haaland", self.cfg))

    def test_other_players_not_excluded(self):
        for name in ("Isak", "Ødegaard", "Kroupi.Jr", "Van Hecke"):
            self.assertFalse(pc.is_excluded(name, self.cfg), name)

    def test_empty_name(self):
        self.assertFalse(pc.is_excluded("", self.cfg))
        self.assertFalse(pc.is_excluded(None, self.cfg))

    def test_diacritics_normalised(self):
        cfg = {"exclude_buy": [], "_excluded_norm": {pc._norm("Odegaard")},
               "_excluded_surname": {"odegaard"}}
        # Ø в FPL-данных должен совпасть с записью без диакритики.
        self.assertTrue(pc.is_excluded("Ødegaard", cfg))


class TestConfig(unittest.TestCase):
    def test_defaults_present(self):
        cfg = pc.load_config("nonexistent.json")
        self.assertEqual(cfg["horizon_gws"], 5)
        self.assertIn("Erling Haaland", cfg["exclude_buy"])

    def test_real_config_file_loads(self):
        cfg = pc.load_config("config/personal.json")
        self.assertIn("exclude_buy", cfg)
        self.assertTrue(pc.is_excluded("Haaland", cfg))


if __name__ == "__main__":
    unittest.main()
