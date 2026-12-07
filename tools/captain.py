"""Выбор капитана на каждый тур горизонта.

Капитан удваивает очки игрока, поэтому вопрос не «кто лучший на горизонт»,
а «кто лучший в каждом конкретном туре». Игрок с ровными 5 xP каждый тур
и игрок с 8-2-8-2-8 дают одинаковую сумму, но капитанить их нужно по-разному.

Модуль ничего не решает за пользователя: он показывает лучшего на тур,
запас прочности и причину, по которой выбор может не сработать.
"""

import pandas as pd

# Насколько уверенно можно ставить капитана.
# Разница между первым и вторым в xP: чем больше, тем меньше риск.
CONFIDENT_GAP = 0.75
CLOSE_GAP = 0.30


def _gap_label(gap):
    if gap >= CONFIDENT_GAP:
        return "уверенно"
    if gap >= CLOSE_GAP:
        return "на грани"
    return "рискованно"


def _reason(row, alt):
    """Почему именно этот игрок — короткой фразой."""
    parts = []
    if row.get("dgw"):
        parts.append("двойной тур")
    if row.get("is_home"):
        parts.append("дома")
    else:
        parts.append("в гостях")
    opp = row.get("opp")
    if opp:
        parts.append(f"против {opp}")
    if alt is not None and alt.get("xp"):
        diff = row["xp"] - alt["xp"]
        if diff >= CLOSE_GAP:
            parts.append(f"на {diff:+.2f} xP больше второго")
    return ", ".join(parts)


# Позиции, которые капитанят редко: их очки копятся с обороны, а не с голов.
CAPTAIN_RISKY_POS = {"DEF", "GKP"}


def build_captain_plan(squad_state, per_gw, horizon=None, config=None):
    """Капитан на каждый тур из доступных игроков.

    Учитываются только полевые игроки в составе: вратаря капитаном
    не ставят, а запасные не приносят очков вообще.

    Возвращает (план, пояснение):
      план — список dict по турам:
        gw, captain, captain_xp, vice, vice_xp, gap, confidence, reason,
        alternatives — до трёх лучших вариантов тура
    """
    players = squad_state.get("players") or []
    if not players or per_gw is None or per_gw.empty:
        return [], "нет данных для выбора капитана"

    mine = {p["fpl_id"]: p for p in players}
    df = per_gw[per_gw["fpl_id"].isin(mine)].copy()
    df = df[df["pos"] != "GKP"]  # вратаря капитаном не берём
    df = df[~df["blank"].fillna(False)]  # тур без матча не даёт очков
    if df.empty:
        return [], "у игроков состава нет матчей в горизонте"

    # Ограничение по числу туров, если задано.
    gws = sorted(df["gw"].unique())
    if horizon:
        gws = gws[: int(horizon)]

    plan = []
    for gw in gws:
        gw_df = df[df["gw"] == gw].sort_values("xp", ascending=False)
        if gw_df.empty:
            continue
        rows = gw_df.head(3).to_dict("records")
        best = rows[0]
        second = rows[1] if len(rows) > 1 else None
        gap = float(best["xp"] - second["xp"]) if second else float(best["xp"])
        # Защитник или вратарь впереди — это почти всегда артефакт прогноза:
        # их xP ровный, но потолок низкий, и удвоение мало что даёт.
        risky_pos = best.get("pos") in CAPTAIN_RISKY_POS
        # Вице-капитан нужен, чтобы подстраховать невыход основного.
        plan.append({
            "gw": int(gw),
            "captain": best["web_name"],
            "captain_id": best["fpl_id"],
            "captain_team": best.get("team"),
            "captain_pos": best.get("pos"),
            "captain_xp": round(float(best["xp"]), 2),
            "vice": second["web_name"] if second else None,
            "vice_xp": round(float(second["xp"]), 2) if second else None,
            "gap": round(gap, 2),
            "confidence": _gap_label(gap),
            "risky_position": risky_pos,
            "reason": _reason(best, second),
            "alternatives": [
                {"web_name": r["web_name"], "xp": round(float(r["xp"]), 2),
                 "pos": r.get("pos")}
                for r in rows
            ],
        })

    if not plan:
        return [], "не удалось выбрать капитана ни на один тур"

    # Пояснение: выгодно ли менять капитана от тура к туру.
    captains = [p["captain"] for p in plan]
    unique = set(captains)
    if len(unique) == 1:
        note = (f"Капитан один на все {len(plan)} туров: {captains[0]}. "
                f"Менять не нужно.")
    else:
        switches = sum(1 for a, b in zip(captains, captains[1:]) if a != b)
        note = (f"Капитан меняется {switches} раз(а) за {len(plan)} туров: "
                f"{' → '.join(captains)}.")
    risky = [p for p in plan if p["confidence"] == "рискованно"]
    if risky:
        note += (" Рискованный выбор в турах: "
                 + ", ".join(str(p["gw"]) for p in risky) + ".")
    risky_pos = [p for p in plan if p["risky_position"]]
    if risky_pos:
        note += (" В турах "
                 + ", ".join(str(p["gw"]) for p in risky_pos)
                 + " модель ставит защитника или вратаря вперёд — "
                 "проверь вручную: у них ровный xP, но низкий потолок.")
    return plan, note


def captain_summary(plan):
    """Сколько очков даёт капитан за горизонт при выборе по турам.

    Сравнение с «капитанить одного и того же» показывает цену ротации.
    """
    if not plan:
        return {}
    total = sum(p["captain_xp"] for p in plan)
    # Если бы капитан не менялся — берём лучшего по сумме за горизонт.
    by_player = {}
    for p in plan:
        for alt in p["alternatives"]:
            by_player.setdefault(alt["web_name"], []).append(alt["xp"])
    fixed_best, fixed_total = None, 0.0
    for name, vals in by_player.items():
        s = sum(vals)
        if s > fixed_total:
            fixed_best, fixed_total = name, s
    return {
        "rotating_total": round(total, 2),
        "fixed_best": fixed_best,
        "fixed_total": round(fixed_total, 2),
        "gain": round(total - fixed_total, 2),
        "gws": len(plan),
    }
