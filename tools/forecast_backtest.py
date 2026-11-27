"""Этап 4: движок сверки прогнозов с фактом и расчёта метрик бэктеста.

Сопоставляет data/forecasts/gwXX/*.json (последний pre-match снимок)
с data/actuals/gwXX/actuals_gwXX.json по fpl_id и считает:
  - минуты: MAE / RMSE / Bias (own_model и sideline_quant);
  - старты: Brier Score / Start Bias (p в [0,1], y в {0,1});
  - честное пересечение игроков для сравнения own vs sideline_quant;
  - сегментацию по позиции и типу тура (Single / Double / Blank).

Контракты: снимки неизменяемы; пропуски остаются None; вероятности 0..1.
Только stdlib — работает без pandas.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1

OWN_MIN_KEYS = ("expected_minutes_gw", "e_mins_gw", "expected_minutes")
OWN_START_ANY_KEYS = ("start_prob_any_gw", "p_start_any_gw")
OWN_START_PF_KEYS = ("start_prob_per_fixture", "p_start_per_fixture")
SQ_MIN_KEYS = ("sq_e_mins_gw", "e_mins_gw", "expected_minutes_gw")
SQ_START_KEYS = ("sq_p_start_mean", "p_start_mean", "start_prob_mean")
SQ_START60_KEYS = ("sq_p_start60_mean", "p_start60_mean", "start60_prob_mean")
OWN_PTS_KEYS = ("expected_points_gw",)
SQ_PTS_KEYS = ("xp_gw", "expected_points_gw")

ROW_FIELDS = [
    "fpl_id", "web_name", "position", "gw_type", "target_fixture_count",
    "availability_status", "actual_minutes_gw", "actual_starts_gw",
    "actual_any_start_gw", "own_expected_minutes", "own_start_prob",
    "sq_expected_minutes", "sq_start_prob", "sq_start_source",
    "own_expected_points", "sq_expected_points", "actual_points_gw",
]


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _first(d, keys):
    if not isinstance(d, dict):
        return None
    for k in keys:
        if d.get(k) is not None:
            return d[k]
    return None


def _player_id(row):
    for k in ("fpl_id", "id", "player_id"):
        v = row.get(k)
        if v is not None:
            try:
                return int(v)
            except (TypeError, ValueError):
                continue
    return None


def _gw_type(tfc):
    if tfc is None:
        return "Unknown"
    if tfc == 0:
        return "Blank"
    if tfc == 1:
        return "Single"
    return "Double"


def _ts_key(s):
    txt = str(s).strip().replace("Z", "+00:00")
    txt = re.sub(r"T(\d{2})-(\d{2})-(\d{2})", r"T\1:\2:\3", txt)
    try:
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return datetime.min.replace(tzinfo=timezone.utc)


def _now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")


def _players(doc):
    return doc.get("players") or doc.get("rows") or []


def _meta(snap):
    """Метаданные снимка: в схеме v1 лежат во вложенном блоке 'snapshot'."""
    m = snap.get("snapshot")
    return m if isinstance(m, dict) else snap


def select_snapshot(forecasts_gw_dir: Path, gw: int, explicit: Path | None = None):
    if explicit is not None:
        snap = json.loads(Path(explicit).read_text(encoding="utf-8"))
        meta = _meta(snap)
        if meta.get("target_gw") != gw or meta.get("is_pre_match") is not True:
            raise ValueError(f"Явный снимок не подходит для GW{gw}: {explicit}")
        return snap, Path(explicit)

    candidates = []
    if forecasts_gw_dir.exists():
        for p in sorted(forecasts_gw_dir.glob("*.json")):
            try:
                snap = json.loads(p.read_text(encoding="utf-8"))
            except Exception as e:
                print(f"Битый снимок пропущен: {p.name} ({e})", file=sys.stderr)
                continue
            meta = _meta(snap)
            if meta.get("is_pre_match") is True and meta.get("target_gw") == gw:
                candidates.append((_ts_key(meta.get("generated_at_utc")), p, snap))
    if not candidates:
        return None, None
    candidates.sort(key=lambda t: t[0])
    _, path, snap = candidates[-1]
    return snap, path


def load_actuals_map(data_dir: Path, gw: int):
    p = data_dir / "actuals" / f"gw{gw:02d}" / f"actuals_gw{gw:02d}.json"
    if not p.exists():
        return None, p
    doc = json.loads(p.read_text(encoding="utf-8"))
    out = {}
    for r in _players(doc):
        pid = _player_id(r)
        if pid is not None:
            out[pid] = r
    return out, p


def join_rows(snapshot: dict, actuals_map: dict) -> list[dict]:
    rows = []
    for pr in _players(snapshot):
        pid = _player_id(pr)
        if pid is None:
            continue
        ar = actuals_map.get(pid)

        own = pr.get("own_model") if isinstance(pr.get("own_model"), dict) else pr
        sq = pr.get("sideline_quant") if isinstance(pr.get("sideline_quant"), dict) else None

        tfc = pr.get("target_fixture_count")
        if tfc is None:
            tfc = own.get("target_fixture_count")
        try:
            tfc = int(tfc) if tfc is not None else None
        except (TypeError, ValueError):
            tfc = None

        avail = pr.get("availability")
        avail_status = avail.get("status") if isinstance(avail, dict) else pr.get("availability_status")

        a_min = _num(ar.get("actual_minutes_gw")) if ar else None
        a_starts = _num(ar.get("actual_starts_gw")) if ar else None
        a_any = _num(ar.get("actual_any_start_gw")) if ar else None
        if a_any is None and a_starts is not None:
            a_any = 1.0 if a_starts >= 1 else 0.0

        own_min = _num(_first(own, OWN_MIN_KEYS))
        own_start = _num(_first(own, OWN_START_ANY_KEYS))
        if own_start is None and tfc == 1:
            own_start = _num(_first(own, OWN_START_PF_KEYS))
        if own_start is not None and not (0.0 <= own_start <= 1.0):
            own_start = None

        sq_min = _num(_first(sq, SQ_MIN_KEYS))
        sq_start = _num(_first(sq, SQ_START_KEYS))
        sq_src = "start_prob_mean" if sq_start is not None else None
        if sq_start is None:
            sq_start = _num(_first(sq, SQ_START60_KEYS))
            sq_src = "start60_prob_mean" if sq_start is not None else None
        if sq_start is not None and not (0.0 <= sq_start <= 1.0):
            sq_start, sq_src = None, None

        own_pts = _num(_first(own, OWN_PTS_KEYS))
        sq_pts = _num(_first(sq, SQ_PTS_KEYS))
        a_pts = _num(ar.get("actual_points_gw")) if ar else None

        rows.append({
            "fpl_id": pid,
            "web_name": pr.get("web_name") or pr.get("name") or "",
            "position": pr.get("position") or "Unknown",
            "gw_type": _gw_type(tfc),
            "target_fixture_count": tfc,
            "availability_status": avail_status,
            "actual_minutes_gw": a_min,
            "actual_starts_gw": a_starts,
            "actual_any_start_gw": a_any,
            "own_expected_minutes": own_min,
            "own_start_prob": own_start,
            "sq_expected_minutes": sq_min,
            "sq_start_prob": sq_start,
            "sq_start_source": sq_src,
            "own_expected_points": own_pts,
            "sq_expected_points": sq_pts,
            "actual_points_gw": a_pts,
        })
    return rows


def _pairs(rows, pred_key, act_key, prob=False):
    out = []
    for r in rows:
        p, a = r.get(pred_key), r.get(act_key)
        if p is None or a is None:
            continue
        if prob and not (0.0 <= p <= 1.0 and a in (0, 1)):
            continue
        out.append((p, a))
    return out


def minutes_metrics(pairs):
    n = len(pairs)
    if n == 0:
        return {"n": 0, "mae": None, "rmse": None, "bias": None}
    errs = [p - a for p, a in pairs]
    return {
        "n": n,
        "mae": round(sum(abs(e) for e in errs) / n, 4),
        "rmse": round(math.sqrt(sum(e * e for e in errs) / n), 4),
        "bias": round(sum(errs) / n, 4),
    }


def start_metrics(pairs):
    n = len(pairs)
    if n == 0:
        return {"n": 0, "brier": None, "bias": None}
    return {
        "n": n,
        "brier": round(sum((p - y) ** 2 for p, y in pairs) / n, 4),
        "bias": round(sum(p - y for p, y in pairs) / n, 4),
    }


def compute_block(rows):
    own_min = _pairs(rows, "own_expected_minutes", "actual_minutes_gw")
    sq_min = _pairs(rows, "sq_expected_minutes", "actual_minutes_gw")
    inter_min = [r for r in rows if r["own_expected_minutes"] is not None
                 and r["sq_expected_minutes"] is not None
                 and r["actual_minutes_gw"] is not None]
    own_st = _pairs(rows, "own_start_prob", "actual_any_start_gw", prob=True)
    sq_st = _pairs(rows, "sq_start_prob", "actual_any_start_gw", prob=True)
    inter_st = [r for r in rows if r["own_start_prob"] is not None
                and r["sq_start_prob"] is not None
                and r["actual_any_start_gw"] in (0, 1)]
    own_pts = _pairs(rows, "own_expected_points", "actual_points_gw")
    sq_pts = _pairs(rows, "sq_expected_points", "actual_points_gw")
    inter_pts = [r for r in rows if r.get("own_expected_points") is not None
                 and r.get("sq_expected_points") is not None
                 and r.get("actual_points_gw") is not None]
    return {
        "counts": {
            "players": len(rows),
            "own_minutes_valid": len(own_min),
            "sq_minutes_valid": len(sq_min),
            "minutes_intersection": len(inter_min),
            "own_start_valid": len(own_st),
            "sq_start_valid": len(sq_st),
            "start_intersection": len(inter_st),
            "own_points_valid": len(own_pts),
            "sq_points_valid": len(sq_pts),
            "points_intersection": len(inter_pts),
        },
        "minutes": {
            "own": minutes_metrics(own_min),
            "sideline_quant": minutes_metrics(sq_min),
            "own_intersection": minutes_metrics(_pairs(inter_min, "own_expected_minutes", "actual_minutes_gw")),
            "sideline_quant_intersection": minutes_metrics(_pairs(inter_min, "sq_expected_minutes", "actual_minutes_gw")),
        },
        "starts": {
            "own": start_metrics(own_st),
            "sideline_quant": start_metrics(sq_st),
            "own_intersection": start_metrics(_pairs(inter_st, "own_start_prob", "actual_any_start_gw", prob=True)),
            "sideline_quant_intersection": start_metrics(_pairs(inter_st, "sq_start_prob", "actual_any_start_gw", prob=True)),
        },
        "points": {
            "own": minutes_metrics(own_pts),
            "sideline_quant": minutes_metrics(sq_pts),
            "own_intersection": minutes_metrics(_pairs(inter_pts, "own_expected_points", "actual_points_gw")),
            "sideline_quant_intersection": minutes_metrics(_pairs(inter_pts, "sq_expected_points", "actual_points_gw")),
        },
    }


def segment_metrics(rows):
    by_pos, by_type = {}, {}
    for r in rows:
        by_pos.setdefault(r["position"], []).append(r)
        by_type.setdefault(r["gw_type"], []).append(r)
    return {
        "by_position": {k: compute_block(v) for k, v in sorted(by_pos.items())},
        "by_gw_type": {k: compute_block(v) for k, v in sorted(by_type.items())},
    }


def backtest_gw(data_dir: Path, gw: int, explicit_forecast=None, out_dir: Path | None = None, write=True):
    fdir = data_dir / "forecasts" / f"gw{gw:02d}"
    snap, spath = select_snapshot(fdir, gw, explicit_forecast)
    if snap is None:
        print(f"GW{gw}: нет валидного pre-match снимка — пропуск.", file=sys.stderr)
        return None
    amap, apath = load_actuals_map(data_dir, gw)
    if amap is None:
        print(f"GW{gw}: нет файла факта {apath} — пропуск.", file=sys.stderr)
        return None

    rows = join_rows(snap, amap)
    block = compute_block(rows)
    block["counts"]["snapshot_players"] = len(_players(snap))
    block["counts"]["matched_actuals"] = len(rows)

    report = {
        "schema_version": SCHEMA_VERSION,
        "gameweek": gw,
        "generated_at_utc": _now_utc(),
        "forecast_file": str(spath),
        "forecast_generated_at_utc": _meta(snap).get("generated_at_utc"),
        "actuals_file": str(apath),
        "sq_start_metric": "start_prob_mean (fallback: start60_prob_mean, см. sq_start_source)",
        **block,
        "segments": segment_metrics(rows),
        "rows": rows,
    }

    if write and out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"gw{gw:02d}_comparison.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(out_dir / f"gw{gw:02d}_rows.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=ROW_FIELDS)
            w.writeheader()
            w.writerows(rows)
    return report


def discover_gameweeks(data_dir: Path):
    gws = set()
    fdir = data_dir / "forecasts"
    if fdir.exists():
        for p in fdir.glob("gw*"):
            if p.is_dir() and p.name[2:].isdigit():
                gws.add(int(p.name[2:]))
    return sorted(gws)


def run_backtest(data_dir: Path, gameweeks=None, out_dir: Path | None = None, explicit_forecast=None):
    out_dir = out_dir or data_dir / "backtest"
    gws = gameweeks or discover_gameweeks(data_dir)
    reports = []
    for gw in gws:
        rep = backtest_gw(data_dir, gw, explicit_forecast, out_dir)
        if rep is not None:
            reports.append(rep)

    all_rows = [r for rep in reports for r in rep["rows"]]
    aggregate = compute_block(all_rows)
    aggregate["segments"] = segment_metrics(all_rows)
    aggregate["gameweeks"] = [rep["gameweek"] for rep in reports]

    summary = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": _now_utc(),
        "gameweeks": aggregate["gameweeks"],
        "per_gw": {str(rep["gameweek"]): {k: v for k, v in rep.items() if k != "rows"} for rep in reports},
        "aggregate": aggregate,
    }
    if reports:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "backtest_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return reports, summary


def main():
    ap = argparse.ArgumentParser(description="Бэктест прогнозов минут и стартов FPL")
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--gameweeks", default=None)
    ap.add_argument("--forecast-file", default=None)
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    gws = [int(x) for x in args.gameweeks.split(",")] if args.gameweeks else None
    if args.forecast_file and gws and len(gws) != 1:
        ap.error("--forecast-file требует ровно один --gameweeks")
    if args.forecast_file and not gws:
        snap = json.loads(Path(args.forecast_file).read_text(encoding="utf-8"))
        gws = [_meta(snap)["target_gw"]]

    reports, summary = run_backtest(data_dir, gws, Path(args.out_dir) if args.out_dir else None,
                                    Path(args.forecast_file) if args.forecast_file else None)
    if not reports:
        print("Бэктест пока пуст: нет туров, где есть и снимок, и факт. Это нормально.")
        return

    print("=== BACKTEST: minutes (MAE/RMSE/Bias), starts (Brier/Bias) ===")
    for rep in reports:
        m, s = rep["minutes"], rep["starts"]
        print(f"GW{rep['gameweek']:02d} | own: MAE={m['own']['mae']} RMSE={m['own']['rmse']} "
              f"Bias={m['own']['bias']} Brier={s['own']['brier']} | "
              f"SQ: MAE={m['sideline_quant']['mae']} Brier={s['sideline_quant']['brier']} "
              f"(intersection n={rep['counts']['minutes_intersection']})")
    agg = summary["aggregate"]
    print(f"TOTAL {agg['gameweeks']}: own MAE={agg['minutes']['own']['mae']}, "
          f"SQ MAE={agg['minutes']['sideline_quant']['mae']}, "
          f"own Brier={agg['starts']['own']['brier']}, SQ Brier={agg['starts']['sideline_quant']['brier']}")


if __name__ == "__main__":
    main()
