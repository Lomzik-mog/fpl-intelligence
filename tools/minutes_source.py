"""Источник минут и стартов для расчётов. Политика проекта (зафиксирована):
PRIMARY = sideline_quant — основной источник для xP/капитана/трансферов.
OWN (minutes-v0.1) — теневой режим: архивируется для бэктеста, в расчёты НЕ подмешивается.
Если у игрока нет валидного SQ — минуты/старты = None с явной причиной (не выдумываем).
Контрольная точка: после 8 туров сравниваем OWN vs SQ и решаем, менять ли PRIMARY.
"""
from __future__ import annotations
import argparse, json, math, re
from datetime import datetime, timezone
from pathlib import Path

PRIMARY_SOURCE = "sideline_quant"
SHADOW_SOURCE = "own_model"
FALLBACK_TO_OWN = False  # по решению: SQ-only, OWN не подставляем

def _num(v):
    if v is None or isinstance(v, bool): return None
    try: f = float(v)
    except (TypeError, ValueError): return None
    if math.isnan(f) or math.isinf(f): return None
    return f

def _prob(v):
    f = _num(v)
    if f is None or not (0.0 <= f <= 1.0): return None
    return f

def _players(doc):
    return doc.get("players") or doc.get("rows") or []

def _meta(snap):
    m = snap.get("snapshot")
    return m if isinstance(m, dict) else snap

def resolve_minutes(player_row):
    pid = player_row.get("fpl_id") or player_row.get("id")
    base = {"fpl_id": pid, "web_name": player_row.get("web_name") or "",
            "position": player_row.get("position") or "Unknown",
            "target_fixture_count": player_row.get("target_fixture_count"),
            "source": None, "expected_minutes_gw": None,
            "start_prob": None, "start60_prob": None, "cameo_prob": None,
            "bonus_gw": None, "defcon_gw": None, "reason": None}
    sq = player_row.get("sideline_quant")
    if not isinstance(sq, dict) or sq.get("available") is not True:
        base["reason"] = "sq_unavailable"; return base
    mins = _num(sq.get("expected_minutes_gw"))
    if mins is None:
        base["reason"] = "sq_minutes_missing"; return base
    base.update(source=PRIMARY_SOURCE, expected_minutes_gw=mins,
                start_prob=_prob(sq.get("start_prob_mean")),
                start60_prob=_prob(sq.get("start60_prob_mean")),
                # Вероятность выхода на замену: без неё очки за выход
                # занижаются у всех резервистов (см. appearance_points).
                cameo_prob=_prob(sq.get("cameo_prob_mean")),
                bonus_gw=_num(sq.get("bonus_gw")),
                defcon_gw=_num(sq.get("defcon_gw")), reason="ok")
    return base

def build_minutes_table(snapshot):
    rows, by_pos, reasons = [], {}, {}
    for pr in _players(snapshot):
        r = resolve_minutes(pr); rows.append(r)
        s = by_pos.setdefault(r["position"], {"n": 0, "sq": 0})
        s["n"] += 1
        if r["source"] == PRIMARY_SOURCE: s["sq"] += 1
        reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    return {"rows": rows, "by_position": by_pos, "reasons": reasons,
            "total": len(rows),
            "with_sq": sum(1 for r in rows if r["source"] == PRIMARY_SOURCE)}

def _ts(s):
    t = str(s).strip().replace("Z", "+00:00")
    t = re.sub(r"T(\d{2})-(\d{2})-(\d{2})", r"T\1:\2:\3", t)
    try:
        d = datetime.fromisoformat(t)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        return datetime.min.replace(tzinfo=timezone.utc)

def latest_snapshot(data_dir, target_gw=None):
    best = None
    fdir = Path(data_dir) / "forecasts"
    if not fdir.exists(): return None
    for p in fdir.glob("gw*/*.json"):
        if target_gw is not None and p.parent.name != "gw%02d" % int(target_gw):
            continue
        try: d = json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception: continue
        m = _meta(d)
        if m.get("is_pre_match") is not True: continue
        k = _ts(m.get("generated_at_utc"))
        if best is None or k > best[0]: best = (k, p, d)
    return best

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    args = ap.parse_args()
    found = latest_snapshot(args.data_dir)
    if not found:
        print("Нет предматчевого снимка локально."); return
    _, p, snap = found
    t = build_minutes_table(snap)
    print("Снимок:", p.name, "| PRIMARY =", PRIMARY_SOURCE, "| FALLBACK_TO_OWN =", FALLBACK_TO_OWN)
    print(f"Покрытие SQ: {t['with_sq']}/{t['total']}")
    for pos in ["GKP", "DEF", "MID", "FWD"]:
        s = t["by_position"].get(pos)
        if s: print(f"  {pos}: {s['sq']}/{s['n']}")
    print("Причины пропусков:", t["reasons"])

if __name__ == "__main__":
    main()
