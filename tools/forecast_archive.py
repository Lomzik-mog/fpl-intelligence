"""Immutable pre-match archive for own minutes projections and Sideline Quant."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.minutes_model import (  # noqa: E402
    DEFAULT_LOOKBACK_FIXTURES,
    MAX_RECENT_BLEND,
    RECENCY_DECAY,
    build_minutes_projection,
)
from tools.sideline_quant import load_snapshot as load_sideline_snapshot  # noqa: E402

SCHEMA_VERSION = 1


class ArchiveError(RuntimeError):
    """Raised when a forecast snapshot cannot be created safely."""


def _parse_iso_utc(value: Any, field_name: str) -> datetime:
    if not value or not isinstance(value, str):
        raise ArchiveError(f"Missing or invalid timestamp for {field_name}: {value!r}")
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ArchiveError(f"Cannot parse ISO timestamp for {field_name}: {value!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _format_utc_filename_stamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")


def _sha256_prefix(path: Path, length: int = 12) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest[:length]


def _file_mtime_utc_iso(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    dt = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return _format_utc_iso(dt)


def _to_float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _to_int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    try:
        if isinstance(value, bool):
            return None
        num = float(value)
        if not math.isfinite(num) or not num.is_integer():
            return None
        return int(num)
    except (TypeError, ValueError):
        return None


def _pct_to_prob_or_none(value: Any) -> float | None:
    num = _to_float_or_none(value)
    if num is None:
        return None
    prob = num / 100.0
    if prob < 0.0:
        return 0.0
    if prob > 1.0:
        return 1.0
    return prob


def select_target_gw(bootstrap: dict[str, Any]) -> int:
    events = bootstrap.get("events")
    if not isinstance(events, list) or not events:
        raise ArchiveError("bootstrap.json missing non-empty 'events'")

    target = next((e for e in events if isinstance(e, dict) and e.get("is_next")), None)
    if target is None:
        target = next(
            (
                e
                for e in events
                if isinstance(e, dict) and e.get("is_current") and not e.get("finished")
            ),
            None,
        )
    if target is None:
        target = next(
            (e for e in events if isinstance(e, dict) and not e.get("finished")),
            None,
        )
    if target is None or target.get("id") is None:
        raise ArchiveError("Could not determine upcoming target gameweek")
    return int(target["id"])


def extract_gw_timing(
    bootstrap: dict[str, Any],
    fixtures: list[dict[str, Any]],
    target_gw: int,
) -> tuple[datetime, datetime, list[dict[str, Any]]]:
    events = bootstrap.get("events", [])
    event = next((e for e in events if isinstance(e, dict) and int(e.get("id", -1)) == target_gw), None)
    if event is None:
        raise ArchiveError(f"Target GW {target_gw} not found in bootstrap events")

    deadline_dt = _parse_iso_utc(event.get("deadline_time"), f"event[{target_gw}].deadline_time")

    gw_fixtures = [
        fx
        for fx in fixtures
        if isinstance(fx, dict) and _to_int_or_none(fx.get("event")) == target_gw
    ]
    if not gw_fixtures:
        raise ArchiveError(f"No fixtures found for target GW {target_gw}")

    kickoffs: list[datetime] = []
    fixtures_context: list[dict[str, Any]] = []
    for fx in gw_fixtures:
        ko_dt = _parse_iso_utc(fx.get("kickoff_time"), f"fixture[{fx.get('id')}].kickoff_time")
        kickoffs.append(ko_dt)
        fixtures_context.append(
            {
                "fixture_id": _to_int_or_none(fx.get("id")),
                "kickoff_time_utc": _format_utc_iso(ko_dt),
                "team_h": _to_int_or_none(fx.get("team_h")),
                "team_a": _to_int_or_none(fx.get("team_a")),
                "started": bool(fx.get("started", False)),
                "finished": bool(fx.get("finished", False)),
            }
        )

    fixtures_context.sort(key=lambda item: (item["kickoff_time_utc"], item["fixture_id"] or 0))
    first_kickoff_dt = min(kickoffs)
    return deadline_dt, first_kickoff_dt, fixtures_context


@dataclass(frozen=True)
class ArchiveResult:
    snapshot_path: Path
    snapshot_id: str
    target_gw: int
    players_count: int
    warnings: list[str]


def build_forecast_snapshot(
    data_dir: Path,
    now_utc: datetime | None = None,
    target_gw: int | None = None,
    lookback_fixtures: int = DEFAULT_LOOKBACK_FIXTURES,
    snapshot_trigger: str = "manual",
) -> dict[str, Any]:
    now_dt = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    latest_dir = data_dir / "latest"
    history_dir = data_dir / "history"

    bootstrap_path = latest_dir / "bootstrap.json"
    fixtures_path = latest_dir / "fixtures.json"
    sq_path = latest_dir / "sideline_quant.json"

    if not bootstrap_path.exists():
        raise ArchiveError(f"Missing required file: {bootstrap_path}")
    if not fixtures_path.exists():
        raise ArchiveError(f"Missing required file: {fixtures_path}")
    if not sq_path.exists():
        raise ArchiveError(f"Missing required Sideline Quant file: {sq_path}")

    try:
        bootstrap = json.loads(bootstrap_path.read_text(encoding="utf-8"))
        fixtures = json.loads(fixtures_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ArchiveError(f"Failed to parse bootstrap or fixtures JSON: {exc}") from exc

    if not isinstance(bootstrap, dict) or not isinstance(fixtures, list):
        raise ArchiveError("Invalid structure in bootstrap.json or fixtures.json")

    resolved_gw = int(target_gw) if target_gw is not None else select_target_gw(bootstrap)
    deadline_dt, first_kickoff_dt, fixtures_context = extract_gw_timing(
        bootstrap=bootstrap,
        fixtures=fixtures,
        target_gw=resolved_gw,
    )

    if now_dt >= first_kickoff_dt:
        raise ArchiveError(
            f"Refusing pre-match archive for GW{resolved_gw}: "
            f"now_utc ({_format_utc_iso(now_dt)}) >= first_kickoff_time_utc ({_format_utc_iso(first_kickoff_dt)})"
        )

    sq_rows_agg = []
    sq_meta = {}
    sq_warnings = []
    try:
        sq_rows_agg, sq_meta = load_sideline_snapshot(sq_path, resolved_gw)
    except Exception as exc:
        sq_warnings.append(f"Sideline Quant skipped for GW{resolved_gw}: {exc}")

    try:
        projection_df, model_meta = build_minutes_projection(
            bootstrap=bootstrap,
            fixtures=fixtures,
            history_dir=history_dir,
            target_gw=resolved_gw,
            lookback_fixtures=lookback_fixtures,
        )
    except Exception as exc:
        raise ArchiveError(f"Own minutes model failed for GW{resolved_gw}: {exc}") from exc

    if projection_df is None or projection_df.empty:
        raise ArchiveError(f"Own minutes model returned empty projection for GW{resolved_gw}")

    elements_by_id = {
        int(el["id"]): el
        for el in bootstrap.get("elements", [])
        if isinstance(el, dict) and el.get("id") is not None
    }
    teams_by_id = {
        int(t["id"]): t
        for t in bootstrap.get("teams", [])
        if isinstance(t, dict) and t.get("id") is not None
    }
    pos_map = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
    sq_by_player = {int(r["player_id"]): r for r in sq_rows_agg}

    sq_warnings = sq_warnings if 'sq_warnings' in dir() else []
    warnings: list[str] = list(sq_warnings)
    for err in model_meta.get("live_history_errors", []) or []:
        warnings.append(f"live_history: {err}")

    players_out: list[dict[str, Any]] = []
    seen_player_ids: set[int] = set()
    blank_count = 0
    dgw_count = 0
    own_ok_count = 0
    sq_matched_count = 0

    for _, row in projection_df.iterrows():
        raw_id = row.get("id") if "id" in row else row.get("player_id")
        player_id = _to_int_or_none(raw_id)
        if player_id is None or player_id <= 0:
            raise ArchiveError(f"Invalid player id in projection row: {raw_id!r}")
        if player_id in seen_player_ids:
            raise ArchiveError(f"Duplicate player id {player_id} in projection rows")
        seen_player_ids.add(player_id)

        el = elements_by_id.get(player_id, {})
        team_id = _to_int_or_none(row.get("team_id") if "team_id" in row else el.get("team"))
        team_obj = teams_by_id.get(team_id or -1, {})
        elem_type = _to_int_or_none(
            row.get("element_type") if "element_type" in row else el.get("element_type")
        )
        fixture_count = _to_int_or_none(row.get("target_fixture_count"))
        if fixture_count is None:
            raise ArchiveError(f"Missing target_fixture_count for player {player_id}")
        if fixture_count == 0:
            blank_count += 1
        elif fixture_count >= 2:
            dgw_count += 1

        proj_status = str(row.get("projection_status") or "unknown")
        if proj_status.lower() in {"ok", "projected"}:
            own_ok_count += 1

        exp_mins_per_fix = _to_float_or_none(row.get("expected_minutes_per_fixture"))
        exp_mins_gw = _to_float_or_none(row.get("expected_minutes_gw"))
        start_prob_per_fix = _pct_to_prob_or_none(row.get("start_probability_per_fixture"))
        start_prob_any_gw = _pct_to_prob_or_none(row.get("start_probability_any_gw"))
        exp_starts_gw = _to_float_or_none(row.get("expected_starts_gw"))
        confidence_label = row.get("confidence")
        availability_prob = _pct_to_prob_or_none(row.get("availability_pct"))

        recent_cov_pct = _to_float_or_none(row.get("recent_coverage_pct"))
        recent_cov_prob = (
            max(0.0, min(1.0, recent_cov_pct / 100.0))
            if recent_cov_pct is not None
            else None
        )

        sq_item = sq_by_player.get(player_id)
        if sq_item is not None:
            sq_matched_count += 1
            sq_block: dict[str, Any] | None = {
                "available": True,
                "fixture_count": _to_int_or_none(sq_item.get("sq_fixture_count")),
                "fixture_ids": sq_item.get("sq_fixture_ids", []),
                "expected_minutes_gw": _to_float_or_none(sq_item.get("sq_e_mins_gw")),
                "start_prob_mean": _to_float_or_none(sq_item.get("sq_p_start_mean")),
                "start_prob_min": _to_float_or_none(sq_item.get("sq_p_start_min")),
                "start60_prob_mean": _to_float_or_none(sq_item.get("sq_p_start60_mean")),
                # Вероятность выхода со скамейки. Нужна для очков за выход:
                # p_start — это только старт, а cameo живёт отдельным полем.
                "cameo_prob_mean": _to_float_or_none(sq_item.get("sq_p_cameo_mean")),
                "unused_prob_mean": _to_float_or_none(sq_item.get("sq_p_unused_mean")),
                "xp_gw": _to_float_or_none(sq_item.get("sq_xP_gw")),
                "bonus_gw": _to_float_or_none(sq_item.get("sq_bonus_mean_gw")),
                "defcon_gw": _to_float_or_none(sq_item.get("sq_xp_defcon_gw")),
                "p_defcon_mean": _to_float_or_none(sq_item.get("sq_p_defcon_mean")),
            }
        else:
            sq_block = None

        players_out.append(
            {
                "fpl_id": player_id,
                "web_name": row.get("web_name") if "web_name" in row else el.get("web_name"),
                "team_id": team_id,
                "team_short_name": team_obj.get("short_name"),
                "element_type": elem_type,
                "position": pos_map.get(elem_type or -1, "UNK"),
                "target_fixture_count": fixture_count,
                "availability": {
                    "status": row.get("status") if "status" in row else el.get("status"),
                    "chance_of_playing_next_round": _to_int_or_none(
                        row.get("chance_of_playing_next_round")
                        if "chance_of_playing_next_round" in row
                        else el.get("chance_of_playing_next_round")
                    ),
                    "availability_prob": availability_prob,
                    "availability_note": row.get("availability_note"),
                },
                "own_model": {
                    "projection_status": proj_status,
                    "confidence_label": confidence_label,
                    "expected_minutes_per_fixture": exp_mins_per_fix,
                    "expected_minutes_gw": exp_mins_gw,
                    "start_prob_per_fixture": start_prob_per_fix,
                    "start_prob_any_gw": start_prob_any_gw,
                    "expected_starts_gw": exp_starts_gw,
                    "diagnostics": {
                        "season_minutes_per_fixture": _to_float_or_none(
                            row.get("season_minutes_per_fixture")
                        ),
                        "recent_minutes_per_fixture": _to_float_or_none(
                            row.get("recent_minutes_per_fixture")
                        ),
                        "recent_start_prob": _pct_to_prob_or_none(
                            row.get("recent_start_probability")
                        ),
                        "recent_sample_fixtures": _to_int_or_none(
                            row.get("recent_sample_fixtures")
                        ),
                        "recent_coverage_prob": recent_cov_prob,
                    },
                },
                "sideline_quant": sq_block,
            }
        )

    players_out.sort(key=lambda item: item["fpl_id"])

    xp_added_count = 0
    xp_component_keys = (
        "xp_goals", "xp_assists", "xp_cs", "xp_saves", "xp_conceded", "xp_cards",
        "xp_bonus", "xp_defcon",
        "xp_app", "minutes_sq", "p_start", "p60", "xg90", "xa90", "rate_source",
        "p_cs_avg", "opponents",
    )
    try:
        from xp_model import xp_map_from_sq
        xp_by_id = xp_map_from_sq(
            data_dir, resolved_gw, sq_rows_agg,
            as_of_utc=_format_utc_iso(deadline_dt),
        )
        for item in players_out:
            xr = xp_by_id.get(item["fpl_id"])
            xpv = xr.get("xP") if xr else None
            item["own_model"]["expected_points_gw"] = xpv
            item["own_model"]["xp_components"] = (
                {k: xr.get(k) for k in xp_component_keys} if xr else None
            )
            if xpv is not None:
                xp_added_count += 1
    except Exception as exc:
        warnings.append(f"xP v2 unavailable: {type(exc).__name__}: {exc}")

    missing_sq_count = len(players_out) - sq_matched_count
    if missing_sq_count > 0:
        warnings.append(
            f"{missing_sq_count} players missing in Sideline Quant for target_gw={resolved_gw}"
        )

    stamp_file = _format_utc_filename_stamp(now_dt)
    snapshot_id = f"gw{resolved_gw:02d}_{stamp_file}"
    minutes_to_deadline = (deadline_dt - now_dt).total_seconds() / 60.0
    minutes_to_first_kickoff = (first_kickoff_dt - now_dt).total_seconds() / 60.0

    live_gws = model_meta.get("live_gws_available", [])
    rates_sources = sorted(
        {
            str(r.get("rates_source"))
            for r in sq_rows_agg
            if isinstance(r, dict) and r.get("rates_source")
        }
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "snapshot": {
            "snapshot_id": snapshot_id,
            "generated_at_utc": _format_utc_iso(now_dt),
            "target_gw": resolved_gw,
            "deadline_time_utc": _format_utc_iso(deadline_dt),
            "first_kickoff_time_utc": _format_utc_iso(first_kickoff_dt),
            "minutes_to_deadline": round(minutes_to_deadline, 2),
            "minutes_to_first_kickoff": round(minutes_to_first_kickoff, 2),
            "is_pre_deadline": now_dt < deadline_dt,
            "is_pre_match": now_dt < first_kickoff_dt,
            "snapshot_trigger": snapshot_trigger,
        },
        "provenance": {
            "own_model_version": str(model_meta.get("model_version", "unknown")),
            "own_model_params": {
                "lookback_fixtures": int(model_meta.get("lookback_fixtures", lookback_fixtures)),
                "recency_decay": float(model_meta.get("recency_decay", RECENCY_DECAY)),
                "max_recent_blend": float(model_meta.get("max_recent_blend", MAX_RECENT_BLEND)),
            },
            "sources": {
                "fpl_bootstrap": {
                    "path": str(bootstrap_path.relative_to(data_dir.parent))
                    if bootstrap_path.is_relative_to(data_dir.parent)
                    else str(bootstrap_path),
                    "updated_at_utc": _file_mtime_utc_iso(bootstrap_path),
                    "sha256_prefix": _sha256_prefix(bootstrap_path),
                },
                "fpl_fixtures": {
                    "path": str(fixtures_path.relative_to(data_dir.parent))
                    if fixtures_path.is_relative_to(data_dir.parent)
                    else str(fixtures_path),
                    "updated_at_utc": _file_mtime_utc_iso(fixtures_path),
                    "sha256_prefix": _sha256_prefix(fixtures_path),
                },
                "fpl_history": {
                    "dir": str(history_dir.relative_to(data_dir.parent))
                    if history_dir.is_relative_to(data_dir.parent)
                    else str(history_dir),
                    "available_gws": live_gws,
                    "available_gws_count": len(live_gws) if isinstance(live_gws, list) else 0,
                },
                "sideline_quant": {
                    "path": str(sq_path.relative_to(data_dir.parent))
                    if sq_path.is_relative_to(data_dir.parent)
                    else str(sq_path),
                    "source_url": sq_meta.get("source_url"),
                    "feed_url": sq_meta.get("feed_url"),
                    "attribution": sq_meta.get("attribution"),
                    "licence": sq_meta.get("licence"),
                    "generated_at": sq_meta.get("generated_at"),
                    "updated_at_utc": _file_mtime_utc_iso(sq_path),
                    "rates_sources": rates_sources,
                    "sha256_prefix": _sha256_prefix(sq_path),
                },
            },
            "summary": {
                "total_players": len(players_out),
                "players_with_own_ok": own_ok_count,
                "players_with_sq_projection": sq_matched_count,
                "players_with_own_xp": xp_added_count,
                "players_in_blank_gw": blank_count,
                "players_in_double_gw": dgw_count,
                "target_gw_fixtures_count": len(fixtures_context),
            },
            "warnings": warnings,
        },
        "fixtures_context": fixtures_context,
        "players": players_out,
    }


def write_forecast_snapshot(
    snapshot_payload: dict[str, Any],
    forecasts_dir: Path,
) -> Path:
    snap_meta = snapshot_payload.get("snapshot")
    if not isinstance(snap_meta, dict):
        raise ArchiveError("Snapshot missing 'snapshot' block")

    target_gw = _to_int_or_none(snap_meta.get("target_gw"))
    generated_at = snap_meta.get("generated_at_utc")
    if target_gw is None or target_gw <= 0 or not generated_at:
        raise ArchiveError("Snapshot missing valid target_gw or generated_at_utc")

    if snap_meta.get("is_pre_match") is not True:
        raise ArchiveError("Refusing to write snapshot with is_pre_match != True")

    dt = _parse_iso_utc(generated_at, "snapshot.generated_at_utc")
    gw_dir = forecasts_dir / f"gw{target_gw:02d}"
    gw_dir.mkdir(parents=True, exist_ok=True)
    out_path = gw_dir / f"forecast_{_format_utc_filename_stamp(dt)}.json"

    if out_path.exists():
        raise ArchiveError(f"Refusing to overwrite existing immutable snapshot: {out_path}")

    serialized = json.dumps(snapshot_payload, ensure_ascii=False, indent=2, allow_nan=False)
    try:
        with out_path.open("xb") as handle:
            handle.write(serialized.encode("utf-8"))
    except FileExistsError as exc:
        raise ArchiveError(f"Snapshot file already exists: {out_path}") from exc

    return out_path


def archive_current_forecast(
    data_dir: Path | None = None,
    now_utc: datetime | None = None,
    target_gw: int | None = None,
    lookback_fixtures: int = DEFAULT_LOOKBACK_FIXTURES,
    snapshot_trigger: str = "manual",
) -> ArchiveResult:
    resolved_data_dir = Path(data_dir) if data_dir is not None else (ROOT / "data")
    payload = build_forecast_snapshot(
        data_dir=resolved_data_dir,
        now_utc=now_utc,
        target_gw=target_gw,
        lookback_fixtures=lookback_fixtures,
        snapshot_trigger=snapshot_trigger,
    )
    saved_path = write_forecast_snapshot(
        snapshot_payload=payload,
        forecasts_dir=resolved_data_dir / "forecasts",
    )
    warnings = list(payload.get("provenance", {}).get("warnings", []))
    return ArchiveResult(
        snapshot_path=saved_path,
        snapshot_id=str(payload["snapshot"]["snapshot_id"]),
        target_gw=int(payload["snapshot"]["target_gw"]),
        players_count=len(payload["players"]),
        warnings=warnings,
    )


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Create immutable pre-match forecast snapshot.")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--target-gw", type=int, default=None)
    parser.add_argument("--lookback-fixtures", type=int, default=DEFAULT_LOOKBACK_FIXTURES)
    parser.add_argument("--trigger", type=str, default="manual")
    parser.add_argument("--now-utc", type=str, default=None, help="Optional ISO UTC override for testing")
    args = parser.parse_args(argv)

    now_override = _parse_iso_utc(args.now_utc, "--now-utc") if args.now_utc else None
    try:
        result = archive_current_forecast(
            data_dir=args.data_dir,
            now_utc=now_override,
            target_gw=args.target_gw,
            lookback_fixtures=args.lookback_fixtures,
            snapshot_trigger=args.trigger,
        )
    except ArchiveError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Saved snapshot: {result.snapshot_path}")
    print(f"Snapshot ID: {result.snapshot_id} (GW{result.target_gw}, players={result.players_count})")
    for warn in result.warnings:
        print(f"WARN: {warn}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
