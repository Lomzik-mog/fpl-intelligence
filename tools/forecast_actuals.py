"""Extract and store actual FPL Live minutes and starts per gameweek."""
from __future__ import annotations

import argparse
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

ACTUALS_SCHEMA_VERSION = 1


class ActualsError(RuntimeError):
    """Raised when actuals for a gameweek cannot be built or saved safely."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_prefix(path: Path, length: int = 12) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:length]


def _to_int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
        if not math.isfinite(num) or not num.is_integer():
            return None
        return int(num)
    except (TypeError, ValueError):
        return None


def _to_float_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _extract_fixture_breakdown(explain: Any) -> list[dict[str, Any]]:
    if not isinstance(explain, list):
        return []
    fixtures_out: list[dict[str, Any]] = []
    for entry in explain:
        if not isinstance(entry, dict):
            continue
        fixture_id = _to_int_or_none(entry.get("fixture"))
        minutes_val = 0.0
        started_flag = False
        stats_list = entry.get("stats")
        if isinstance(stats_list, list):
            for st in stats_list:
                if not isinstance(st, dict):
                    continue
                ident = st.get("identifier")
                val = _to_float_or_none(st.get("value"))
                if ident == "minutes" and val is not None:
                    minutes_val = val
                elif ident == "starts" and val is not None:
                    started_flag = val >= 1.0
        fixtures_out.append(
            {
                "fixture_id": fixture_id,
                "minutes": minutes_val,
                "started": 1 if started_flag else 0,
            }
        )
    return fixtures_out


@dataclass(frozen=True)
class ActualsResult:
    actuals_path: Path
    gameweek: int
    players_count: int
    warnings: list[str]


_POINTS_INT_FIELDS = {
    "total_points": "actual_points_gw",
    "goals_scored": "actual_goals_gw",
    "assists": "actual_assists_gw",
    "clean_sheets": "actual_clean_sheets_gw",
    "bonus": "actual_bonus_gw",
    "bps": "actual_bps_gw",
    "saves": "actual_saves_gw",
    "goals_conceded": "actual_goals_conceded_gw",
    "yellow_cards": "actual_yellow_cards_gw",
    "red_cards": "actual_red_cards_gw",
    "penalties_saved": "actual_penalties_saved_gw",
    "penalties_missed": "actual_penalties_missed_gw",
    "own_goals": "actual_own_goals_gw",
    "defensive_contribution": "actual_defcon_gw",
    "clearances_blocks_interceptions": "actual_cbit_gw",
    "tackles": "actual_tackles_gw",
    "recoveries": "actual_recoveries_gw",
}
_POINTS_FLOAT_FIELDS = {
    "expected_goals": "actual_xg_gw",
    "expected_assists": "actual_xa_gw",
    "expected_goals_conceded": "actual_xgc_gw",
}


def _stat_num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return f


def _points_fields(stats):
    """Аддитивные поля очков. Пропуски остаются None, не нулями."""
    out = {}
    for src, dst in _POINTS_INT_FIELDS.items():
        f = _stat_num(stats.get(src))
        out[dst] = int(f) if f is not None else None
    for src, dst in _POINTS_FLOAT_FIELDS.items():
        f = _stat_num(stats.get(src))
        out[dst] = round(f, 3) if f is not None else None
    return out


def build_gw_actuals(
    data_dir: Path,
    gameweek: int,
) -> dict[str, Any]:
    gw = _to_int_or_none(gameweek)
    if gw is None or gw <= 0:
        raise ActualsError(f"Invalid gameweek: {gameweek!r}")

    live_path = data_dir / "history" / f"live_gw{gw}.json"
    if not live_path.exists() or not live_path.is_file():
        raise ActualsError(f"Missing FPL live history file: {live_path}")

    try:
        payload = json.loads(live_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ActualsError(f"Failed to parse {live_path}: {exc}") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        raise ActualsError(f"{live_path.name} missing 'elements' list")

    bootstrap_path = data_dir / "latest" / "bootstrap.json"
    meta_by_player: dict[int, dict[str, Any]] = {}
    if bootstrap_path.exists():
        try:
            bootstrap = json.loads(bootstrap_path.read_text(encoding="utf-8"))
            for el in bootstrap.get("elements", []):
                if isinstance(el, dict) and el.get("id") is not None:
                    pid = _to_int_or_none(el.get("id"))
                    if pid is not None:
                        meta_by_player[pid] = {
                            "web_name": el.get("web_name"),
                            "team_id": _to_int_or_none(el.get("team")),
                            "element_type": _to_int_or_none(el.get("element_type")),
                        }
        except Exception:
            meta_by_player = {}

    warnings: list[str] = []
    seen_ids: set[int] = set()
    players_out: list[dict[str, Any]] = []
    missing_starts_count = 0
    total_minutes_sum = 0.0
    total_starts_sum = 0

    for item in payload["elements"]:
        if not isinstance(item, dict):
            raise ActualsError("Non-dict element entry in live payload")
        player_id = _to_int_or_none(item.get("id"))
        if player_id is None or player_id <= 0:
            raise ActualsError(f"Invalid player id in live element: {item.get('id')!r}")
        if player_id in seen_ids:
            raise ActualsError(f"Duplicate player id {player_id} in {live_path.name}")
        seen_ids.add(player_id)

        stats = item.get("stats")
        if not isinstance(stats, dict):
            raise ActualsError(f"Player {player_id} missing 'stats' dict in {live_path.name}")

        minutes = _to_float_or_none(stats.get("minutes"))
        if minutes is None:
            raise ActualsError(f"Player {player_id} missing valid 'minutes' in {live_path.name}")

        raw_starts = _to_int_or_none(stats.get("starts"))
        if raw_starts is None:
            missing_starts_count += 1
            actual_starts: int | None = None
        else:
            actual_starts = 1 if raw_starts >= 1 else 0
            total_starts_sum += actual_starts

        total_minutes_sum += minutes
        breakdown = _extract_fixture_breakdown(item.get("explain"))
        any_started = 1 if (actual_starts == 1 or any(fx.get("started") == 1 for fx in breakdown)) else 0

        p_meta = meta_by_player.get(player_id, {})
        players_out.append(
            {
                "fpl_id": player_id,
                "web_name": p_meta.get("web_name"),
                "team_id": p_meta.get("team_id"),
                "element_type": p_meta.get("element_type"),
                "actual_minutes_gw": minutes,
                "actual_starts_gw": actual_starts,
                "actual_any_start_gw": any_started,
                **_points_fields(stats),
                "fixture_count_played": len(breakdown),
                "fixtures_breakdown": breakdown,
            }
        )

    if not players_out:
        raise ActualsError(f"No player rows extracted from {live_path.name}")

    if missing_starts_count > 0:
        warnings.append(
            f"{missing_starts_count}/{len(players_out)} players missing explicit 'starts' in {live_path.name}"
        )

    players_out.sort(key=lambda r: r["fpl_id"])

    return {
        "schema_version": ACTUALS_SCHEMA_VERSION,
        "gameweek": gw,
        "generated_at_utc": _utc_now_iso(),
        "source": {
            "live_file": str(live_path.relative_to(data_dir.parent))
            if live_path.is_relative_to(data_dir.parent)
            else str(live_path),
            "sha256_prefix": _sha256_prefix(live_path),
        },
        "summary": {
            "total_players": len(players_out),
            "players_with_starts": len(players_out) - missing_starts_count,
            "total_minutes_gw": round(total_minutes_sum, 2),
            "total_starts_gw": total_starts_sum,
        },
        "warnings": warnings,
        "players": players_out,
    }


def save_gw_actuals(
    actuals_payload: dict[str, Any],
    actuals_dir: Path,
    overwrite: bool = True,
) -> Path:
    gw = _to_int_or_none(actuals_payload.get("gameweek"))
    if gw is None or gw <= 0:
        raise ActualsError("Invalid gameweek in actuals payload")
    gw_dir = actuals_dir / f"gw{gw:02d}"
    gw_dir.mkdir(parents=True, exist_ok=True)
    out_path = gw_dir / f"actuals_gw{gw:02d}.json"
    serialized = json.dumps(actuals_payload, ensure_ascii=False, indent=2, allow_nan=False)
    if out_path.exists() and not overwrite:
        raise ActualsError(f"Actuals file already exists: {out_path}")
    out_path.write_text(serialized, encoding="utf-8")
    return out_path


def collect_gw_actuals(
    gameweek: int,
    data_dir: Path | None = None,
    overwrite: bool = True,
) -> ActualsResult:
    resolved_data = Path(data_dir) if data_dir is not None else (ROOT / "data")
    payload = build_gw_actuals(data_dir=resolved_data, gameweek=gameweek)
    saved_path = save_gw_actuals(
        actuals_payload=payload,
        actuals_dir=resolved_data / "actuals",
        overwrite=overwrite,
    )
    return ActualsResult(
        actuals_path=saved_path,
        gameweek=int(payload["gameweek"]),
        players_count=len(payload["players"]),
        warnings=list(payload.get("warnings", [])),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build GW actuals from FPL live archive.")
    parser.add_argument("--gw", type=int, required=True, help="Target gameweek number (e.g. 11)")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--no-overwrite", action="store_true")
    args = parser.parse_args(argv)

    try:
        res = collect_gw_actuals(
            gameweek=args.gw,
            data_dir=args.data_dir,
            overwrite=not args.no_overwrite,
        )
    except ActualsError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Saved actuals: {res.actuals_path}")
    print(f"GW{res.gameweek}: players={res.players_count}")
    for warn in res.warnings:
        print(f"WARN: {warn}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
