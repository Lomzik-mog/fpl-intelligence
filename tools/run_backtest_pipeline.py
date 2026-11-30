"""Раннер для извлечения фактов по завершённым турам и запуска бэктеста.
Запускается из collect.yml после шага архивации снимка.
Не падает: при ошибках на отдельных турах логирует и продолжает.

Субкоманды:
  actuals   — извлечь факты по завершённым турам (с --no-overwrite);
  backtest  — сверить прогнозы с фактом;
  all       — оба шага подряд.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import forecast_actuals   # type: ignore
import forecast_backtest  # type: ignore

DATA_DIR = ROOT / "data"
BOOTSTRAP = DATA_DIR / "latest" / "bootstrap.json"
HISTORY_DIR = DATA_DIR / "history"


def _finished_with_history():
    """Возвращает (пересечение, туры-без-истории)."""
    if not BOOTSTRAP.exists():
        return [], [], "bootstrap.json не найден"
    boot = json.loads(BOOTSTRAP.read_text(encoding="utf-8"))
    finished = {e["id"] for e in boot.get("events", []) if e.get("finished")}
    # Готовность по матчам: все fixtures сыграны -> тур готов без флага finished
    fx_path = DATA_DIR / "latest" / "fixtures.json"
    if fx_path.exists():
        fx = json.loads(fx_path.read_text(encoding="utf-8-sig"))
        by_ev = {}
        for f in fx:
            ev = f.get("event")
            if ev:
                by_ev.setdefault(ev, []).append(bool(f.get("finished")))
        cur_ids = [e["id"] for e in boot.get("events", []) if e.get("is_current")]
        cur = cur_ids[0] if cur_ids else max(finished, default=0)
        now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for e in boot.get("events", []):
            gid = e["id"]
            states = by_ev.get(gid, [])
            if gid <= cur and states and all(states) and e.get("deadline_time", "9999") <= now_iso:
                finished.add(gid)
    available = set()
    if HISTORY_DIR.exists():
        for p in HISTORY_DIR.glob("live_gw*.json"):
            tail = p.stem.replace("live_gw", "")
            if tail.isdigit():
                available.add(int(tail))
    gws = sorted(finished & available)
    missing = sorted(finished - available)
    return gws, missing, None


def run_actuals():
    print("=== Извлечение фактов по завершённым турам ===")
    gws, missing, err = _finished_with_history()
    if err:
        print(f"Предупреждение: {err}. Пропуск.")
        return 0
    if missing:
        print(f"Предупреждение: {len(missing)} завершённых туров без истории: {missing}")
    if not gws:
        print("Нет туров, для которых есть live_gw*.json. Пропуск.")
        return 0
    print(f"Будут обработаны GW: {gws}")
    refresh = set(gws[-2:])  # два последних тура переизвлекаем: провизорные -> финальные
    ok, skip, fail = [], [], []
    for gw in gws:
        print(f"  -> GW{gw} ...", end=" ", flush=True)
        out_file = DATA_DIR / "actuals" / f"gw{gw:02d}" / f"actuals_gw{gw:02d}.json"
        if out_file.exists():
            try:
                old_doc = json.loads(out_file.read_text(encoding="utf-8-sig"))
                old_rows = old_doc.get("players") or []
                has_points = bool(old_rows) and "actual_points_gw" in old_rows[0]
            except Exception:
                has_points = False
            if has_points and gw not in refresh:
                print("уже есть — пропуск"); skip.append(gw); continue
            print("старая схема — пересобираю с очками ...", end=" ", flush=True)
            argv = ["--gw", str(gw), "--data-dir", str(DATA_DIR)]
        else:
            argv = ["--gw", str(gw), "--data-dir", str(DATA_DIR), "--no-overwrite"]
        try:
            rc = forecast_actuals.main(argv)
            if rc in (0, None):
                print("OK"); ok.append(gw)
            else:
                print(f"exit={rc}"); fail.append(gw)
        except SystemExit as e:
            if e.code in (0, None):
                print("OK"); ok.append(gw)
            else:
                print(f"exit={e.code}"); fail.append(gw)
        except Exception as e:
            print(f"ОШИБКА: {type(e).__name__}: {e}"); fail.append(gw)
    print(f"Итого: извлечено {len(ok)}, уже было {len(skip)}, с ошибками {len(fail)}")
    return 0 if not fail else 1


def run_backtest():
    print("=== Бэктест (прогноз vs факт) ===")
    try:
        reports, summary = forecast_backtest.run_backtest(DATA_DIR)
    except Exception as e:
        print(f"Бэктест упал: {type(e).__name__}: {e}")
        return 1
    if not reports:
        print("Бэктест пока пуст: нет туров, где есть и снимок, и факт. Это нормально.")
        return 0
    gws = [r["gameweek"] for r in reports]
    agg = summary["aggregate"]
    own_m = agg["minutes"]["own"]
    sq_m = agg["minutes"]["sideline_quant"]
    own_s = agg["starts"]["own"]
    sq_s = agg["starts"]["sideline_quant"]
    print(f"Посчитано для GW: {gws}")
    print(f"Минуты — own MAE={own_m['mae']} RMSE={own_m['rmse']} Bias={own_m['bias']} | "
          f"SQ MAE={sq_m['mae']} Bias={sq_m['bias']}")
    print(f"Старты — own Brier={own_s['brier']} Bias={own_s['bias']} | "
          f"SQ Brier={sq_s['brier']} Bias={sq_s['bias']}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Факты + бэктест для завершённых туров")
    ap.add_argument("action", choices=["actuals", "backtest", "all"])
    args = ap.parse_args()
    rc = 0
    if args.action in ("actuals", "all"):
        rc |= run_actuals()
    if args.action in ("backtest", "all"):
        rc |= run_backtest()
    return rc


if __name__ == "__main__":
    sys.exit(main())
