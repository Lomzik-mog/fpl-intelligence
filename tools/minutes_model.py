"""Experimental FPL expected-minutes model.

Inputs:
- FPL bootstrap (season-to-date minutes/starts and availability)
- FPL fixtures (team fixtures by Gameweek)
- data/history/live_gwN.json (minutes/starts by player and completed GW)

This is a transparent heuristic baseline, not a trained/calibrated model and not xP.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

MODEL_VERSION = "minutes-v0.1"
DEFAULT_LOOKBACK_FIXTURES = 5
RECENCY_DECAY = 0.78
MAX_RECENT_BLEND = 0.80


def _number(value: Any, default: float | None = None) -> float | None:
    try:
        if value is None or value == "":
            return default
        result = float(value)
        if not math.isfinite(result):
            return default
        return result
    except (TypeError, ValueError):
        return default


def _load_live_file(path: Path) -> dict[int, dict[str, Any]]:
    with path.open("r", encoding="utf-8") as file:
        payload = json.load(file)
    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        raise ValueError(f"Некорректный формат {path.name}: ожидается объект с elements[]")
    result: dict[int, dict[str, Any]] = {}
    for row in payload["elements"]:
        if not isinstance(row, dict) or row.get("id") is None:
            continue
        player_id = int(row["id"])
        if player_id in result:
            raise ValueError(f"Повторный player ID {player_id} в {path.name}")
        stats = row.get("stats") or {}
        if not isinstance(stats, dict):
            raise ValueError(f"Некорректный stats для player ID {player_id} в {path.name}")
        result[player_id] = stats
    return result


def _availability(player: dict[str, Any]) -> tuple[float | None, str]:
    """Return availability factor and an explicit source-status explanation."""
    chance = _number(player.get("chance_of_playing_next_round"))
    status = str(player.get("status") or "").lower()
    if chance is not None:
        chance = min(100.0, max(0.0, chance))
        return chance / 100.0, f"FPL availability: {chance:.0f}%"
    if status == "a":
        return 1.0, "FPL status: available"
    if status in {"d", "i", "s", "u", "n"}:
        return None, f"FPL status '{status}' without next-round probability"
    return None, "FPL availability is unknown"


def _weighted_mean(values: list[float], ages: list[int]) -> float | None:
    if not values:
        return None
    weights = [RECENCY_DECAY ** age for age in ages]
    denom = sum(weights)
    if denom <= 0:
        return None
    return sum(value * weight for value, weight in zip(values, weights)) / denom


def build_minutes_projection(
    bootstrap: dict[str, Any],
    fixtures: list[dict[str, Any]],
    history_dir: str | Path,
    target_gw: int,
    lookback_fixtures: int = DEFAULT_LOOKBACK_FIXTURES,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build per-player minutes projections for a target GW.

    Recent observations are constructed from the latest completed team fixtures.
    For a Double Gameweek, the FPL live event total is divided by the team's number
    of fixtures in that GW and treated as a per-fixture average. The output GW
    projection is per-fixture minutes multiplied by the target GW fixture count.

    Missing historical live files reduce recent-history coverage; they are never
    interpreted as zero minutes.
    """
    if lookback_fixtures < 1:
        raise ValueError("lookback_fixtures должен быть не меньше 1")
    if not isinstance(bootstrap, dict) or not all(k in bootstrap for k in ("elements", "teams", "events")):
        raise ValueError("bootstrap должен содержать elements, teams и events")
    if not isinstance(fixtures, list):
        raise ValueError("fixtures должен быть списком")

    players = bootstrap["elements"]
    events = bootstrap["events"]
    player_ids = [int(p["id"]) for p in players]
    if len(player_ids) != len(set(player_ids)):
        raise ValueError("В bootstrap повторяются player ID")

    finished_gws = sorted(
        int(event["id"])
        for event in events
        if event.get("finished") and int(event["id"]) < int(target_gw)
    )

    fixtures_by_gw_team: dict[tuple[int, int], int] = {}
    target_fixtures_by_team: dict[int, int] = {}
    season_started_fixtures_by_team: dict[int, int] = {}
    for fixture in fixtures:
        event_id = fixture.get("event")
        home_id = fixture.get("team_h")
        away_id = fixture.get("team_a")
        if event_id is None or home_id is None or away_id is None:
            continue
        event_id = int(event_id)
        home_id = int(home_id)
        away_id = int(away_id)
        if event_id in finished_gws and fixture.get("finished", True):
            fixtures_by_gw_team[(event_id, home_id)] = fixtures_by_gw_team.get((event_id, home_id), 0) + 1
            fixtures_by_gw_team[(event_id, away_id)] = fixtures_by_gw_team.get((event_id, away_id), 0) + 1
        # Bootstrap cumulative minutes/starts can already include matches from
        # an in-progress GW. Count every fixture before target_gw that has started
        # or finished, rather than finished Gameweeks only.
        if event_id < int(target_gw) and (fixture.get("started") or fixture.get("finished")):
            season_started_fixtures_by_team[home_id] = season_started_fixtures_by_team.get(home_id, 0) + 1
            season_started_fixtures_by_team[away_id] = season_started_fixtures_by_team.get(away_id, 0) + 1
        if event_id == int(target_gw):
            target_fixtures_by_team[home_id] = target_fixtures_by_team.get(home_id, 0) + 1
            target_fixtures_by_team[away_id] = target_fixtures_by_team.get(away_id, 0) + 1

    history_path = Path(history_dir)
    live_by_gw: dict[int, dict[int, dict[str, Any]]] = {}
    available_gws: list[int] = []
    live_errors: list[str] = []
    for gw in finished_gws:
        path = history_path / f"live_gw{gw}.json"
        if not path.exists():
            continue
        try:
            live_by_gw[gw] = _load_live_file(path)
            available_gws.append(gw)
        except Exception as exc:
            live_errors.append(f"GW{gw}: {exc}")

    rows: list[dict[str, Any]] = []
    for player in players:
        player_id = int(player["id"])
        team_id = int(player.get("team") or 0)
        target_fixture_count = int(target_fixtures_by_team.get(team_id, 0))
        team_started_fixtures = int(season_started_fixtures_by_team.get(team_id, 0))

        season_minutes = max(0.0, _number(player.get("minutes"), 0.0) or 0.0)
        season_starts = max(0.0, _number(player.get("starts"), 0.0) or 0.0)
        has_season_minutes_sample = team_started_fixtures > 0 and (season_minutes > 0 or season_starts > 0)
        season_minutes_per_fixture = (
            min(90.0, season_minutes / team_started_fixtures)
            if has_season_minutes_sample else None
        )
        season_start_rate = (
            min(1.0, max(0.0, season_starts / team_started_fixtures))
            if has_season_minutes_sample else None
        )

        # Select the latest N team-fixture slots before target_gw. A missing
        # live file occupies a slot but is not misread as a zero-minute appearance.
        recent_values_minutes: list[float] = []
        recent_values_starts: list[float] = []
        recent_ages: list[int] = []
        slot_count = 0
        for gw in reversed(finished_gws):
            n_team_fixtures = fixtures_by_gw_team.get((gw, team_id), 0)
            if n_team_fixtures <= 0:
                continue
            take = min(n_team_fixtures, lookback_fixtures - slot_count)
            if take <= 0:
                break
            live = live_by_gw.get(gw)
            if live is not None and player_id in live:
                stats = live[player_id]
                total_minutes = max(0.0, _number(stats.get("minutes"), 0.0) or 0.0)
                total_starts = max(0.0, _number(stats.get("starts"), 0.0) or 0.0)
                per_fixture_minutes = min(90.0, total_minutes / n_team_fixtures)
                per_fixture_starts = min(1.0, max(0.0, total_starts / n_team_fixtures))
                for offset in range(take):
                    recent_values_minutes.append(per_fixture_minutes)
                    recent_values_starts.append(per_fixture_starts)
                    recent_ages.append(slot_count + offset)
            # If the archive or player row is absent, keep the slot unavailable;
            # the next older sample receives an older recency age.
            slot_count += take
            if slot_count >= lookback_fixtures:
                break

        observed_recent = len(recent_values_minutes)
        recent_coverage = observed_recent / lookback_fixtures
        recent_minutes = _weighted_mean(recent_values_minutes, recent_ages)
        recent_start_rate = _weighted_mean(recent_values_starts, recent_ages)

        # Recent form receives at most 80% weight. The remaining weight is a
        # season-to-date per-team-fixture baseline; sparse history is shrunk more.
        recent_blend = min(MAX_RECENT_BLEND, MAX_RECENT_BLEND * recent_coverage)
        if recent_minutes is not None and season_minutes_per_fixture is not None:
            expected_per_fixture_raw = (
                recent_blend * recent_minutes + (1.0 - recent_blend) * season_minutes_per_fixture
            )
        elif recent_minutes is not None:
            expected_per_fixture_raw = recent_minutes
        else:
            expected_per_fixture_raw = season_minutes_per_fixture

        if recent_start_rate is not None and season_start_rate is not None:
            start_probability_raw = (
                recent_blend * recent_start_rate + (1.0 - recent_blend) * season_start_rate
            )
        elif recent_start_rate is not None:
            start_probability_raw = recent_start_rate
        else:
            start_probability_raw = season_start_rate

        availability_factor, availability_note = _availability(player)
        if target_fixture_count == 0:
            expected_minutes_gw = 0.0
            expected_starts_gw = 0.0
            start_probability_any_gw = 0.0
            projection_status = "Blank GW"
        elif availability_factor is None:
            expected_minutes_gw = None
            expected_starts_gw = None
            start_probability_any_gw = None
            projection_status = "Availability unknown"
        elif expected_per_fixture_raw is None:
            expected_minutes_gw = None
            expected_starts_gw = None
            start_probability_any_gw = None
            projection_status = "No minute baseline"
        else:
            expected_per_fixture = min(90.0, max(0.0, expected_per_fixture_raw))
            expected_minutes_gw = min(
                90.0 * target_fixture_count,
                expected_per_fixture * target_fixture_count * availability_factor,
            )
            if start_probability_raw is None:
                expected_starts_gw = None
                start_probability_any_gw = None
            else:
                start_probability_per_fixture = min(1.0, max(0.0, start_probability_raw * availability_factor))
                expected_starts_gw = start_probability_per_fixture * target_fixture_count
                start_probability_any_gw = 1.0 - (1.0 - start_probability_per_fixture) ** target_fixture_count
            projection_status = "Projected"

        if observed_recent >= 4 and recent_coverage >= 0.8:
            confidence = "Средняя"
        elif observed_recent > 0:
            confidence = f"Низкая · {observed_recent}/{lookback_fixtures} live"
        elif season_minutes_per_fixture is not None:
            confidence = "Низкая · сезонная база"
        else:
            confidence = "Нет данных"

        rows.append({
            "id": player_id,
            "target_gw": int(target_gw),
            "target_fixture_count": target_fixture_count,
            "expected_minutes_per_fixture": (
                None if expected_per_fixture_raw is None else round(min(90.0, max(0.0, expected_per_fixture_raw)), 2)
            ),
            "expected_minutes_gw": None if expected_minutes_gw is None else round(expected_minutes_gw, 2),
            "start_probability_per_fixture": (
                None if start_probability_raw is None or availability_factor is None
                else round(min(1.0, max(0.0, start_probability_raw * availability_factor)) * 100.0, 2)
            ),
            "start_probability_any_gw": (
                None if start_probability_any_gw is None else round(start_probability_any_gw * 100.0, 2)
            ),
            "expected_starts_gw": None if expected_starts_gw is None else round(expected_starts_gw, 2),
            "recent_minutes_per_fixture": None if recent_minutes is None else round(recent_minutes, 2),
            "recent_start_probability": None if recent_start_rate is None else round(recent_start_rate * 100.0, 2),
            "recent_sample_fixtures": observed_recent,
            "recent_coverage_pct": round(recent_coverage * 100.0, 1),
            "season_minutes_per_fixture": None if season_minutes_per_fixture is None else round(season_minutes_per_fixture, 2),
            "availability_pct": None if availability_factor is None else round(availability_factor * 100.0, 1),
            "confidence": confidence,
            "projection_status": projection_status,
            "availability_note": availability_note,
            "model_version": MODEL_VERSION,
        })

    frame = pd.DataFrame(rows)
    recent_finished_gws = finished_gws[-lookback_fixtures:]
    recent_live_gws_available = [gw for gw in recent_finished_gws if gw in live_by_gw]
    metadata = {
        "model_version": MODEL_VERSION,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "target_gw": int(target_gw),
        "lookback_team_fixtures": int(lookback_fixtures),
        "finished_gws_considered": finished_gws,
        "recent_finished_gws": recent_finished_gws,
        "recent_live_gws_available": recent_live_gws_available,
        "live_gws_available": sorted(available_gws),
        "live_history_files_available": len(available_gws),
        "live_history_errors": live_errors,
        "players_total": len(frame),
        "players_with_minutes_projection": int(frame["expected_minutes_gw"].notna().sum()),
        "players_with_recent_live_history": int((frame["recent_sample_fixtures"] > 0).sum()),
        "note": (
            "Экспериментальная эвристика, не обученная и не откалиброванная модель. "
            "Сезонная база делит накопленные минуты на число завершённых матчей текущего клуба; "
            "переходы игроков между клубами внутри сезона могут искажать эту базу. "
            "Double Gameweek делится на средние минуты на матч по live GW."
        ),
    }
    return frame, metadata
