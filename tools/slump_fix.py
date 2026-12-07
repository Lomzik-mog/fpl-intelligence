"""Замена под конкретный провальный тур.

План замен и календарь отвечают на разные вопросы: первый — «кто слаб
в среднем», второй — «когда именно тяжело». Менять нужно там, где оба
ответа совпадают: игрок слаб в среднем И проваливается в конкретный тур.

Отдельная тонкость: кандидат должен быть хорош НЕ ТОЛЬКО в провальном
туре. Игрок, который блеснёт в GW17 и провалится в GW18-19, — это та же
проблема, перенесённая на два тура. Поэтому оценивается и сам тур,
и остаток горизонта после него.
"""

import pandas as pd

# Насколько важен остаток горизонта относительно провального тура.
# 0.6 — приоритет провалу, но без игнорирования следующих туров.
REST_WEIGHT = 0.6


def _squad_ids(squad_state):
    return {p["fpl_id"] for p in (squad_state.get("players") or [])}


def candidates_for_gameweek(squad_state, per_gw, target_gw, out_id,
                            horizon_end=None, limit=5, same_position=True):
    """Кандидаты на замену под конкретный тур.

    same_position=False ослабляет правило «менять только позиция
    в позицию»: иногда лучший вариант на тур играет на другой позиции.
    В этом случае состав проверяется на лимиты, иначе можно предложить
    состав, который FPL не примет.

    Возвращает (список, пояснение). Каждый кандидат:
      fpl_id, web_name, team, pos,
      xp_target   — xP в провальном туре,
      xp_rest     — средний xP в остальных турах горизонта,
      score       — взвешенная оценка (провал важнее остатка),
      xp_total    — сумма за горизонт,
      cross_pos   — меняем ли позицию
    """
    if per_gw is None or per_gw.empty:
        return [], "нет данных календаря"

    mine = _squad_ids(squad_state)
    target = per_gw[per_gw["gw"] == target_gw]
    if target.empty:
        return [], f"нет матчей в GW{target_gw}"

    out_row = target[target["fpl_id"] == out_id]
    if out_row.empty:
        return [], "уходящий игрок не играет в этом туре"
    out_pos = out_row.iloc[0]["pos"]
    out_xp = float(out_row.iloc[0]["xp"] or 0.0)

    # Какие позиции допустимы на месте уходящего.
    allowed_pos = [out_pos]
    if not same_position:
        try:
            import squad as _sq
            extra = _sq.legal_positions_for(
                squad_state.get("players") or [], out_id,
                squad_state.get("rules"),
            )
            allowed_pos = sorted(set(allowed_pos) | set(extra))
        except (ImportError, AttributeError, KeyError, TypeError):
            allowed_pos = [out_pos]

    pool = target[
        (target["pos"].isin(allowed_pos)) & (~target["fpl_id"].isin(mine))
    ]
    if pool.empty:
        return [], (f"нет доступных игроков на позиции "
                    f"{', '.join(allowed_pos)}")

    # Остаток горизонта: туры после провального.
    gws = sorted(per_gw["gw"].unique())
    if horizon_end:
        gws = [g for g in gws if g <= int(horizon_end)]
    rest_gws = [g for g in gws if g > target_gw]

    rest_xp = pd.Series(dtype=float)
    if rest_gws:
        rest = per_gw[
            (per_gw["gw"].isin(rest_gws))
            & (per_gw["pos"].isin(allowed_pos))
            & (~per_gw["fpl_id"].isin(mine))
        ]
        rest_xp = rest.groupby("fpl_id")["xp"].mean()

    rows = []
    for _, r in pool.iterrows():
        pid = r["fpl_id"]
        xp_t = float(r["xp"] or 0.0)
        xp_r = float(rest_xp.get(pid, 0.0)) if not rest_xp.empty else 0.0
        score = xp_t + REST_WEIGHT * xp_r
        rows.append({
            "fpl_id": pid,
            "web_name": r["web_name"],
            "team": r["team"],
            "pos": r["pos"],
            "xp_target": round(xp_t, 2),
            "xp_rest": round(xp_r, 2),
            "score": round(score, 2),
            "xp_total": round(xp_t + xp_r * len(rest_gws), 2),
            "delta_target": round(xp_t - out_xp, 2),
            "cross_pos": r["pos"] != out_pos,
        })

    rows.sort(key=lambda x: x["score"], reverse=True)
    best = rows[: int(limit)]
    if not best:
        return [], "подходящих кандидатов нет"

    note = (f"GW{target_gw}: уходящий даёт {out_xp:.2f} xP, "
            f"лучший кандидат — {best[0]['web_name']} "
            f"с {best[0]['xp_target']:.2f}. Оценка учитывает и остаток "
            f"горизонта, чтобы не перенести проблему на следующие туры.")
    if len(allowed_pos) > 1:
        note += f" Допустимые позиции на замену: {', '.join(allowed_pos)}."
    return best, note


def plan_for_slumps(slumps, squad_state, per_gw, horizon_end=None,
                    limit=3):
    """Замена под каждый провал календаря.

    Работает только с сериями, которые стоит закрывать: переждать
    дешевле, чем менять, поэтому «переждать» пропускается.
    """
    if not slumps:
        return [], "провалов, требующих замены, нет"

    plans = []
    for s in slumps:
        if s.get("verdict") != "менять":
            continue
        cands, note = candidates_for_gameweek(
            squad_state, per_gw, s["start_gw"], s["fpl_id"],
            horizon_end=horizon_end, limit=limit,
        )
        plans.append({
            "slump": s,
            "candidates": cands,
            "note": note,
        })

    if not plans:
        return [], ("Все провалы помечены как «переждать»: потеря "
                    "меньше штрафа за трансфер, менять невыгодно")
    return plans, f"Замены под {len(plans)} провалов"


def best_replacement_for_week(squad_state, per_gw, target_gw, limit=5,
                              config=None):
    """Лучшие кандидаты на тур независимо от того, кого менять.

    Нужно, когда провал общий для команды, а не одного игрока:
    вопрос не «кого продать», а «кем усилить именно этот тур».
    Личные запреты (exclude_buy) соблюдаются и здесь.
    """
    if per_gw is None or per_gw.empty:
        return [], "нет данных календаря"
    mine = _squad_ids(squad_state)
    target = per_gw[(per_gw["gw"] == target_gw) & (~per_gw["fpl_id"].isin(mine))]
    if target.empty:
        return [], f"нет доступных игроков в GW{target_gw}"

    # Названия клубов нужны для проверки личных запретов по имени.
    team_names = {}
    for _, r in target.iterrows():
        team_names[r["fpl_id"]] = r.get("team")

    banned = set()
    if config is not None:
        try:
            import personal_config
            excludes = personal_config.load_config() if config is True else config
            for _, r in target.iterrows():
                if personal_config.is_excluded(r["web_name"], excludes):
                    banned.add(r["fpl_id"])
        except (ImportError, AttributeError, ValueError):
            banned = set()

    pool = target[~target["fpl_id"].isin(banned)]
    rows = pool.nlargest(int(limit), "xp")
    out = []
    for _, r in rows.iterrows():
        out.append({
            "fpl_id": r["fpl_id"],
            "web_name": r["web_name"],
            "team": r["team"],
            "pos": r["pos"],
            "xp_target": round(float(r["xp"] or 0.0), 2),
            "opp": r.get("opp"),
            "is_home": bool(r.get("is_home")),
        })
    note = (f"GW{target_gw}: лучшие доступные игроки на тур "
            f"({len(out)} вариантов)")
    if banned:
        note += f", скрыто по личным запретам: {len(banned)}"
    return out, note
