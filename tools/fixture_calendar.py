"""Календарь: где у состава провал и когда именно его менять.

Замена в неправильный тур бесполезна: если у игрока один слабый тур
посреди ровного календаря, продавать его ради этого тура невыгодно —
переждать дешевле. И наоборот, серия из двух-трёх слабых туров подряд
стоит реальных очков, и продавать нужно ДО начала серии, а не после
первого провала.

Модуль ищет такие серии и выдаёт окно замены: тур, до которого надо
успеть, номер трансфера и выгоду, которую это даёт.
"""

import pandas as pd

# Тур считается слабым, если xP ниже этого уровня в своей позиции.
# Порог относительный: у защитника 3.0 — норма, у форварда — провал.
WEAK_SHARE = 0.88      # доля от среднего по игроку за горизонт
MIN_STREAK = 2         # один слабый тур терпим, серия — нет
BLANK_IS_WEAK = True   # пустой тур — всегда провал
# Ниже этой потери серия не стоит трансфера: штраф за замену больше.
MIN_LOST = 4.0


def _squad_rows(squad_state, per_gw):
    players = squad_state.get("players") or []
    if not players or per_gw is None or per_gw.empty:
        return pd.DataFrame()
    ids = {p["fpl_id"] for p in players}
    df = per_gw[per_gw["fpl_id"].isin(ids)].copy()
    return df.sort_values(["fpl_id", "gw"])


def find_slumps(squad_state, per_gw, horizon=None, config=None):
    """Серии слабых туров у игроков состава.

    Возвращает (списки, пояснение):
      каждый элемент — dict:
        fpl_id, player, pos, team,
        start_gw, end_gw, length,
        lost   — сколько xP теряется за серию относительно нормы игрока,
        gws    — [(gw, xp, opp, is_home), ...] по турам серии,
        verdict — 'менять' или 'переждать',
        sell_before_gw — до какого тура надо успеть с заменой
    """
    df = _squad_rows(squad_state, per_gw)
    if df.empty:
        return [], "нет данных календаря по составу"

    gws_all = sorted(df["gw"].unique())
    if horizon:
        gws_all = gws_all[: int(horizon)]
    df = df[df["gw"].isin(gws_all)]

    slumps = []
    for pid, g in df.groupby("fpl_id"):
        g = g.sort_values("gw")
        xp_vals = g["xp"].fillna(0.0)
        avg = float(xp_vals.mean()) if len(xp_vals) else 0.0
        if avg <= 0:
            continue
        threshold = avg * WEAK_SHARE
        # Норма для оценки потерь — среднее по СИЛЬНЫМ турам. Иначе
        # пустые туры занижают среднее и потеря считается от занижённой
        # базы: два пустых тура из четырёх давали потерю вдвое меньше
        # реальной.
        strong = xp_vals[xp_vals >= threshold]
        norm = float(strong.mean()) if len(strong) else avg

        weak_flags = []
        for _, row in g.iterrows():
            is_blank = bool(row.get("blank"))
            if is_blank and BLANK_IS_WEAK:
                weak_flags.append((int(row["gw"]), 0.0, True, row))
            else:
                weak_flags.append(
                    (int(row["gw"]), float(row["xp"] or 0.0),
                     float(row["xp"] or 0.0) < threshold, row)
                )

        # Ищем подряд идущие слабые туры (по порядку туров, без пропусков
        # в нумерации — иначе разрыв календаря выглядел бы как серия).
        streak = []
        for i, (gw, xp, weak, row) in enumerate(weak_flags):
            prev_gw = weak_flags[i - 1][0] if i else None
            if weak and (prev_gw is None or gw == prev_gw + 1):
                streak.append((gw, xp, row))
            else:
                if len(streak) >= MIN_STREAK:
                    slumps.append(_make_slump(pid, norm, threshold, streak))
                streak = [(gw, xp, row)] if weak else []
        if len(streak) >= MIN_STREAK:
            slumps.append(_make_slump(pid, norm, threshold, streak))

    if not slumps:
        return [], ("Провалов на 2+ тура подряд нет: календарь состава ровный, "
                    "менять ради календаря некого")

    # Сначала самые дорогие серии.
    slumps.sort(key=lambda s: s["lost"], reverse=True)
    note = (f"Найдено {len(slumps)} серий слабых туров. "
            f"Менять стоит там, где потеря больше штрафа за замену.")
    return slumps, note


def _make_slump(pid, avg, threshold, streak):
    rows = [r for _, _, r in streak]
    first = rows[0]
    lost = sum(max(0.0, avg - float(r.get("xp") or 0.0)) for r in rows)
    length = len(streak)
    # Серия из одного тура не оправдывает замену; из двух — уже спорно.
    verdict = "менять" if (length >= 2 and lost > 4.0) else "переждать"
    return {
        "fpl_id": pid,
        "player": first.get("web_name"),
        "pos": first.get("pos"),
        "team": first.get("team"),
        "start_gw": int(first["gw"]),
        "end_gw": int(rows[-1]["gw"]),
        "length": length,
        "avg_xp": round(avg, 2),
        "lost": round(lost, 2),
        "verdict": verdict,
        "sell_before_gw": int(first["gw"]),
        "gws": [
            {
                "gw": int(r["gw"]),
                "xp": round(float(r.get("xp") or 0.0), 2),
                "opp": r.get("opp"),
                "is_home": bool(r.get("is_home")),
                "blank": bool(r.get("blank")),
            }
            for r in rows
        ],
    }


def weakest_gameweeks(squad_state, per_gw, horizon=None, top=3):
    """Туры, в которые состав набирает меньше всего.

    Отвечает на другой вопрос, чем find_slumps: не «кто провалится»,
    а «какой тур самый тяжёлый для команды целиком». Это подсказывает,
    когда тратить чипы и когда не ждать многого.
    """
    df = _squad_rows(squad_state, per_gw)
    if df.empty:
        return []
    gws_all = sorted(df["gw"].unique())
    if horizon:
        gws_all = gws_all[: int(horizon)]
    df = df[df["gw"].isin(gws_all)]

    total = df.groupby("gw")["xp"].sum()
    if total.empty:
        return []
    mean = float(total.mean())
    rows = []
    for gw, val in total.items():
        # Кто именно тянет тур вниз — до трёх игроков.
        g = df[df["gw"] == gw].sort_values("xp")
        worst = g.head(3)
        rows.append({
            "gw": int(gw),
            "total_xp": round(float(val), 2),
            "vs_average": round(float(val) - mean, 2),
            "hardest": [
                {"player": r["web_name"], "xp": round(float(r["xp"]), 2),
                 "opp": r.get("opp"), "is_home": bool(r.get("is_home"))}
                for _, r in worst.iterrows()
            ],
        })
    rows.sort(key=lambda r: r["total_xp"])
    return rows[: int(top)]


def calendar_grid(squad_state, per_gw, horizon=None):
    """Таблица «игрок × тур» с отметкой слабых туров.

    Нужна, чтобы слабое место было видно глазом, а не только в списке.
    """
    df = _squad_rows(squad_state, per_gw)
    if df.empty:
        return pd.DataFrame()
    gws_all = sorted(df["gw"].unique())
    if horizon:
        gws_all = gws_all[: int(horizon)]
    df = df[df["gw"].isin(gws_all)]

    if df.empty:
        return pd.DataFrame()

    piv = df.pivot_table(index="web_name", columns="gw", values="xp",
                         aggfunc="sum")
    piv = piv.reindex(columns=gws_all)
    piv["Σ"] = piv.sum(axis=1)
    piv = piv.sort_values("Σ", ascending=False)
    piv.columns = [f"GW{c}" if isinstance(c, (int,)) else c
                   for c in piv.columns]
    return piv.reset_index().rename(columns={"web_name": "Игрок"})


def slump_windows(slumps, fts=None):
    """В какие туры надо тратить трансферы.

    Если несколько игроков проваливаются в один тур, а трансферов мало,
    показываем порядок: что закрывать первым.
    """
    if not slumps:
        return [], "менять некого"
    by_gw = {}
    for s in slumps:
        if s["verdict"] != "менять":
            continue
        by_gw.setdefault(s["sell_before_gw"], []).append(s)

    windows = []
    for gw in sorted(by_gw):
        group = sorted(by_gw[gw], key=lambda s: s["lost"], reverse=True)
        windows.append({
            "gw": gw,
            "players": [s["player"] for s in group],
            "total_lost": round(sum(s["lost"] for s in group), 2),
            "count": len(group),
            "affordable": (fts is None or len(group) <= fts),
        })

    if not windows:
        return [], "серий, стоящих замены, нет — календарь можно переждать"
    total = sum(w["count"] for w in windows)
    note = f"До {total} замен по календарю в {len(windows)} турах."
    if fts is not None:
        need = sum(w["count"] for w in windows)
        if need > fts:
            note += (f" Свободных трансферов {fts} — часть придётся "
                     f"отложить или брать за -4.")
    return windows, note
