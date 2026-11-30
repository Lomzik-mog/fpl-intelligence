"""Captaincy + Differential Finder.
Входы: xP v2 (data/xp/gwXX.csv), bootstrap (ownership, price).
Капитан: топ-10 по xP с floor/ceiling/risk.
Дифференциал: xP × (1 − ownership) × P(start), где ownership < 20%.
"""
from __future__ import annotations
import json
from pathlib import Path
import pandas as pd


def _detect_target_gw(data_dir: Path) -> int:
    """Определяет целевой GW из bootstrap (is_next или is_current + 1)."""
    boot_path = data_dir / "latest" / "bootstrap.json"
    if not boot_path.exists():
        raise FileNotFoundError(f"bootstrap.json не найден: {boot_path}")
    boot = json.loads(boot_path.read_text(encoding="utf-8-sig"))
    events = boot.get("events", [])
    for e in events:
        if e.get("is_next"):
            return e["id"]
    current = next((e["id"] for e in events if e.get("is_current")), None)
    if current is not None:
        return current + 1
    raise ValueError("Не удалось определить целевой GW из bootstrap")


def load_xp_and_bootstrap(data_dir: Path, target_gw: int | None = None):
    """Загружает xP CSV и bootstrap, возвращает объединённый DataFrame."""
    xp_dir = data_dir / "xp"
    if not xp_dir.exists():
        return None, None, "нет папки data/xp"
    
    if target_gw is None:
        try:
            target_gw = _detect_target_gw(data_dir)
        except (FileNotFoundError, ValueError) as e:
            return None, None, f"не удалось определить GW: {e}"
    
    xp_path = xp_dir / f"gw{target_gw:02d}.csv"
    if not xp_path.exists():
        return None, None, f"нет xP для GW{target_gw}. Запустите расчёт xP v2"
    
    xp = pd.read_csv(xp_path, encoding="utf-8-sig")
    boot = json.loads((data_dir / "latest" / "bootstrap.json").read_text(encoding="utf-8-sig"))
    elements = {e["id"]: e for e in boot["elements"]}
    xp["ownership"] = xp["fpl_id"].map(lambda pid: elements.get(pid, {}).get("selected_by_percent", 0))
    xp["price"] = xp["fpl_id"].map(lambda pid: elements.get(pid, {}).get("now_cost", 0) / 10)
    for col in ("xP", "p_start", "p60", "xp_cs", "xp_goals", "xp_assists",
                "ownership", "price", "minutes_sq"):
        if col in xp.columns:
            xp[col] = pd.to_numeric(xp[col], errors="coerce")
    gw = int(xp_path.stem[2:])
    return xp, gw, None


def captaincy(xp: pd.DataFrame, min_p_start: float = 0.7, top_n: int = 10):
    """Топ-N капитанов по xP с оценкой риска."""
    d = xp.dropna(subset=["xP", "p60", "p_start"]).copy()
    d = d[d["p_start"] >= min_p_start]
    if d.empty:
        return pd.DataFrame()
    d["cs_share"] = (d["xp_cs"].fillna(0) / d["xP"].clip(lower=0.01)).clip(upper=1)
    d["risk"] = (0.3 * d["cs_share"] + 0.2 * (1 - d["p60"].fillna(0)) + 0.1 * (1 - d["p_start"].fillna(0))).clip(upper=1)
    d["floor"] = (d["xP"] * (1 - d["risk"])).round(2)
    d["ceiling"] = (d["xP"] * (1 + d["risk"] * 0.5)).round(2)
    d["risk_label"] = d["risk"].apply(lambda r: "🟢 низкий" if r < 0.25 else ("🟡 средний" if r < 0.45 else "🔴 высокий"))
    d = d.sort_values("xP", ascending=False).head(top_n)
    return d[["web_name", "team", "pos", "opponents", "xP", "p_start", "p60", "floor", "ceiling", "risk", "risk_label", "ownership", "price"]]


def differentials(xp: pd.DataFrame, max_ownership: float = 20.0, min_p_start: float = 0.5, top_n: int = 20):
    """Недооценённые игроки: xP × (1 − ownership) × P(start)."""
    d = xp.dropna(subset=["xP", "p_start"]).copy()
    d = d[(d["ownership"] <= max_ownership) & (d["p_start"] >= min_p_start)]
    if d.empty:
        return pd.DataFrame()
    d["diff_score"] = (d["xP"] * (1 - d["ownership"] / 100) * d["p_start"]).round(2)
    d = d.sort_values("diff_score", ascending=False).head(top_n)
    return d[["web_name", "team", "pos", "opponents", "xP", "p_start", "ownership", "price", "diff_score"]]


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--gw", type=int, default=None)
    args = ap.parse_args()
    xp, gw, err = load_xp_and_bootstrap(Path(args.data_dir), args.gw)
    if err:
        print("Ошибка:", err)
    else:
        print(f"GW{gw} · игроков с xP: {xp['xP'].notna().sum()}")
        print("\n=== КАПИТАНЫ (топ-5) ===")
        cap = captaincy(xp, top_n=5)
        print(cap.to_string(index=False))
        print("\n=== ДИФФЕРЕНЦИАЛЫ (топ-5) ===")
        diff = differentials(xp, top_n=5)
        print(diff.to_string(index=False))
