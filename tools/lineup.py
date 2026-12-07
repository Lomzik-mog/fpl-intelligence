"""Кто из 15 игроков выйдет в основе и как замена меняет её очки.

Зачем это нужно. Прирост от трансфера нельзя считать как «xP нового
минус xP уходящего»: купленный игрок может оказаться на скамейке и
принести ноль. В составе уже есть запасные с высоким xP (Groß 4.47,
N.Jackson 4.25 при 11 местах в основе), поэтому вопрос «кто выйдет»
решает больше, чем вопрос «кого купить».

Правила основы FPL:
  * ровно 11 игроков;
  * хотя бы 1 вратарь;
  * от 3 до 5 защитников;
  * от 2 до 5 полузащитников;
  * от 1 до 3 форвардов.

Оптимальный выбор — задача о рюкзаке с ограничениями на число игроков
по позициям. Перебирать все сочетания 15 по 11 не нужно: позиций всего
четыре, поэтому перебираем раскладки (вратари, защитники, полузащитники,
форварды) с суммой 11 — их около двух десятков, а внутри каждой берём
просто лучших по xP.
"""
from __future__ import annotations

# Допустимое число игроков каждой позиции в основе.
FORMATION_MIN = {"GKP": 1, "DEF": 3, "MID": 2, "FWD": 1}
FORMATION_MAX = {"GKP": 1, "DEF": 5, "MID": 5, "FWD": 3}
SQUAD_PLAY = 11


def _valid_formations():
    """Все раскладки основы, допустимые правилами."""
    out = []
    for gkp in range(FORMATION_MIN["GKP"], FORMATION_MAX["GKP"] + 1):
        for dfd in range(FORMATION_MIN["DEF"], FORMATION_MAX["DEF"] + 1):
            for mid in range(FORMATION_MIN["MID"], FORMATION_MAX["MID"] + 1):
                fwd = SQUAD_PLAY - gkp - dfd - mid
                if fwd < FORMATION_MIN["FWD"] or fwd > FORMATION_MAX["FWD"]:
                    continue
                out.append({"GKP": gkp, "DEF": dfd, "MID": mid, "FWD": fwd})
    return out


FORMATIONS = _valid_formations()


def pick_starting_xi(players):
    """Выбрать 11 лучших с учётом правил формации.

    players — список dict с полями pos и xp.
    Возвращает (основа, запас, xp_основы, формация).
    """
    if not players:
        return [], [], 0.0, None

    by_pos = {}
    for p in players:
        by_pos.setdefault(p["pos"], []).append(p)
    for pos in by_pos:
        by_pos[pos].sort(key=lambda x: x["xp"], reverse=True)

    best = None
    for form in FORMATIONS:
        ok = True
        chosen = []
        for pos, need in form.items():
            pool = by_pos.get(pos, [])
            if len(pool) < need:
                ok = False
                break
            chosen.extend(pool[:need])
        if not ok or len(chosen) != SQUAD_PLAY:
            continue
        total = sum(p["xp"] for p in chosen)
        if best is None or total > best["total"]:
            best = {"total": total, "players": chosen, "formation": form}

    if best is None:
        # Состав неполный: отдаём всё, что есть, без формации.
        return list(players), [], sum(p["xp"] for p in players), None

    chosen_ids = {p["fpl_id"] for p in best["players"]}
    bench = [p for p in players if p["fpl_id"] not in chosen_ids]
    return best["players"], bench, best["total"], best["formation"]


def captaincy_gain(players, multipliers=None):
    """Сколько очков основа даёт с учётом капитана.

    Капитан удваивает свой xP. Если множители переданы (это раскладка
    из FPL: 2 — капитан, 1 — основа, 0 — запас), считаем по ним.
    Иначе капитаном берём лучшего по xP: план капитана выбирается
    отдельно, здесь нужна только оценка основы.

    Важно: множитель 2 означает «игрок в основе И он капитан», поэтому
    его вклад — двойной xP, а не просто xP.
    """
    if not players:
        return 0.0
    if multipliers:
        return sum(p["xp"] * multipliers.get(p["fpl_id"], 0)
                   for p in players)
    best = max(players, key=lambda p: p["xp"])
    return sum(p["xp"] for p in players) + best["xp"]


def xi_value(players):
    """Максимально возможные очки основы: сумма + лучший игрок как капитан."""
    xi, bench, total, form = pick_starting_xi(players)
    return captaincy_gain(xi), xi, bench, form


def compare_to_current(players, multipliers):
    """Сравнить текущую расстановку с оптимальной.

    multipliers — как сейчас расставлены игроки: 2 капитан, 1 основа,
    0 запас. Возвращает dict:
      current_total  — очки текущей основы (с капитаном),
      best_total     — очки оптимальной основы (с капитаном),
      gain           — сколько теряется на расстановке,
      bench_up       — кого стоит поднять в основу,
      xi_down        — кого стоит опустить,
      formation      — оптимальная формация.
    """
    if not players:
        return None

    current_xi = [p for p in players if (multipliers or {}).get(p["fpl_id"], 0) > 0]
    current_total = captaincy_gain(current_xi, multipliers)
    best_xi, best_bench, best_sum, form = pick_starting_xi(players)
    best_total = captaincy_gain(best_xi)

    current_ids = {p["fpl_id"] for p in current_xi}
    best_ids = {p["fpl_id"] for p in best_xi}

    bench_up = sorted(
        [p for p in best_xi if p["fpl_id"] not in current_ids],
        key=lambda x: -x["xp"],
    )
    xi_down = sorted(
        [p for p in players if p["fpl_id"] in current_ids
         and p["fpl_id"] not in best_ids],
        key=lambda x: x["xp"],
    )

    # Пары «поднять / опустить» сопоставляем по позиции: менять вратаря
    # на защитника нельзя, и показывать такую пару — вводить в заблуждение.
    swaps = _pair_swaps(bench_up, xi_down)

    return {
        "current_total": round(current_total, 2),
        "best_total": round(best_total, 2),
        "gain": round(best_total - current_total, 2),
        "bench_up": bench_up,
        "xi_down": xi_down,
        "swaps": swaps,
        "formation": form,
        "current_xi": current_xi,
        "best_xi": best_xi,
    }


def _pair_swaps(ups, downs):
    """Сопоставить поднимаемых и опускаемых так, чтобы позиция совпадала.

    Если в основе не хватает защитника, а на скамейке сидит защитник —
    их и надо поменять местами. Пары по позиции читаются как действие;
    пары «наугад» заставляют пользователя самого разбираться, кто чей.
    Остаток без пары возвращается отдельными списками.
    """
    pending = list(downs)
    pairs = []
    used = set()
    for up in ups:
        match = None
        for down in pending:
            if down["pos"] == up["pos"] and down["fpl_id"] not in used:
                match = down
                break
        if match is None:
            continue
        used.add(match["fpl_id"])
        pairs.append({"up": up, "down": match})
    left_up = [u for u in ups if u["fpl_id"] not in {p["up"]["fpl_id"] for p in pairs}]
    left_down = [d for d in downs if d["fpl_id"] not in used]
    return {"pairs": pairs, "left_up": left_up, "left_down": left_down}
