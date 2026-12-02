"""Unit tests for tools/forecast_archive.py covering ТЗ archive scenarios."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from tools.forecast_archive import (
    ArchiveError,
    archive_current_forecast,
    build_forecast_snapshot,
    write_forecast_snapshot,
)


def _make_sample_dataset(
    base_dir: Path,
    *,
    sq_gw: int = 12,
    include_sq: bool = True,
    corrupt_sq: bool = False,
) -> Path:
    latest = base_dir / "latest"
    history = base_dir / "history"
    latest.mkdir(parents=True, exist_ok=True)
    history.mkdir(parents=True, exist_ok=True)

    bootstrap = {
        "events": [
            {
                "id": 11,
                "finished": True,
                "is_current": False,
                "is_next": False,
                "deadline_time": "2026-11-20T18:30:00Z",
            },
            {
                "id": 12,
                "finished": False,
                "is_current": False,
                "is_next": True,
                "deadline_time": "2026-11-27T18:30:00Z",
            },
        ],
        "teams": [
            {"id": 1, "name": "Arsenal", "short_name": "ARS"},
            {"id": 2, "name": "Chelsea", "short_name": "CHE"},
            {"id": 3, "name": "Blank FC", "short_name": "BLK"},
        ],
        "elements": [
            {
                "id": 101,
                "web_name": "RegularStarter",
                "team": 1,
                "element_type": 3,
                "minutes": 900,
                "starts": 10,
                "status": "a",
                "chance_of_playing_next_round": 100,
            },
            {
                "id": 102,
                "web_name": "ZeroMinutesBench",
                "team": 1,
                "element_type": 2,
                "minutes": 0,
                "starts": 0,
                "status": "a",
                "chance_of_playing_next_round": 100,
            },
            {
                "id": 103,
                "web_name": "DoubleGwStar",
                "team": 2,
                "element_type": 4,
                "minutes": 850,
                "starts": 10,
                "status": "a",
                "chance_of_playing_next_round": 100,
            },
            {
                "id": 104,
                "web_name": "BlankGwPlayer",
                "team": 3,
                "element_type": 3,
                "minutes": 720,
                "starts": 8,
                "status": "a",
                "chance_of_playing_next_round": 100,
            },
            {
                "id": 105,
                "web_name": "UnknownAvailNew",
                "team": 2,
                "element_type": 3,
                "minutes": 0,
                "starts": 0,
                "status": "u",
                "chance_of_playing_next_round": None,
            },
        ],
    }

    fixtures = [
        *[
            {
                "id": idx,
                "event": 11,
                "team_h": 1,
                "team_a": 2,
                "kickoff_time": f"2026-11-{10 + idx:02d}T15:00:00Z",
                "started": True,
                "finished": True,
            }
            for idx in range(1, 11)
        ],
        {
            "id": 201,
            "event": 12,
            "team_h": 1,
            "team_a": 2,
            "kickoff_time": "2026-11-27T20:00:00Z",
            "started": False,
            "finished": False,
        },
        {
            "id": 202,
            "event": 12,
            "team_h": 2,
            "team_a": 99,
            "kickoff_time": "2026-11-29T16:30:00Z",
            "started": False,
            "finished": False,
        },
    ]

    live_gw11 = {
        "elements": [
            {"id": 101, "stats": {"minutes": 90, "starts": 1}},
            {"id": 102, "stats": {"minutes": 0, "starts": 0}},
            {"id": 103, "stats": {"minutes": 85, "starts": 1}},
            {"id": 105, "stats": {"minutes": 0, "starts": 0}},
        ]
    }

    (latest / "bootstrap.json").write_text(json.dumps(bootstrap), encoding="utf-8")
    (latest / "fixtures.json").write_text(json.dumps(fixtures), encoding="utf-8")
    (history / "live_gw11.json").write_text(json.dumps(live_gw11), encoding="utf-8")

    if include_sq:
        if corrupt_sq:
            (latest / "sideline_quant.json").write_text("{broken json", encoding="utf-8")
        else:
            sq_payload = {
                "metadata": {
                    "schema_version": "1",
                    "gameweek": sq_gw,
                    "generated_at": "2026-11-27T12:00:00Z",
                    "n_players": 2,
                    "n_rows": 3,
                    "licence": "CC BY 4.0",
                    "attribution": "Sideline Quant — https://sidelinequant.com (CC BY 4.0)",
                    "source_url": "https://sidelinequant.com/data",
                    "feed_url": "https://sidelinequant.com/data/latest.json",
                },
                "rows": [
                    {
                        "player_id": 101,
                        "fixture_id": 201,
                        "gameweek": sq_gw,
                        "xP": 5.5,
                        "e_mins": 85.0,
                        "p_start": 0.95,
                        "p_start60": 0.88,
                        "rates_source": "pinnacle",
                    },
                    {
                        "player_id": 103,
                        "fixture_id": 201,
                        "gameweek": sq_gw,
                        "xP": 6.1,
                        "e_mins": 82.0,
                        "p_start": 0.92,
                        "p_start60": 0.85,
                        "rates_source": "pinnacle",
                    },
                    {
                        "player_id": 103,
                        "fixture_id": 202,
                        "gameweek": sq_gw,
                        "xP": 5.9,
                        "e_mins": 78.0,
                        "p_start": 0.88,
                        "p_start60": 0.80,
                        "rates_source": "pinnacle",
                    },
                ],
            }
            (latest / "sideline_quant.json").write_text(json.dumps(sq_payload), encoding="utf-8")

    return base_dir


class ForecastArchiveTests(unittest.TestCase):
    def test_pre_match_archive_normal_blank_dgw_and_scales(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _make_sample_dataset(Path(tmp))
            now = datetime(2026, 11, 27, 17, 0, tzinfo=timezone.utc)
            res = archive_current_forecast(
                data_dir=data_dir,
                now_utc=now,
                snapshot_trigger="unit_test",
            )
            self.assertTrue(res.snapshot_path.exists())
            saved = json.loads(res.snapshot_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["schema_version"], 1)
            self.assertTrue(saved["snapshot"]["is_pre_match"])
            self.assertTrue(saved["snapshot"]["is_pre_deadline"])
            self.assertEqual(saved["provenance"]["summary"]["players_in_blank_gw"], 1)
            self.assertEqual(saved["provenance"]["summary"]["players_in_double_gw"], 2)

            by_id = {p["fpl_id"]: p for p in saved["players"]}
            p101 = by_id[101]
            self.assertEqual(p101["target_fixture_count"], 1)
            self.assertGreaterEqual(p101["own_model"]["start_prob_per_fixture"], 0.0)
            self.assertLessEqual(p101["own_model"]["start_prob_per_fixture"], 1.0)
            self.assertAlmostEqual(p101["sideline_quant"]["expected_minutes_gw"], 85.0)

            # Zero-minute player with live history observation stays 0.0
            p102 = by_id[102]
            self.assertEqual(p102["own_model"]["expected_minutes_gw"], 0.0)

            # DGW player aggregates 2 fixtures
            p103 = by_id[103]
            self.assertEqual(p103["target_fixture_count"], 2)
            self.assertEqual(p103["sideline_quant"]["fixture_count"], 2)
            self.assertAlmostEqual(p103["sideline_quant"]["expected_minutes_gw"], 160.0)
            self.assertAlmostEqual(p103["sideline_quant"]["start_prob_mean"], 0.90)

            # Blank GW player has 0 target fixtures and 0 expected minutes
            p104 = by_id[104]
            self.assertEqual(p104["target_fixture_count"], 0)
            self.assertEqual(p104["own_model"]["expected_minutes_gw"], 0.0)
            self.assertIsNone(p104["sideline_quant"])

            # Unknown availability player has None projection, not 0
            p105 = by_id[105]
            self.assertIsNone(p105["own_model"]["expected_minutes_gw"])

    def test_refuses_overwrite_of_existing_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _make_sample_dataset(Path(tmp))
            now = datetime(2026, 11, 27, 17, 0, tzinfo=timezone.utc)
            archive_current_forecast(data_dir=data_dir, now_utc=now)
            with self.assertRaises(ArchiveError):
                archive_current_forecast(data_dir=data_dir, now_utc=now)

    def test_refuses_snapshot_at_or_after_first_kickoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _make_sample_dataset(Path(tmp))
            at_kickoff = datetime(2026, 11, 27, 20, 0, tzinfo=timezone.utc)
            after_kickoff = datetime(2026, 11, 27, 20, 5, tzinfo=timezone.utc)
            with self.assertRaises(ArchiveError):
                build_forecast_snapshot(data_dir=data_dir, now_utc=at_kickoff)
            with self.assertRaises(ArchiveError):
                build_forecast_snapshot(data_dir=data_dir, now_utc=after_kickoff)

    def test_missing_sq_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_dir = _make_sample_dataset(Path(tmp) / "m", include_sq=False)
            now = datetime(2026, 11, 27, 17, 0, tzinfo=timezone.utc)
            with self.assertRaises(ArchiveError):
                build_forecast_snapshot(data_dir=missing_dir, now_utc=now)

    def test_corrupt_sq_soft_skips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            corrupt_dir = _make_sample_dataset(Path(tmp) / "c", include_sq=True, corrupt_sq=True)
            now = datetime(2026, 11, 27, 17, 0, tzinfo=timezone.utc)
            result = build_forecast_snapshot(data_dir=corrupt_dir, now_utc=now)
            self.assertIsInstance(result, dict)
            warnings = result.get("provenance", {}).get("warnings", [])
            self.assertTrue(any("Sideline Quant" in w for w in warnings))
            players = result.get("players", [])
            if players:
                self.assertIsNone(players[0].get("sideline_quant"))

    def test_wrong_gw_sq_soft_skips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wrong_gw_dir = _make_sample_dataset(Path(tmp) / "w", sq_gw=11)
            now = datetime(2026, 11, 27, 17, 0, tzinfo=timezone.utc)
            result = build_forecast_snapshot(data_dir=wrong_gw_dir, now_utc=now)
            self.assertIsInstance(result, dict)
            warnings = result.get("provenance", {}).get("warnings", [])
            self.assertTrue(any("Sideline Quant" in w for w in warnings))

    def test_write_refuses_non_pre_match_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _make_sample_dataset(Path(tmp))
            now = datetime(2026, 11, 27, 17, 0, tzinfo=timezone.utc)
            payload = build_forecast_snapshot(data_dir=data_dir, now_utc=now)
            payload["snapshot"]["is_pre_match"] = False
            with self.assertRaises(ArchiveError):
                write_forecast_snapshot(payload, data_dir / "forecasts")


if __name__ == "__main__":
    unittest.main()
