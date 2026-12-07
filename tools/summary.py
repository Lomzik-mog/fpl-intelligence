"""Сводка по составу: что делать в первую очередь.

Зачем отдельный модуль. Всё, что нужно знать, уже считается — расстановка,
слабые места, замены, капитан, календарь. Но каждый ответ живёт в своём
блоке вкладки «План», и чтобы собрать из них решение, приходится читать
девять разделов подряд. Сводка берёт те же числа и выкладывает их
по порядку важности: сначала то, что не стоит ничего, потом то, что
стоит трансфер, потом общий фон.

Порядок не случаен и отражает реальную цену действия:
  1. расстановка — бесплатно, только переставить до дедлайна;
  2. замены в пределах свободных трансферов — бесплатно;
  3. замены за штраф — только если прирост перекрывает −4;
  4. капитан — уже входит в очки основы, отдельного действия не требует;
  5. календарь — фон и повод планировать заранее.

Модуль ничего не рисует и не зависит от Streamlit: его можно вызвать из
тестов и из любого места, где нужны те же выводы.
"""
from __future__ import annotations

# Насколько пункт важен для итоговой сводки.
SEVERITY_ORDER = {"критично": 0, "важно": 1, "внимание": 2}

# Если прирост за тур меньше этого, замена не стоит упоминания в сводке:
# разница в сотые доли очка тонет в ошибке прогноза.
MIN_GAIN_TO_REPORT = 0.05


def _empty(reason):
    return {"items": [], "headline": reason, "has_action": False}


def build_summary(
    squad_state,
    horizon_summary,
    per_gw,
    findings=None,
    plan=None,
    captain_plan=None,
    slumps=None,
    horizon_gws=5,
):
    """Собрать сводку по составу.

    Все аргументы, кроме первых трёх, необязательны: если чего-то нет,
    сводка просто не покажет этот пункт вместо того, чтобы упасть или
    выдумать значение.

    Возвращает dict:
      items    — список пунктов по важности, каждый:
                   kind      — машинный тип пункта,
                   severity  — "действие" / "внимание" / "фон",
                   title     — короткий заголовок,
                   detail    — пояснение одной строкой,
                   value     — число для акцента (может быть None)
      headline — одна строка-итог для самого верха,
      has_action — есть ли что-то, что стоит сделать до дедлайна.
    """
    try:
        import lineup as _lineup
    except ImportError:  # импорт из пакета tools
        from . import lineup as _lineup

    if squad_state.get("error"):
        return _empty("Состав не загружен — сводку собрать нельзя.")
    if per_gw is None or per_gw.empty:
        return _empty("Нет данных прогноза — сводку собрать нельзя.")

    players = squad_state.get("players") or []
    if not players:
        return _empty("В составе нет игроков — сводку собрать нельзя.")

    items = []
    horizon = max(1, int(horizon_gws or 5))

    # --- 1. Расстановка ---
    lineup_item = _lineup_item(players, per_gw, _lineup, horizon)
    if lineup_item:
        items.append(lineup_item)

    # --- 2. Замены ---
    items.extend(_transfer_items(plan))

    # --- 3. Капитан ---
    cap_item = _captain_item(captain_plan)
    if cap_item:
        items.append(cap_item)

    # --- 4. Календарь ---
    slump_item = _slump_item(slumps)
    if slump_item:
        items.append(slump_item)

    actions = [i for i in items if i["severity"] == "действие"]
    return {
        "items": items,
        "headline": _headline(actions, items),
        "has_action": bool(actions),
    }


def _lineup_item(players, per_gw, lineup, horizon):
    """Потери на расстановке — единственное действие, которое бесплатно."""
    mult = {p["fpl_id"]: (p.get("multiplier") or 0) for p in players}

    total = 0.0
    first = None
    for gw in sorted(per_gw["gw"].unique()):
        xp_now = per_gw[per_gw["gw"] == gw].set_index("fpl_id")["xp"]
        roster = [
            {
                "fpl_id": p["fpl_id"],
                "pos": p["pos"],
                "xp": float(xp_now.get(p["fpl_id"], 0.0)),
            }
            for p in players
        ]
        res = lineup.compare_to_current(roster, mult)
        if not res:
            continue
        if first is None:
            first = res
        total += res["gain"]

    if first is None or first["gain"] <= 0.01:
        return None

    up = first["swaps"]["pairs"]
    detail = ""
    if up:
        pair = up[0]
        detail = (
            f"Например: {pair['up'].get('web_name') or _name_of(players, pair['up']['fpl_id'])} "
            f"вместо {pair['down'].get('web_name') or _name_of(players, pair['down']['fpl_id'])}"
        )

    gw_now = int(per_gw["gw"].min())
    return {
        "kind": "lineup",
        "severity": "действие",
        "title": "Расстановка основы",
        "detail": detail or f"Формация {_formation(first['formation'])}",
        "value": round(first["gain"], 2),
        "horizon_value": round(total, 2),
        "gw": gw_now,
        "horizon": horizon,
    }


def _name_of(players, fpl_id):
    for p in players:
        if p["fpl_id"] == fpl_id:
            return p.get("web_name") or str(fpl_id)
    return str(fpl_id)


def _formation(form):
    if not form:
        return "—"
    return f"{form['DEF']}-{form['MID']}-{form['FWD']}"


def _transfer_items(plan):
    """Замены: сначала бесплатные, потом те, что окупают штраф."""
    if not plan:
        return []

    out = []
    for entry in plan:
        variants = entry.get("variants") or []
        if not variants:
            continue
        best = variants[0]
        finding = entry.get("finding") or {}
        gain = entry.get("delta_per_gw") or 0.0
        if abs(gain) < MIN_GAIN_TO_REPORT:
            continue

        if entry.get("within_fts"):
            severity = "действие"
            note = "свободный трансфер"
        elif entry.get("worth_hit"):
            severity = "действие"
            note = f"окупает −{entry.get('hit_cost', 4)}"
        else:
            severity = "внимание"
            note = "не окупает штраф"

        # Прирост через основу — главный честный показатель: он учитывает,
        # что купленный может сесть в запас. Отрицательный прирост означает,
        # что замена делает состав слабее, и это нельзя подавать как вариант.
        xi_gain = entry.get("xi_gain")
        if xi_gain is not None:
            note += f" · через основу {xi_gain:+.2f}"
            if xi_gain <= 0.01:
                severity = "внимание"
                note += " (состав слабее)"

        out.append({
            "kind": "transfer",
            "severity": severity,
            "title": f"{finding.get('player', '?')} → {best.get('web_name', '?')}",
            "detail": f"{finding.get('kind', '')} · {note}",
            "value": round(gain, 2),
            "xi_gain": xi_gain,
            "hit_cost": entry.get("hit_cost", 0),
            "priority": entry.get("priority"),
        })
    return out


def _captain_item(captain_plan):
    """Капитан ближайшего тура. Это не действие — он уже в очках основы."""
    # build_captain_plan возвращает (список туров, пояснение).
    rows = captain_plan
    if isinstance(captain_plan, tuple):
        rows = captain_plan[0] if captain_plan else None
    if not rows:
        return None

    first = rows[0]
    confidence = first.get("confidence") or ""
    detail_parts = []
    if first.get("reason"):
        detail_parts.append(first["reason"])
    if confidence:
        detail_parts.append(confidence)
    if first.get("gap") is not None:
        detail_parts.append(f"отрыв {first['gap']:.2f}")

    return {
        "kind": "captain",
        "severity": "внимание" if confidence == "рискованно" else "фон",
        "title": f"Капитан GW{first.get('gw')}: {first.get('captain')}",
        "detail": " · ".join(detail_parts) or "—",
        "value": first.get("captain_xp"),
        "gw": first.get("gw"),
    }


def _slump_item(slumps):
    """Самый длинный провал календаря — фон для планирования."""
    if not slumps:
        return None
    worst = max(slumps, key=lambda s: s.get("lost") or 0)
    return {
        "kind": "slump",
        "severity": "внимание" if (worst.get("lost") or 0) >= 3.0 else "фон",
        "title": (
            f"Провал календаря: {worst.get('player')} "
            f"GW{worst.get('start_gw')}–{worst.get('end_gw')}"
        ),
        # Сама величина потери уже стоит отдельной колонкой, здесь только
        # то, что из неё следует по срокам.
        "detail": f"решать до GW{worst.get('sell_before_gw')}",
        "value": worst.get("lost"),
    }


def _headline(actions, items):
    """Одна строка — итог для самого верха дашборда."""
    if not actions:
        if items:
            return "Срочных действий нет: состав и расстановка в порядке."
        return "Явных слабых мест не найдено."

    lineup = next((i for i in actions if i["kind"] == "lineup"), None)
    if lineup:
        return (
            f"Сначала переставь основу: это даёт "
            f"+{lineup['value']:.2f} очка уже в GW{lineup['gw']} "
            f"и ничего не стоит."
        )

    first = actions[0]
    return f"Первое действие: {first['title']}."
