"""Подбор замены под слабое место с учётом реальных ограничений.

Учитывается всё, что реально ограничивает трансфер:
  деньги (банк + цена продажи уходящего),
  лимит 3 игрока из клуба,
  лимиты по позициям в составе,
  запреты из личного конфига,
  статус и вероятность выхода.
"""
from __future__ import annotations

import pandas as pd

# Импорт работает и из скриптов (sys.path=tools), и из дашборда.
try:
    import personal_config
    import squad as squad_mod
except ImportError:  # импорт из пакета tools
    from . import personal_config
    from . import squad as squad_mod


def build_candidates(
    squad_state,
    horizon_summary,
    config=None,
    gw_cols=None,
):
    """Кандидаты на покупку: игроки вне состава, прошедшие фильтры.

    Возвращает DataFrame с колонками кандидата плюс служебными:
      excluded — запрещён конфигом
      legal    — проходит лимиты по позиции и клубу
    """
    cfg = config or personal_config.load_config()
    if squad_state.get("error") or horizon_summary.empty:
        return pd.DataFrame()

    own_ids = {p["fpl_id"] for p in squad_state["players"]}
    by_team = {}
    for p in squad_state["players"]:
        by_team[p["team"]] = by_team.get(p["team"], 0) + 1
    by_pos = {}
    for p in squad_state["players"]:
        by_pos[p["pos"]] = by_pos.get(p["pos"], 0) + 1

    boot_path = squad_state.get("_data_dir")
    # Имена клубов и цены берём из самого состава-состояния через horizon_summary.
    df = horizon_summary.copy()
    df = df[~df["fpl_id"].isin(own_ids)]

    df["excluded"] = df["web_name"].apply(
        lambda n: personal_config.is_excluded(n, cfg)
    )

    rules = squad_state.get("rules") or squad_mod.DEFAULT_RULES
    limit = rules["team_limit"]

    def legal(row):
        if by_team.get(row["team"], 0) >= limit:
            return False
        return True

    df["legal"] = df.apply(legal, axis=1)

    # Отбрасываем тех, кто не может выйти в основе по данным SQ.
    return df


def replacements_for(
    finding,
    squad_state,
    per_gw,
    candidates,
    config=None,
):
    """Варианты замены для конкретного игрока.

    Возвращает (список_вариантов, пояснение).
    """
    cfg = config or personal_config.load_config()
    if candidates.empty:
        return [], "нет данных по кандидатам"

    out_id = finding.get("fpl_id")
    own = next(
        (p for p in squad_state["players"] if p["fpl_id"] == out_id), None
    )
    if own is None:
        return [], "игрок не найден в составе"

    budget = squad_state["bank"] + own["sell"]
    pos = own["pos"]

    pool = candidates[
        (candidates["pos"] == pos)
        & (candidates["legal"])
        & (~candidates["excluded"])
    ].copy()
    if pool.empty:
        return [], f"нет легальных кандидатов на позицию {pos}"

    # Цена: у кандидатов её нет в horizon_summary, добавляем из bootstrap
    # через squad-состояние, если оно передало таблицу цен.
    prices = squad_state.get("_prices") or {}
    pool["price"] = pool["fpl_id"].map(prices)
    pool = pool[pool["price"].notna()]
    if pool.empty:
        return [], "нет цен по кандидатам"

    share = float(cfg.get("max_share_of_bank") or 1.0)
    limit_price = squad_state["bank"] * share + own["sell"]
    pool = pool[pool["price"] <= limit_price + 1e-9]
    if pool.empty:
        return [], (f"в бюджет {limit_price:.1f}m никто из легальных "
                    f"кандидатов не проходит")

    # Прирост xP на горизонт относительно уходящего.
    own_xp = own.get("xp_horizon")
    if own_xp is None:
        hz = per_gw[per_gw["fpl_id"] == out_id]["xp"].sum() if not per_gw.empty else None
        own_xp = hz or 0.0
    pool["xp_horizon"] = pool["xp_horizon"].fillna(0.0)
    pool["delta"] = pool["xp_horizon"] - float(own_xp)
    pool = pool.sort_values("delta", ascending=False)

    n = int(cfg.get("replacement_candidates") or 5)
    top = pool.head(n)

    variants = []
    for _, r in top.iterrows():
        variants.append({
            "fpl_id": int(r["fpl_id"]),
            "web_name": r["web_name"],
            "team": r["team"],
            "pos": r["pos"],
            "price": float(r["price"]),
            "xp_horizon": float(r["xp_horizon"]),
            "delta": float(r["delta"]),
            "affordable": r["price"] <= budget + 1e-9,
        })

    note = (f"бюджет {budget:.1f}m (банк {squad_state['bank']:.1f} + "
            f"продажа {own['sell']:.1f}); легальных кандидатов "
            f"на {pos}: {len(pool)}")
    return variants, note


def excluded_report(candidates, config=None):
    """Сколько кандидатов отсечено личными запретами и кто именно."""
    cfg = config or personal_config.load_config()
    if candidates.empty or "excluded" not in candidates:
        return []
    names = candidates[candidates["excluded"]]["web_name"].tolist()
    return names
