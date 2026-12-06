"""Слабые места моей команды на горизонте планирования.

Задача модуля — не сказать «купи лучшего», а показать, ГДЕ состав теряет
очки: кто проваливается по календарю, у кого нет минут, у кого риск травмы,
кто не оправдывает цену. Рекомендации по покупкам строятся отдельно и
учитывают запреты из конфига.
"""
from __future__ import annotations

import pandas as pd


# Порог, ниже которого игрок считается проваливающимся по календарю.
WEAK_FIXTURE_RATIO = 0.85   # xP тура < 85% среднего по игроку
RISK_START_PROB = 0.70      # ниже этого — вопрос о выходе в основе
RISK_CHANCE = 75            # chance_of_playing_next_round, %

SEVERITY_ORDER = {"критично": 0, "важно": 1, "внимание": 2}


def _severity(rank, total):
    """Грубая шкала: насколько игрок отстаёт от остальных в составе."""
    if rank >= 0.75:
        return "критично"
    if rank >= 0.45:
        return "важно"
    return "внимание"


def diagnose(squad, horizon_summary, per_gw, min_row=None):
    """Ищет слабые места.

    squad    — результат squad.build_squad
    horizon_summary — xP на горизонт по всем игрокам
    per_gw   — xP по турам (для поиска провалов по календарю)
    Возвращает список находок: dict с полями
      kind, severity, player, team, pos, price, detail, numbers
    """
    if squad.get("error"):
        return []

    findings = []
    hz = horizon_summary.set_index("fpl_id") if not horizon_summary.empty else None

    # Ранжируем игроков команды по xP на горизонт, чтобы понять, кто тянет
    # состав вниз относительно остальных.
    squad_ids = [p["fpl_id"] for p in squad["players"]]
    if hz is not None:
        my = hz.loc[[i for i in squad_ids if i in hz.index]]
        order = my["xp_horizon"].rank(ascending=True)
        n = len(my)
    else:
        my, order, n = None, None, 0

    for p in squad["players"]:
        pid = p["fpl_id"]
        name = p["web_name"]
        base = {
            "player": name, "team": p["team_short"] or p["team"],
            "pos": p["pos"], "price": p["price"], "fpl_id": pid,
        }

        # 1. Травма или низкая вероятность выхода.
        status = (p.get("status") or "a").lower()
        chance = p.get("chance")
        if status != "a" or (chance is not None and chance < 100):
            sev = "критично" if status in ("i", "s", "u") else "внимание"
            if status == "d":
                sev = "важно" if (chance or 0) < RISK_CHANCE else "внимание"
            findings.append({
                **base, "kind": "травма/риск", "severity": sev,
                "detail": (p.get("news") or f"статус {status}, "
                           f"вероятность выхода {chance}%"),
                "numbers": {"status": status, "chance": chance},
            })

        # 2. Нет минут: игрок есть в составе, но почти не выходит.
        p_start = p.get("p_start")
        if p_start is not None and not pd.isna(p_start) and p_start < RISK_START_PROB:
            findings.append({
                **base, "kind": "нет минут", "severity": "критично",
                "detail": (f"вероятность выхода в основе {p_start:.0%}, "
                           f"ожидаемые минуты {(p.get('minutes_sq') or 0):.0f}"),
                "numbers": {"p_start": p_start, "minutes": p.get("minutes_sq")},
            })

        if hz is None or pid not in hz.index:
            continue
        row = hz.loc[pid]
        xp_h = row.get("xp_horizon")

        # 3. Слабый горизонт относительно состава.
        if order is not None and n >= 5:
            pct = (order.loc[pid] - 1) / max(1, n - 1)
            if pct <= 0.30:
                findings.append({
                    **base, "kind": "слабый горизонт",
                    "severity": _severity(1 - pct, 1),
                    "detail": (f"xP на горизонт {xp_h:.1f} — "
                               f"нижние {int((1 - pct) * 100)}% состава"),
                    "numbers": {"xp_horizon": xp_h, "pctile": pct},
                })

        # 4. Провалы по календарю внутри горизонта.
        pg = per_gw[per_gw["fpl_id"] == pid] if not per_gw.empty else None
        if pg is not None and not pg.empty:
            vals = pg[pg["xp"] > 0]["xp"]
            if len(vals) >= 2:
                mean = vals.mean()
                weak = pg[(pg["xp"] > 0) & (pg["xp"] < mean * WEAK_FIXTURE_RATIO)]
                blanks = pg[pg.get("blank") == True]  # noqa: E712
                for _, w in weak.iterrows():
                    findings.append({
                        **base, "kind": "провал по календарю",
                        "severity": "внимание",
                        "detail": (f"GW{int(w['gw'])} против {w['opp']} — "
                                   f"{w['xp']:.2f} xP против среднего {mean:.2f}"),
                        "numbers": {"gw": int(w["gw"]), "xp": w["xp"],
                                    "mean": mean},
                    })
                for _, b in blanks.iterrows():
                    findings.append({
                        **base, "kind": "пропуск тура", "severity": "важно",
                        "detail": f"GW{int(b['gw'])} — матча нет, очков не будет",
                        "numbers": {"gw": int(b["gw"])},
                    })

        # 5. Цена не оправдывается xP.
        price = p["price"] or 0
        if price >= 7.0 and xp_h is not None:
            per_m = xp_h / price if price else 0
            if per_m < 2.2:
                findings.append({
                    **base, "kind": "дорого за очки", "severity": "важно",
                    "detail": (f"{price:.1f}m при {xp_h:.1f} xP на горизонт — "
                               f"{per_m:.2f} xP за миллион"),
                    "numbers": {"price": price, "xp_horizon": xp_h,
                                "per_million": per_m},
                })

    return findings


def summarise(findings):
    """Сводка по игрокам: у кого сколько проблем и насколько серьёзных."""
    if not findings:
        return pd.DataFrame()
    df = pd.DataFrame(findings)
    weight = {"критично": 3, "важно": 2, "внимание": 1}
    df["вес"] = df["severity"].map(weight).fillna(0)
    agg = (df.groupby(["player", "team", "pos", "price"], as_index=False)
             .agg(проблем=("kind", "count"),
                  вес=("вес", "sum"),
                  худшее=("severity", lambda s: min(s, key=lambda x: SEVERITY_ORDER.get(x, 9))),
                  причины=("kind", lambda s: ", ".join(sorted(set(s))))))
    return agg.sort_values(["вес", "проблем"], ascending=False)
