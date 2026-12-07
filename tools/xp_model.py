"""xP v2: ожидаемые очки игрока на тур.
Входы: минуты/старты = Sideline Quant (PRIMARY), атак. ставки = MarkStats per-90,
CS = Пуассон из командных xG/xGA (11v11), сейвы/карточки = bootstrap FPL.
Допущения (явные):
 A1: xG/xGA игроков MarkStats — ставки за 90 минут.
 A2: в DGW минуты SQ делятся поровну между матчами тура.
 A3: home/away-факторы 1.10/0.95 (константы, валидируются бэктестом).
 A4: сейвы и карточки — сезонные per-90 из bootstrap.
 A5: порядок пенальтистов не учитывается (нет данных).
 A6: без MarkStats — per-90 xG/xA из bootstrap FPL, сжатие к позиционному
     априору с весом минуты/(минуты+450); источник помечается rate_source.
"""
from __future__ import annotations
import argparse, json, math, sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import minutes_source as msrc
import teams

GOAL_PTS = {"GKP": 6, "DEF": 6, "MID": 5, "FWD": 4}
CS_PTS = {"GKP": 4, "DEF": 4, "MID": 1, "FWD": 0}
ASSIST_PTS = 3
# Калибровка 01.12.2026 по 120 сыгранным матчам: MLE h/a=1.2802, но бутстрэп 95% ДИ
# 1.0240..1.5807 накрывает текущее 1.1579; подгонка ухудшает гостевые сухари
# (-0.0235 -> -0.0414). Решение: константы сохранены, пересмотр после 20+ туров.
#
# Повторная проверка 07.12.2026 на 140 матчах:
#   xG дома 1.559±0.073, в гостях 1.220±0.055, отношение 1.278±0.083,
#   95% ДИ [1.116, 1.440]. Текущее 1.158 лежит внутри интервала, то есть
#   не опровергнуто, но смещено к нижней границе. Преимущество дома
#   значимо (t=3.72), однако на прогноз влияет слабо: сдвиг к 1.239
#   меняет средний |ΔxP| на 0.010 и максимум на 0.119 за 5 туров,
#   а сумма по составу — меньше чем на 1 очко из 283.
#   Вывод: менять константы ради точности смысла нет; вернуться, когда
#   накопится 20+ туров и ДИ сузится.
HOME_ADV, AWAY_ADV = 1.10, 0.95
POS_BY_TYPE = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
FALLBACK_PRIOR_MIN = 450.0
POS_PRIOR_XG90 = {"GKP": 0.00, "DEF": 0.06, "MID": 0.14, "FWD": 0.35}
# Калибровка 07.12.2026 по 245 игрокам с менее 450 минут (у них нет своей
# истории, поэтому берётся позиционный приор). Фактические ассисты на 90
# минут против приоров:
#   DEF 0.029 при приоре 0.080 — расхождение значимо (z=-3.01)
#   MID 0.132 при приоре 0.140 — не значимо (z=-0.29)
#   FWD 0.152 при приоре 0.120 — не значимо (z=+0.59)
# Приор защитников завышал ассисты: при полном матче это +0.105 очка,
# что для игрока без истории заметно. Опущено до 0.045 — с запасом к
# фактическим 0.029, чтобы не перелететь в обратную сторону.
# MID и FWD оставлены: данных мало (174 и 53 девяностоминутки),
# разница не значима, подгонка была бы подгонкой под шум.
POS_PRIOR_XA90 = {"GKP": 0.01, "DEF": 0.045, "MID": 0.14, "FWD": 0.12}


def team_alias(ms_name):
    """Привести название клуба MarkStats к каноническому виду.

    Делегирует в tools/teams.py — единую карту алиасов для всех источников.
    Возвращает канонический ключ (нормализованное имя), поэтому все
    словари, которые с ним сравниваются, тоже должны быть построены по
    каноническим ключам.
    """
    return teams.canonical(ms_name)


def lam_pair(home_xg, home_xga, away_xg, away_xga, league_avg, h=HOME_ADV, a=AWAY_ADV):
    """Ожидаемые голы хозяев и гостей."""
    return (h * home_xg * away_xga / league_avg, a * away_xg * home_xga / league_avg)


def build_team_rates(matches):
    """Средние xG/xGA на матч по клубам из списка матчей MarkStats.

    Ключ — каноническое имя клуба. Матчи с неполными xG пропускаются.
    """
    agg = {}
    for match in matches:
        try:
            home = teams.canonical(match["homeTeam"])
            away = teams.canonical(match["awayTeam"])
            home_xg = float(match["homeXG"])
            away_xg = float(match["awayXG"])
        except (KeyError, TypeError, ValueError):
            continue
        if home_xg != home_xg or away_xg != away_xg:  # NaN
            continue
        for club, xg, xga in ((home, home_xg, away_xg), (away, away_xg, home_xg)):
            slot = agg.setdefault(club, {"xg": 0.0, "xga": 0.0, "n": 0})
            slot["xg"] += xg
            slot["xga"] += xga
            slot["n"] += 1
    return {
        club: (vals["xg"] / vals["n"], vals["xga"] / vals["n"], vals["n"])
        for club, vals in agg.items()
        if vals["n"] > 0
    }


def rates_as_of(matches, as_of_utc):
    """Клубные средние только по матчам, начавшимся раньше as_of_utc.

    Закрывает look-ahead: без среза в lambda попадают матчи, которых на
    момент прогноза ещё не было (в MarkStats это сезонное среднее,
    включая незавершённые туры).
    """
    cutoff = str(as_of_utc)[:19]
    played = [m for m in matches if str(m.get("startTime", ""))[:19] < cutoff]
    return build_team_rates(played), len(played)


def p_clean_sheet(lam_opp):
    return math.exp(-lam_opp) if lam_opp is not None else None


def p_clean_sheet_multi(p_list):
    """Вероятность сухаря хотя бы в одном матче тура (DGW).

    ИСПРАВЛЕНО 06.12.2026: раньше для DGW вероятности складывались
    (p1 + p2), что давало вероятность > 1 при малом лямбда. Сухарь в
    каждом матче — независимое событие, поэтому правильная формула
    1 - ПРОИЗВЕДЕНИЕ(1 - p_i). Для одного матча возвращает p1.
    """
    probs = [p for p in p_list if p is not None]
    if not probs:
        return None
    miss_all = 1.0
    for p in probs:
        miss_all *= (1.0 - p)
    return 1.0 - miss_all


def e_floor_poisson(lam, k):
    """E[floor(G/k)] for G ~ Poisson(lam): FPL awards points per FULL threshold."""
    if lam is None or lam <= 0 or k < 1:
        return 0.0
    p = math.exp(-lam)
    cdf = p
    pn = p
    total = 0.0
    n = 0
    limit = int(lam + 40 * math.sqrt(lam + 1) + 60)
    while n < limit:
        n += 1
        if n % k == 0:
            total += max(0.0, 1.0 - cdf)
        pn = pn * lam / n
        cdf += pn
        if cdf >= 1.0 - 1e-16 and n > lam:
            break
    return total


def appearance_points(p_start, p60, p_cameo=None):
    """Ожидаемые очки за выход на поле.

    Правило FPL: 1 очко за любой выход на поле, +1 сверху за 60+ минут.

    ИСПРАВЛЕНО 06.12.2026. Прежняя формула
        max(0, p_start - p60) + 2 * p60
    учитывала только старты, но полностью игнорировала выход на замену.
    Разбор фида Sideline Quant показал, что `p_start` — вероятность
    именно старта, а выход со скамейки живёт в отдельном поле `p_cameo`,
    которое у резервистов доходит до 0.53. Например игрок с
    p_start=0.106, p_cameo=0.532 получал 0.185 ожидаемых очков за выход
    вместо реальных ~0.74 — почти в 4 раза меньше. По всей лиге это
    давало недобор ~82 очка за тур (426 против 508 у SQ).

    Теперь:
        E[app] = 1 * P(выход) + 1 * P(60+)
        P(выход) = p_start + p_cameo  (взаимоисключающие состояния)

    При p_cameo=None поведение совпадает с прежним (совместимость),
    но вызывающий код должен передавать p_cameo, если он доступен.
    """
    if p_start is None:
        return None
    p_start = max(0.0, min(1.0, p_start))
    p60 = max(0.0, min(p_start, p60 or 0.0))
    cameo = max(0.0, min(1.0 - p_start, p_cameo or 0.0))
    p_appeared = p_start + cameo
    return p_appeared + p60


def per90(total, minutes):
    if total is None or not minutes:
        return None
    return total / (minutes / 90.0)


def load_inputs(data_dir):
    d = Path(data_dir)
    boot = json.loads((d / "latest" / "bootstrap.json").read_text(encoding="utf-8-sig"))
    elements = {e["id"]: e for e in boot["elements"]}
    team_names = {t["id"]: t["name"] for t in boot["teams"]}
    nxt = next((e["id"] for e in boot["events"] if e.get("is_next")), None)
    if nxt is None:
        nxt = next(e["id"] for e in boot["events"] if e.get("is_current")) + 1
    fixtures = [f for f in json.loads((d / "latest" / "fixtures.json").read_text(encoding="utf-8-sig"))
                if f.get("event") == nxt]
    ms_p = pd.read_csv(d / "markstats" / "pl_perf_latest.csv")
    ms_t = pd.read_csv(d / "markstats" / "team_perf_latest.csv")
    pmap_path = d / "player_map.csv"
    if not pmap_path.exists() and (d.parent / "player_map.csv").exists():
        pmap_path = d.parent / "player_map.csv"
    pmap = pd.read_csv(pmap_path, sep=";")
    pmap = pmap[pmap["status"].isin(["Matched", "Fixed"])].dropna(subset=["fpl_id"])
    pmap["fpl_id"] = pmap["fpl_id"].astype(int)
    return boot, elements, team_names, nxt, fixtures, ms_p, ms_t, pmap


def compute_xp_rows(elements, team_names, fixtures, ms_p, ms_t, pmap, mins_by_id,
                    team_rates=None):
    """Чистое ядро xP: минуты уже резолвнуты (SQ или другой источник).

    team_rates — необязательный срез клубных xG/xGA на момент прогноза
    (см. rates_as_of). Если передан, заменяет сезонные средние MarkStats,
    убирая look-ahead. Возвращает (rows, meta) с описанием источника lambda.
    """
    league_avg = float(ms_t["xG (11v11)"].mean())
    if team_rates:
        tstats = {club: (vals[0], vals[1]) for club, vals in team_rates.items()}
        lam_source = "matches_as_of_deadline"
        lam_matches = max(vals[2] for vals in team_rates.values())
    else:
        tstats = {}
        for rd in ms_t.to_dict("records"):
            tstats[team_alias(rd["Team"])] = (float(rd["xG (11v11)"]), float(rd["xGA (11v11)"]))
        lam_source = "season_to_date"
        lam_matches = None

    def _rate(v):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return None if f != f else f

    rates = {}
    for rd in ms_p.to_dict("records"):
        xg = _rate(rd.get("xG"))
        op = _rate(rd.get("Open-Play xGA")) or 0.0
        sp = _rate(rd.get("SP xGA")) or 0.0
        rates[rd["Player"]] = (xg, op + sp) if xg is not None else None

    rate_by_fpl = {int(row["fpl_id"]): rates.get(row["ms_name"]) for row in pmap.to_dict("records")}

    # tstats ключуется каноническими именами (из tools/teams), поэтому и
    # имена клубов для фикстур приводим к тому же виду.
    fx = {}
    for f in fixtures:
        h, a = f["team_h"], f["team_a"]
        fx.setdefault(h, []).append(("H", teams.canonical(team_names.get(a))))
        fx.setdefault(a, []).append(("A", teams.canonical(team_names.get(h))))

    rows = []
    for pid, el in elements.items():
        pos = POS_BY_TYPE.get(el["element_type"], "?")
        tname = teams.canonical(team_names.get(el["team"]))
        mrow = mins_by_id.get(pid)
        minutes = mrow["expected_minutes_gw"] if mrow else None
        p_start = mrow["start_prob"] if mrow else None
        p60 = mrow["start60_prob"] if mrow else None
        p_cameo = mrow.get("cameo_prob") if mrow else None
        rate = rate_by_fpl.get(pid)
        rate_source = "markstats" if rate is not None else None
        if rate is None:
            # A6: fallback из bootstrap FPL со сжатием к позиционному априору
            m_season = el.get("minutes") or 0
            fxg = _rate(el.get("expected_goals"))
            fxa = _rate(el.get("expected_assists"))
            if fxg is not None and fxa is not None:
                w = m_season / (m_season + FALLBACK_PRIOR_MIN)
                xg_raw = fxg / (m_season / 90.0) if m_season else 0.0
                xa_raw = fxa / (m_season / 90.0) if m_season else 0.0
                rate = (w * xg_raw + (1 - w) * POS_PRIOR_XG90.get(pos, 0.10),
                        w * xa_raw + (1 - w) * POS_PRIOR_XA90.get(pos, 0.10))
                rate_source = "fpl_fallback"
        xg90, xa90 = (rate or (None, None))
        saves90 = per90(el.get("saves"), el.get("minutes"))
        yc90 = per90(el.get("yellow_cards"), el.get("minutes"))
        rc90 = per90(el.get("red_cards"), el.get("minutes"))

        games = fx.get(el["team"], [])
        rec = {"fpl_id": pid, "web_name": el["web_name"], "team": tname, "pos": pos,
               "opponents": ", ".join(o for _, o in games) or "BLANK",
               "minutes_sq": minutes, "p_start": p_start, "p60": p60, "p_cameo": p_cameo,
               "xg90": xg90, "xa90": xa90, "rate_source": rate_source,
               "xp_goals": None, "xp_assists": None, "xp_cs": None,
               "xp_saves": None, "xp_conceded": None, "xp_cards": None,
               "xp_bonus": None, "xp_defcon": None,
               "xp_app": appearance_points(p_start, p60, p_cameo), "xP": None}

        if minutes is None or not games or rate is None or tname not in tstats:
            rows.append(rec)
            continue

        tg, tga = tstats[tname]
        per_fix = minutes / len(games)
        g = a_ = sv = con = 0.0
        p_cs_list = []
        for side, opp in games:
            ost = tstats.get(opp)
            if ost is None:
                continue
            og, oga = ost
            if side == "H":
                lam_team, lam_opp = lam_pair(tg, tga, og, oga, league_avg)
            else:
                lam_opp, lam_team = lam_pair(og, oga, tg, tga, league_avg)
            p_cs_list.append(p_clean_sheet(lam_opp))
            g += per_fix / 90 * xg90 * GOAL_PTS[pos]
            a_ += per_fix / 90 * xa90 * ASSIST_PTS
            if pos == "GKP":
                sv += e_floor_poisson(per_fix / 90 * (saves90 or 0.0), 3)
            if pos in ("GKP", "DEF"):
                con -= e_floor_poisson(lam_opp * per_fix / 90, 2)
        # DGW: сухарь — независимое событие в каждом матче, поэтому берём
        # вероятность хотя бы одного сухаря, а не сумму вероятностей.
        p_cs_gw = p_clean_sheet_multi(p_cs_list)
        cs = (p60 or 0) * (p_cs_gw or 0.0) * CS_PTS[pos]
        cards = -(minutes / 90) * ((yc90 or 0) + 3 * (rc90 or 0))
        bon = float((mrow or {}).get("bonus_gw") or 0.0)
        dfc = float((mrow or {}).get("defcon_gw") or 0.0)
        rec.update(xp_goals=round(g, 3), xp_assists=round(a_, 3), xp_cs=round(cs, 3),
                   xp_saves=round(sv, 3), xp_conceded=round(con, 3), xp_cards=round(cards, 3),
                   xp_bonus=round(bon, 3), xp_defcon=round(dfc, 3),
                   p_cs_avg=round(sum(p_cs_list) / len(p_cs_list), 3) if p_cs_list else None,
                   p_cs_gw=round(p_cs_gw, 4) if p_cs_gw is not None else None,
                   fixture_count=len(p_cs_list))
        rec["xP"] = round(g + a_ + cs + sv + con + cards + bon + dfc + (rec["xp_app"] or 0), 2)
        rows.append(rec)

    LAST_LAMBDA_META.clear()
    LAST_LAMBDA_META.update(lam_source=lam_source, lam_matches=lam_matches)
    return rows


# Сведения об источнике lambda последнего вызова compute_xp_rows. Список
# остаётся возвращаемым значением ради совместимости с существующими
# вызывающими; метаданные читаются отсюда.
LAST_LAMBDA_META = {}


def build_xp(data_dir):
    boot, elements, team_names, gw, fixtures, ms_p, ms_t, pmap = load_inputs(data_dir)
    found = msrc.latest_snapshot(data_dir, gw)
    if not found:
        return None, gw, "нет предматчевого снимка"
    _, snap_path, snap = found
    mtable = msrc.build_minutes_table(snap)
    mins_by_id = {r["fpl_id"]: r for r in mtable["rows"]}
    # Срез клубных средних на момент снимка: убирает look-ahead в lambda.
    # Дедлайн снимка — верхняя граница доступной информации; если его нет,
    # падаем на время генерации снимка.
    as_of = (snap.get("snapshot") or {}).get("deadline_time_utc") \
        or (snap.get("snapshot") or {}).get("generated_at_utc")
    team_rates = None
    if as_of:
        matches_path = Path(data_dir) / "markstats" / "matches_latest.json"
        if matches_path.exists():
            try:
                matches = json.loads(matches_path.read_text(encoding="utf-8-sig"))
                team_rates, n_played = rates_as_of(matches, as_of)
                if team_rates:
                    print(f"lambda: срез на {as_of} — {n_played} завершённых матчей")
            except (OSError, ValueError) as exc:
                print(f"lambda: срез недоступен ({exc}), используем сезонные средние")
    rows = compute_xp_rows(
        elements, team_names, fixtures, ms_p, ms_t, pmap, mins_by_id, team_rates
    )
    lam_meta = dict(LAST_LAMBDA_META)
    lam_meta["lam_as_of"] = as_of
    df = pd.DataFrame(rows)
    df.attrs["lambda_meta"] = lam_meta
    out = Path(data_dir) / "xp"
    out.mkdir(parents=True, exist_ok=True)
    df.sort_values("xP", ascending=False).to_csv(out / f"gw{gw:02d}.csv", index=False, encoding="utf-8-sig")
    # Пометка источника lambda рядом с CSV: бэктест должен знать, была ли
    # lambda посчитана честно на момент дедлайна или по сезонным средним
    # (последнее даёт оптимистичные метрики).
    (out / f"gw{gw:02d}.lambda.json").write_text(
        json.dumps(lam_meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return df, gw, None


def xp_map_from_sq(data_dir, target_gw, sq_rows_agg, as_of_utc=None):
    """xP для архиватора: минуты из свежих SQ-строк целевого тура.

    as_of_utc — граница доступной информации (дедлайн тура). Если передана,
    клубные средние берутся только по сыгранным к этому моменту матчам, как
    и в build_xp. Без неё используется сезонное среднее, что даёт look-ahead.
    """
    boot, elements, team_names, _nxt, _fx, ms_p, ms_t, pmap = load_inputs(data_dir)
    fixtures = [
        f for f in json.loads((Path(data_dir) / "latest" / "fixtures.json").read_text(encoding="utf-8-sig"))
        if f.get("event") == target_gw
    ]
    team_rates = None
    if as_of_utc:
        matches_path = Path(data_dir) / "markstats" / "matches_latest.json"
        if matches_path.exists():
            try:
                matches = json.loads(matches_path.read_text(encoding="utf-8-sig"))
                team_rates, _n = rates_as_of(matches, as_of_utc)
            except (OSError, ValueError):
                team_rates = None
    mins_by_id = {}
    for r in sq_rows_agg:
        pid = r.get("player_id")
        if pid is None:
            continue
        pseudo = {
            "fpl_id": int(pid),
            "sideline_quant": {
                "available": True,
                "expected_minutes_gw": r.get("sq_e_mins_gw"),
                "start_prob_mean": r.get("sq_p_start_mean"),
                "start60_prob_mean": r.get("sq_p_start60_mean"),
                "bonus_gw": r.get("sq_bonus_mean_gw"),
                "defcon_gw": r.get("sq_xp_defcon_gw"),
            },
        }
        mins_by_id[int(pid)] = msrc.resolve_minutes(pseudo)
    rows = compute_xp_rows(
        elements, team_names, fixtures, ms_p, ms_t, pmap, mins_by_id, team_rates
    )
    return {r["fpl_id"]: r for r in rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--top", type=int, default=25)
    args = ap.parse_args()
    df, gw, err = build_xp(args.data_dir)
    if err:
        print("xP не посчитан:", err)
        return
    print(f"GW{gw} · источник минут: {msrc.PRIMARY_SOURCE} · игроков: {len(df)} · xP есть у {df['xP'].notna().sum()}")
    cols = ["web_name", "team", "pos", "opponents", "minutes_sq", "p60", "xg90", "xp_goals", "xp_cs", "xP"]
    show = df.sort_values("xP", ascending=False).head(args.top)[cols].copy()
    for c in ["minutes_sq", "p60", "xg90", "xp_goals", "xp_cs"]:
        show[c] = pd.to_numeric(show[c], errors='coerce').round(2)
    print(show.to_string(index=False))


if __name__ == "__main__":
    main()
