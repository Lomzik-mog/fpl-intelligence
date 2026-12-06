"""Parser/aggregator for Sideline Quant's CC BY 4.0 open projections feed.

Only provider model outputs are retained. FPL-owned fields (price, availability,
news, total points and ownership) continue to come from the official FPL API.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

SOURCE_URL = "https://sidelinequant.com/data"
LATEST_URL = "https://sidelinequant.com/data/latest.json"
ATTRIBUTION = "Sideline Quant — https://sidelinequant.com (CC BY 4.0)"
LICENSE = "CC BY 4.0"

MODEL_FIELDS = (
    "player_id", "fixture_id", "gameweek", "xP", "sigma", "gw_sigma", "gw_p10", "gw_p90",
    "horizon_sigma", "horizon_p10", "horizon_p90", "xp_cond_start60", "xp_cond_start_lt60",
    "xp_cond_cameo", "e_mins", "p_start", "p_start60", "p_start_sub", "p_cameo", "p_unused",
    "startsub_mean", "cameo_mean", "p_goal", "p_goals_2plus", "p_assist", "p_cs", "p_return",
    "p_defcon", "p_ge_6", "p_ge_10", "bonus_mean", "xbps_mean", "xg_mean", "xa_mean",
    "xp_appearance", "xp_goals", "xp_assists", "xp_clean_sheet", "xp_conceded", "xp_saves",
    "xp_penalty_save", "xp_penalty_miss", "xp_defcon", "xp_cards", "xp_own_goal", "p_card",
    "form", "l4_gws", "starts_l4", "mins_l4", "xp_l4_gws", "xp_l4", "pts_vs_xp_l4",
    "lambda_home", "lambda_away", "p_cs_home", "p_cs_away", "d_lambda_home", "d_lambda_away",
    "d_p_cs_home", "d_p_cs_away", "drift_from_ts", "drift_to_ts", "pen_taker", "corner_taker",
    "fk_taker", "rates_source", "has_unseen_team", "shrinkage_weight",
)
REQUIRED_ROW_FIELDS = {"player_id", "fixture_id", "gameweek", "xP", "e_mins", "p_start"}
PROBABILITY_FIELDS = (
    "p_start", "p_start60", "p_start_sub", "p_cameo", "p_unused", "p_goal", "p_goals_2plus",
    "p_assist", "p_cs", "p_return", "p_defcon", "p_ge_6", "p_ge_10", "p_card", "p_cs_home", "p_cs_away",
)


def _find_rows(node: Any):
    """Recursively find the fixture-grain row array without assuming its key."""
    if isinstance(node, list):
        if node and all(isinstance(x, dict) for x in node) and REQUIRED_ROW_FIELDS.issubset(node[0]):
            return node
        for child in node:
            found = _find_rows(child)
            if found is not None:
                return found
    elif isinstance(node, dict):
        for key in ("rows", "players", "projections", "data", "results", "fixtures"):
            if key in node:
                found = _find_rows(node[key])
                if found is not None:
                    return found
        for child in node.values():
            if isinstance(child, (dict, list)):
                found = _find_rows(child)
                if found is not None:
                    return found
    return None


def extract_rows(payload: Any) -> list[dict[str, Any]]:
    rows = _find_rows(payload)
    if rows is None:
        raise ValueError("Не найдена таблица Sideline Quant со строками player_id/fixture_id/gameweek/xP/e_mins/p_start")
    return rows


def _number(value: Any, field: str, index: int) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Строка {index}: {field} не является числом: {value!r}") from exc
    if not math.isfinite(result):
        raise ValueError(f"Строка {index}: {field} не является конечным числом")
    return result


def normalize_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Sideline Quant payload должен быть JSON-объектом")
    source_rows = extract_rows(payload)
    if not source_rows:
        raise ValueError("Sideline Quant вернул пустой список строк")

    declared_gw = payload.get("gameweek")
    if declared_gw is None:
        row_gws = {int(row["gameweek"]) for row in source_rows if row.get("gameweek") is not None}
        if len(row_gws) != 1:
            raise ValueError("Не удалось определить один gameweek для ленты")
        declared_gw = row_gws.pop()
    gameweek = int(declared_gw)

    cleaned: list[dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()
    normalized_percent_fields: set[str] = set()
    for index, source in enumerate(source_rows, 1):
        missing = REQUIRED_ROW_FIELDS - set(source)
        if missing:
            raise ValueError(f"Строка {index}: отсутствуют поля {sorted(missing)}")
        row = {field: source[field] for field in MODEL_FIELDS if field in source}
        row["player_id"] = int(row["player_id"])
        row["fixture_id"] = int(row["fixture_id"])
        row["gameweek"] = int(row["gameweek"])
        if row["gameweek"] != gameweek:
            raise ValueError(f"Строка {index}: gameweek строки не совпадает с заголовком ленты")
        if row["player_id"] <= 0 or row["fixture_id"] <= 0:
            raise ValueError(f"Строка {index}: некорректный player_id или fixture_id")
        key = (row["player_id"], row["fixture_id"])
        if key in seen:
            raise ValueError(f"Повтор Sideline Quant player/fixture: {key}")
        seen.add(key)

        non_numeric_fields = {
            "player_id", "fixture_id", "gameweek", "rates_source", "drift_from_ts", "drift_to_ts",
            "pen_taker", "corner_taker", "fk_taker", "has_unseen_team",
        }
        for field in MODEL_FIELDS:
            if field in row and field not in non_numeric_fields and row[field] is not None:
                row[field] = _number(row[field], field, index)
        for field in REQUIRED_ROW_FIELDS:
            if row.get(field) is None:
                raise ValueError(f"Строка {index}: обязательное поле {field} пустое")
        if not 0 <= row["e_mins"] <= 90:
            raise ValueError(f"Строка {index}: e_mins должен быть в диапазоне 0–90 на один fixture")
        for field in PROBABILITY_FIELDS:
            if field not in row or row[field] is None:
                continue
            if 1 < row[field] <= 100:
                row[field] /= 100.0
                normalized_percent_fields.add(field)
            elif not 0 <= row[field] <= 1:
                raise ValueError(f"Строка {index}: {field} вне диапазона вероятности")
        cleaned.append(row)

    n_rows = payload.get("n_rows")
    if n_rows is not None and int(n_rows) != len(cleaned):
        raise ValueError(f"n_rows={n_rows}, фактически строк {len(cleaned)}")
    n_players = len({row["player_id"] for row in cleaned})
    if payload.get("n_players") is not None and int(payload["n_players"]) != n_players:
        raise ValueError(f"n_players={payload['n_players']}, фактически игроков {n_players}")
    generated_at = payload.get("generated_at") or payload.get("generated_at_utc")
    if not generated_at:
        raise ValueError("В ленте отсутствует generated_at")

    metadata = {
        "schema_version": str(payload.get("schema_version", "unknown")),
        "gameweek": gameweek,
        "generated_at": str(generated_at),
        "deadline": payload.get("deadline"),
        "n_players": n_players,
        "n_rows": len(cleaned),
        "n_sims": payload.get("n_sims"),
        "produced_by": "Sideline Quant",
        "source_url": SOURCE_URL,
        "feed_url": LATEST_URL,
        "licence": LICENSE,
        "attribution": ATTRIBUTION,
        "probability_fields_percent_normalized": sorted(normalized_percent_fields),
        "model_accuracy": payload.get("model_accuracy", {}),
        "notes": payload.get("notes", []),
    }
    return {"metadata": metadata, "rows": cleaned}


def aggregate_player_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate fixture rows: add xP/minutes; keep start rates as per-fixture means."""
    groups: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(int(row["player_id"]), []).append(row)

    additive = (
        "xP", "e_mins", "xg_mean", "xa_mean", "bonus_mean", "xbps_mean", "xp_appearance",
        "xp_goals", "xp_assists", "xp_clean_sheet", "xp_conceded", "xp_saves", "xp_penalty_save",
        "xp_penalty_miss", "xp_defcon", "xp_cards", "xp_own_goal",
    )
    probabilities = (
        "p_start", "p_start60", "p_start_sub", "p_cameo", "p_unused", "p_goal", "p_goals_2plus",
        "p_assist", "p_cs", "p_return", "p_defcon", "p_card",
    )
    gw_fields = ("gw_sigma", "gw_p10", "gw_p90", "p_ge_6", "p_ge_10")
    results = []
    for player_id, player_rows in groups.items():
        player_rows.sort(key=lambda row: int(row["fixture_id"]))
        item: dict[str, Any] = {"player_id": player_id, "sq_fixture_count": len(player_rows)}
        for field in additive:
            values = [float(row[field]) for row in player_rows if row.get(field) is not None]
            if values:
                item[f"sq_{field}_gw"] = sum(values)
        for field in probabilities:
            values = [float(row[field]) for row in player_rows if row.get(field) is not None]
            if values:
                item[f"sq_{field}_mean"] = sum(values) / len(values)
                item[f"sq_{field}_min"] = min(values)
        for field in gw_fields:
            values = [float(row[field]) for row in player_rows if row.get(field) is not None]
            if values:
                if max(values) - min(values) > 1e-6:
                    raise ValueError(f"GW-показатель {field} различается между матчами игрока {player_id}")
                item[f"sq_{field}"] = values[0]
        item["sq_fixture_ids"] = [int(row["fixture_id"]) for row in player_rows]
        results.append(item)
    return results


def load_snapshot(path: Path, target_gw: int):
    with path.open("r", encoding="utf-8") as file:
        snapshot = json.load(file)
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("metadata"), dict):
        raise ValueError("Некорректный sideline_quant.json: отсутствуют metadata")
    metadata = snapshot["metadata"]
    if int(metadata.get("gameweek", -1)) != int(target_gw):
        raise ValueError(f"Sideline Quant GW{metadata.get('gameweek')} не совпадает с целевым GW{target_gw}")
    rows = snapshot.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("sideline_quant.json не содержит строк прогнозов")
    return aggregate_player_rows(rows), metadata


def load_snapshot_with_fallback(data_dir, target_gw: int):
    """Загрузить свежий снимок SQ, а при несовпадении тура — предыдущий.

    Зачем (06.12.2026): провайдер хранит только текущий тур, и на границе
    GW `latest.json` отдаёт 404, пока не выпущен новый прогноз. Раньше это
    приводило к пустому xP во всём дашборде. Теперь дашборд может показать
    данные последнего доступного тура и явно пометить их как устаревшие.

    Возвращает (rows, metadata, fallback_info) или (None, None, info) если
    пригодных данных нет. metadata дополняется полями:
        is_stale_gw — True, если тур снимка не совпадает с целевым
        snapshot_gw — тур, которому реально принадлежат данные
    """
    latest_dir = Path(data_dir) / "latest"
    primary = latest_dir / "sideline_quant.json"
    info: dict[str, Any] = {"used": False, "snapshot_gw": None, "is_stale_gw": False,
                            "path": None, "reason": None}
    if primary.exists():
        try:
            rows, metadata = load_snapshot(primary, target_gw)
            info.update(used=True, snapshot_gw=metadata.get("gameweek"), path=str(primary))
            return rows, metadata, info
        except ValueError as exc:
            info["reason"] = str(exc)
        except Exception as exc:  # noqa: BLE001
            info["reason"] = f"load failed: {exc}"
    else:
        info["reason"] = "sideline_quant.json отсутствует"

    # Fallback: самый свежий снимок из истории, у которого есть metadata.
    best = None
    history = Path(data_dir) / "history" / "sideline_quant"
    if history.exists():
        for candidate in sorted(history.glob("gw*/*.json")):
            try:
                with candidate.open("r", encoding="utf-8") as file:
                    doc = json.load(file)
                meta = doc.get("metadata") or {}
                gw = int(meta.get("gameweek", -1))
                rows = doc.get("rows")
                if gw < 1 or not isinstance(rows, list) or not rows:
                    continue
                stamp = str(meta.get("generated_at", ""))
                if best is None or (gw, stamp) > (best[0], best[1]):
                    best = (gw, stamp, candidate, meta)
            except Exception:  # noqa: BLE001 - повреждённый файл истории пропускаем
                continue
    if best is not None:
        gw, stamp, candidate, meta = best
        try:
            rows = aggregate_player_rows(json.loads(candidate.read_text(encoding="utf-8"))["rows"])
        except Exception as exc:  # noqa: BLE001
            info["reason"] = f"{info['reason']}; fallback unreadable: {exc}"
            return None, None, info
        meta = dict(meta)
        meta["is_stale_gw"] = True
        meta["snapshot_gw"] = gw
        meta["stale_reason"] = info["reason"]
        info.update(used=True, snapshot_gw=gw, is_stale_gw=True,
                    path=str(candidate), reason=info["reason"])
        return rows, meta, info
    return None, None, info
