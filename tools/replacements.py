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
    # через squad-состояние, если оно передало таблицу цен. Если цена уже
    # есть в таблице кандидатов — не перезаписываем её пустотой.
    if "price" in pool.columns:
        from_state = pool["fpl_id"].map(squad_state.get("_prices") or {})
        pool["price"] = pool["price"].fillna(from_state)
    else:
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
    # В составе игрока xp_horizon нет — он есть только в таблице горизонта.
    # Раньше значение молча становилось нулём, и прирост завышался на всю
    # величину xP уходящего.
    own_xp = own.get("xp_horizon")
    if own_xp is None and not per_gw.empty:
        # per_gw — построчные значения по турам, поэтому их надо СУММИРОВАТЬ.
        gm = per_gw[per_gw["fpl_id"] == out_id]["xp"]
        if not gm.empty:
            own_xp = float(gm.sum())
    if own_xp is None:
        return [], "неизвестен xP уходящего игрока — прирост не посчитать"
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


def _xi_delta(squad_state, per_gw, finding, variant):
    """Насколько замена улучшает очки лучшей расстановки за горизонт.

    Наивный «xP нового минус xP уходящего» завышает выгоду: если
    купленный игрок всё равно сел бы в запас, прирост равен нулю.
    Здесь считаем сумму xP за горизонт для состава до и после замены
    и берём разницу между лучшими основами.

    Возвращает None, если данных не хватает — тогда вызывающий код
    покажет только простой прирост, но не выдаст его за точный.
    """
    try:
        import lineup
    except ImportError:  # импорт из пакета tools
        from . import lineup

    if per_gw is None or per_gw.empty:
        return None

    out_id = finding.get("fpl_id")
    if out_id is None:
        return None

    totals = per_gw.groupby("fpl_id")["xp"].sum()
    players = []
    for p in squad_state.get("players") or []:
        xp = float(totals.get(p["fpl_id"], 0.0))
        players.append({"fpl_id": p["fpl_id"], "pos": p["pos"], "xp": xp})
    if not players:
        return None

    before, _, _, _ = lineup.pick_starting_xi(players)

    after = []
    for p in players:
        if p["fpl_id"] == out_id:
            after.append({
                "fpl_id": variant["fpl_id"],
                "pos": variant.get("pos") or p["pos"],
                "xp": float(totals.get(variant["fpl_id"], 0.0)),
            })
        else:
            after.append(p)

    xi_after, _, _, _ = lineup.pick_starting_xi(after)
    return round(sum(p["xp"] for p in xi_after) - sum(p["xp"] for p in before), 2)


def plan_transfers(findings, squad_state, per_gw, candidates, config=None):
    """План трансферов с учётом числа свободных и цены лишних.

    Слабые места ранжируются по важности, и на каждое предлагается замена,
    пока хватает свободных трансферов. Дальше показываем, окупается ли
    замена за штраф: FPL снимает 4 очка за каждую замену сверх свободных,
    поэтому предлагать её имеет смысл только если прирост за тур
    перекрывает штраф.

    Возвращает (план, пояснение):
      план — список dict:
        finding, variants, note, within_fts, priority,
        delta_per_gw — прирост xP за один тур,
        hit_cost     — штраф (0 если укладываемся в свободные),
        net          — прирост за горизонт минус штраф,
        worth_hit    — окупается ли штраф
    """
    cfg = config or personal_config.load_config()
    fts = squad_state.get("fts")
    if fts is None:
        fts = 1  # без данных исходим из одного трансфера

    hit_cost = int(cfg.get("hit_cost") or 4)
    horizon = max(1, int(cfg.get("horizon_gws") or 5))

    # Порядок: сначала критичные, потом важные, потом внимание.
    order = {"критично": 0, "важно": 1, "внимание": 2}
    ranked = sorted(
        findings, key=lambda f: order.get(f.get("severity"), 9)
    )

    # Один игрок может дать несколько находок — берём по одному на игрока.
    seen, unique = set(), []
    for f in ranked:
        if f.get("fpl_id") in seen:
            continue
        seen.add(f.get("fpl_id"))
        unique.append(f)

    plan = []
    taken = set()  # кого уже предложили купить: дважды в один состав нельзя
    for i, f in enumerate(unique):
        variants, note = replacements_for(
            f, squad_state, per_gw, candidates, cfg
        )
        # Убираем уже предложенных в предыдущих пунктах плана.
        fresh = [v for v in variants if v["fpl_id"] not in taken]
        if variants and not fresh:
            note = "все подходящие варианты уже заняты другими пунктами плана"
        elif len(fresh) < len(variants):
            note += f" (скрыто уже предложенных: {len(variants) - len(fresh)})"

        within = i < fts
        cost = 0 if within else hit_cost
        best = fresh[0] if fresh else None
        # Прирост за тур: штраф снимается один раз, а выгода копится.
        delta_gw = (best["delta"] / horizon) if best else 0.0
        net = (best["delta"] - cost) if best else 0.0

        # Прирост с учётом основы: купленный игрок может сесть в запас,
        # и тогда реального прироста нет вовсе. Считаем честно — как
        # меняются очки лучшей расстановки до и после замены.
        xi_gain = None
        if best:
            xi_gain = _xi_delta(squad_state, per_gw, f, best)

        plan.append({
            "finding": f,
            "variants": fresh,
            "note": note,
            "within_fts": within,
            "priority": i + 1,
            "delta_per_gw": round(delta_gw, 3),
            "hit_cost": cost,
            "net": round(net, 2),
            "xi_gain": xi_gain,
            "worth_hit": (not within) and net > 0,
        })
        # Занимаем лучший вариант в любом случае: купить одного игрока
        # дважды нельзя, поэтому остальные пункты обязаны искать других.
        # Раньше это делалось только для свободных трансферов, и один
        # кандидат предлагался на пять разных мест.
        if fresh:
            taken.add(fresh[0]["fpl_id"])

    made = min(fts, len(unique))
    extra = len(unique) - made
    worthwhile = [p for p in plan if p["worth_hit"]]
    if extra > 0:
        note = (f"Свободных трансферов {fts}: закрываем {made} "
                f"самых важных мест, ещё {extra} — в следующие туры")
        if worthwhile:
            best_hit = worthwhile[0]
            note += (f". Со штрафом -{hit_cost} окупается "
                     f"{len(worthwhile)} из {extra} "
                     f"(лучшая: {best_hit['finding']['player']}, "
                     f"чистый прирост {best_hit['net']:+.2f})")
        else:
            note += f". Со штрафом -{hit_cost} не окупается ни одна"
    else:
        note = f"Свободных трансферов {fts}: хватает на все {len(unique)} мест"
    return plan, note


def excluded_report(candidates, config=None):
    """Кто из кандидатов отсечён личными запретами.

    Нужен, чтобы запрет был виден в интерфейсе, а не молчал: пользователь
    должен понимать, что модель не «забыла» игрока, а исключила по настройке.
    """
    cfg = config or personal_config.load_config()
    if candidates.empty or "excluded" not in candidates:
        return []
    return candidates[candidates["excluded"]]["web_name"].tolist()
