"""Состояние моей команды: деньги, трансферы, цены продажи, лимиты.

FPL не отдаёт free transfers публичным API без авторизации, поэтому
в режиме «публичный снимок» число трансферов вычисляется по правилам игры
из истории туров: накопление +1 за тур, потолок и правило «не более 2
сохранённых при 4 и меньше».
"""
from __future__ import annotations

import json
from pathlib import Path

# Правила игры из bootstrap.game_settings. Если поле пришло — берём оттуда,
# иначе используем эти значения.
DEFAULT_RULES = {
    "squad_size": 15,
    "squad_play": 11,
    "team_limit": 3,
    "total_spend": 1000,       # в десятых: 100.0m
    "sell_on_fee": 0.5,
    "max_extra_free_transfers": 4,
}

# Минимальное и максимальное число игроков по позициям в составе из 15.
POS_MIN = {"GKP": 2, "DEF": 3, "MID": 2, "FWD": 1}
POS_MAX = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}
POS_BY_TYPE = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}


def load_rules(data_dir):
    """Правила игры из bootstrap, с откатом на значения по умолчанию."""
    path = Path(data_dir) / "latest" / "bootstrap.json"
    rules = dict(DEFAULT_RULES)
    if not path.exists():
        return rules
    boot = json.loads(path.read_text(encoding="utf-8-sig"))
    gs = boot.get("game_settings") or {}
    mapping = {
        "squad_size": "squad_squadsize",
        "squad_play": "squad_squadplay",
        "team_limit": "squad_team_limit",
        "total_spend": "squad_total_spend",
        "sell_on_fee": "transfers_sell_on_fee",
        "max_extra_free_transfers": "max_extra_free_transfers",
    }
    for key, src in mapping.items():
        if src in gs and gs[src] is not None:
            rules[key] = gs[src]
    rules["_source"] = "bootstrap.game_settings"
    return rules


def free_transfers_from_history(history_rows, rules=None):
    """Сколько бесплатных трансферов накоплено к следующему туру.

    Правило FPL: каждый тур даёт +1 FT, потолок — max_extra_free_transfers
    (обычно 4). Неиспользованные накапливаются, но не выше потолка.
    Первый тур сезона стартует с 1 FT, стартовый состав ничего не тратит.

    history_rows — список из entry/history/ (поля event, event_transfers).
    Возвращает (fts, пояснение).
    """
    rules = rules or DEFAULT_RULES
    cap = int(rules.get("max_extra_free_transfers") or 4)
    if not history_rows:
        return None, "нет истории туров — число трансферов неизвестно"

    rows = sorted(
        (r for r in history_rows if r.get("event") is not None),
        key=lambda r: int(r["event"]),
    )
    if not rows:
        return None, "в истории нет туров — число трансферов неизвестно"

    first_event = int(rows[0]["event"])
    fts = 1  # старт сезона
    for r in rows:
        ev = int(r["event"])
        used = int(r.get("event_transfers") or 0)
        if ev != first_event:
            # Каждый новый тур начисляет один трансфер, но не выше потолка.
            fts = min(cap, fts + 1)
        # Стартовый состав (первый тур истории) ничего не тратит, но если
        # история начинается не с GW1, траты всё равно учитываем.
        if ev == first_event and ev == 1:
            continue
        fts = max(0, fts - used)
    return fts, f"накоплено по истории {len(rows)} туров, потолок {cap}"


def sell_price(purchase, current, rules=None):
    """Цена продажи с учётом комиссии 50% от роста.

    FPL платит за игрока цену покупки плюс половину прироста (с округлением
    вниз до 0.1). Падение цены учитывается полностью.
    """
    rules = rules or DEFAULT_RULES
    fee = float(rules.get("sell_on_fee") or 0.5)
    if current <= purchase:
        return float(current)
    gain = current - purchase
    return round(purchase + gain * (1 - fee), 1)


def _sq_recent_starts(data):
    """Старты за последние туры из снимка Sideline Quant: {fpl_id: {...}}.

    Возвращает пустой словарь, если снимка нет — тогда решения принимаются
    только по p_start, и это честно помечается в предупреждениях.
    """
    path = Path(data) / "latest" / "sideline_quant.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    out = {}
    for row in payload.get("rows", []):
        pid = row.get("player_id")
        if pid is None:
            continue
        out[int(pid)] = {
            "starts_l4": row.get("starts_l4"),
            "l4_gws": row.get("l4_gws"),
            "mins_l4": row.get("mins_l4"),
        }
    return out


def build_squad(data_dir, xp_df, rules=None):
    """Собирает состояние команды.

    Возвращает dict:
      players   — список игроков с ценой, позицией, статусом, продажей
      bank      — банк в миллионах
      value     — стоимость состава
      fts       — бесплатные трансферы (None если неизвестно)
      ft_note   — пояснение к fts
      rules     — правила игры
      meta      — источник данных и предупреждения
    """
    data = Path(data_dir)
    picks_path = data / "latest" / "my_picks.json"
    if not picks_path.exists():
        return {"error": "нет data/latest/my_picks.json — состав не загружен"}

    picks_data = json.loads(picks_path.read_text(encoding="utf-8-sig"))
    boot = json.loads(
        (data / "latest" / "bootstrap.json").read_text(encoding="utf-8-sig")
    )
    rules = rules or load_rules(data)

    elements = {e["id"]: e for e in boot.get("elements", [])}
    team_names = {t["id"]: t["name"] for t in boot.get("teams", [])}
    short_names = {t["id"]: t["short_name"] for t in boot.get("teams", [])}
    xp_by_id = {
        int(r["fpl_id"]): r for _, r in xp_df.iterrows()
        if r.get("fpl_id") is not None
    }
    # История стартов последних туров из SQ. Нужна, чтобы отличать
    # «модель ожидает мало минут» от «игрок реально не играет»:
    # p_start — это прогноз, а starts_l4 — факт.
    sq_starts = _sq_recent_starts(data)

    warnings = []
    players = []
    for p in picks_data.get("picks", []):
        el = elements.get(p.get("element"))
        if not el:
            warnings.append(f"игрок id={p.get('element')} отсутствует в bootstrap")
            continue
        pos = POS_BY_TYPE.get(el.get("element_type"), "?")
        current = el.get("now_cost", 0) / 10
        xr = xp_by_id.get(el["id"], {})
        recent = sq_starts.get(el["id"], {})
        players.append({
            "fpl_id": el["id"],
            "web_name": el.get("web_name"),
            "team": team_names.get(el.get("team")),
            "team_short": short_names.get(el.get("team")),
            "pos": pos,
            "price": current,
            # Цену покупки FPL публично не отдаёт. Считаем её равной текущей —
            # тогда продажа идёт по текущей цене, то есть без прибыли.
            "purchase": current,
            "sell": sell_price(current, current, rules),
            "status": el.get("status"),
            "chance": el.get("chance_of_playing_next_round"),
            "news": el.get("news") or "",
            "position": p.get("position"),
            "is_captain": bool(p.get("is_captain")),
            "is_vice": bool(p.get("is_vice_captain")),
            "multiplier": p.get("multiplier"),
            "xP": xr.get("xP"),
            "minutes_sq": xr.get("minutes_sq"),
            "p_start": xr.get("p_start"),
            # Факт последних туров: сколько раз выходил в основе.
            "starts_l4": recent.get("starts_l4"),
            "l4_gws": recent.get("l4_gws"),
            "mins_l4": recent.get("mins_l4"),
        })

    eh = picks_data.get("entry_history") or {}
    bank = (eh.get("bank") or 0) / 10
    value = (eh.get("value") or 0) / 10

    # Свободные трансферы: публичный API их не отдаёт.
    hist_path = data / "latest" / "my_history.json"
    fts, ft_note = None, "публичный API не отдаёт число трансферов"
    if hist_path.exists():
        try:
            hist = json.loads(hist_path.read_text(encoding="utf-8-sig"))
            # FPL отдаёт {'current': [...], 'past': [...], 'chips': [...]}.
            # Скобки обязательны: без них тернарный оператор связывается
            # иначе, чем ожидается, и список превращается в пустой.
            if isinstance(hist, dict):
                rows = hist.get("current") or []
            elif isinstance(hist, list):
                rows = hist
            else:
                rows = []
            fts, ft_note = free_transfers_from_history(rows, rules)
        except (OSError, ValueError) as exc:
            ft_note = f"история не прочитана: {exc}"
    else:
        ft_note = ("нет data/latest/my_history.json — число трансферов "
                   "неизвестно, укажи вручную")

    picks_gw = eh.get("event")
    return {
        "players": players,
        "bank": bank,
        "value": value,
        "fts": fts,
        "ft_note": ft_note,
        "picks_gw": picks_gw,
        "rules": rules,
        "warnings": warnings,
        # Цены всех игроков и их клубы: нужны подбору замен, чтобы не
        # читать bootstrap второй раз и не разъезжаться с составом.
        "_prices": {
            eid: el.get("now_cost", 0) / 10 for eid, el in elements.items()
        },
        "_clubs": {eid: team_names.get(el.get("team")) for eid, el in elements.items()},
        "meta": {
            "picks_source": "data/latest/my_picks.json",
            "purchase_price_known": False,
            "entry_history_event": picks_gw,
        },
    }


def check_limits(players, rules=None):
    """Проверяет состав на соответствие правилам FPL.

    Возвращает список нарушений (пустой, если состав легален).
    """
    rules = rules or DEFAULT_RULES
    problems = []
    if len(players) != rules["squad_size"]:
        problems.append(
            f"в составе {len(players)} игроков вместо {rules['squad_size']}"
        )

    by_pos = {}
    by_team = {}
    for p in players:
        by_pos[p["pos"]] = by_pos.get(p["pos"], 0) + 1
        by_team[p["team"]] = by_team.get(p["team"], 0) + 1

    for pos, lo in POS_MIN.items():
        hi = POS_MAX[pos]
        n = by_pos.get(pos, 0)
        if n < lo:
            problems.append(f"{pos}: {n}, минимум {lo}")
        if n > hi:
            problems.append(f"{pos}: {n}, максимум {hi}")

    limit = rules["team_limit"]
    for club, n in by_team.items():
        if n > limit:
            problems.append(f"из {club} {n} игроков, лимит {limit}")

    return problems


def transfer_is_legal(players, out_id, in_pos, in_team, rules=None):
    """Можно ли заменить игрока на игрока другой позиции.

    Замена «позиция в позицию» легальна почти всегда, но менять
    защитника на форварда нельзя, если это выводит состав за лимиты
    (минимум 3 защитника, максимум 3 форварда). Без этой проверки
    подсказка может предложить состав, который FPL не примет.

    Возвращает (можно, причина_отказа).
    """
    rules = rules or DEFAULT_RULES
    out_p = next((p for p in players if p["fpl_id"] == out_id), None)
    if out_p is None:
        return False, "уходящего игрока нет в составе"

    after = []
    for p in players:
        if p["fpl_id"] == out_id:
            after.append({**p, "pos": in_pos, "team": in_team})
        else:
            after.append(p)

    by_pos = {}
    for p in after:
        by_pos[p["pos"]] = by_pos.get(p["pos"], 0) + 1

    for pos, lo in POS_MIN.items():
        if by_pos.get(pos, 0) < lo:
            return False, (f"после замены {pos}: {by_pos.get(pos, 0)}, "
                           f"минимум {lo}")
        hi = POS_MAX[pos]
        if by_pos.get(pos, 0) > hi:
            return False, (f"после замены {pos}: {by_pos.get(pos, 0)}, "
                           f"максимум {hi}")

    limit = rules["team_limit"]
    by_team = {}
    for p in after:
        by_team[p["team"]] = by_team.get(p["team"], 0) + 1
    for club, n in by_team.items():
        if n > limit:
            return False, f"после замены из {club} {n} игроков, лимит {limit}"

    return True, ""


def legal_positions_for(players, out_id, rules=None):
    """Какие позиции можно взять на место этого игрока.

    Нужно, чтобы ослабить правило «менять только позиция в позицию»:
    иногда лучший вариант на тур играет на другой позиции, и это
    допустимо, если состав остаётся легальным.
    """
    rules = rules or DEFAULT_RULES
    out_p = next((p for p in players if p["fpl_id"] == out_id), None)
    if out_p is None:
        return []
    allowed = []
    for pos in POS_BY_TYPE.values():
        ok, _ = transfer_is_legal(players, out_id, pos, out_p["team"], rules)
        if ok:
            allowed.append(pos)
    return allowed
