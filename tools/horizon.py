"""Горизонт планирования: xP на несколько туров вперёд.

Идея. Sideline Quant даёт минуты и вероятности только на ближайший тур.
Чтобы планировать на 5 туров, мы держим минуты и per-90 ставки текущими
(явное допущение: модель не знает будущих травм и ротаций), а меняем
только соперников — по календарю FPL, который известен на 38 туров вперёд.

Для каждого будущего тура пересчитывается lambda матча по клубным xG/xGA
на момент прогноза, из неё — вероятность сухаря и ожидаемые пропущенные.
Голы, ассисты, сейвы, карточки, бонус и defcon масштабируются минутами.

Допущения записаны в ASSUMPTIONS и выводятся в интерфейсе, чтобы их нельзя
было принять за точный прогноз.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

# Модули живут в tools/ и импортируются как из скриптов (sys.path=tools),
# так и из дашборда (from tools import ...). Оба варианта должны работать.
try:
    import teams
    import xp_model as xm
except ImportError:  # импорт из пакета tools
    from . import teams
    from . import xp_model as xm

# Что именно мы предполагаем. Показывается пользователю рядом с цифрами.
ASSUMPTIONS = [
    "Минуты и вероятности старта взяты из ближайшего тура и считаются "
    "неизменными на всём горизонте.",
    "Голы, ассисты, сейвы и карточки — ставки per-90 за сезон, "
    "умноженные на ожидаемые минуты каждого тура.",
    "Сила клубов фиксирована на момент прогноза: серия побед или спад "
    "внутри горизонта не учитываются.",
    "Травмы и дисквалификации в будущих турах неизвестны. "
    "Известные сейчас травмы учтены через минуты.",
    "Двойные и пропущенные туры учитываются: за тур с двумя матчами "
    "считается сумма, за пустой тур — ноль.",
]


def _load_fixtures(data_dir):
    path = Path(data_dir) / "latest" / "fixtures.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _fixtures_by_team(fixtures, from_gw, to_gw, team_names):
    """Соперники по клубу: {клуб: {тур: [(opp, is_home), ...]}}."""
    out = {}
    for f in fixtures:
        ev = f.get("event")
        if ev is None or ev < from_gw or ev > to_gw:
            continue
        h = team_names.get(f.get("team_h"))
        a = team_names.get(f.get("team_a"))
        if not h or not a:
            continue
        hk = teams.canonical(h)
        ak = teams.canonical(a)
        out.setdefault(hk, {}).setdefault(ev, []).append((ak, True))
        out.setdefault(ak, {}).setdefault(ev, []).append((hk, False))
    return out


def _league_average(rates):
    """Средний xG на команду за матч — знаменатель в формуле lambda."""
    if not rates:
        return None
    goals = [v[0] for v in rates.values()] + [v[1] for v in rates.values()]
    return sum(goals) / len(goals)


def _lam_pair(rates, home_key, away_key, league):
    """lambda (хозяева, гости) для пары клубов; None если данных нет."""
    h = rates.get(home_key)
    a = rates.get(away_key)
    if not h or not a:
        return None
    return xm.lam_pair(h[0], h[1], a[0], a[1], league)


def build_horizon(
    data_dir,
    xp_df,
    from_gw,
    horizon=5,
    as_of_utc=None,
    team_rates=None,
):
    """Считает xP по каждому туру горизонта.

    Возвращает (per_gw, summary, meta):
      per_gw  — DataFrame: fpl_id, web_name, team, pos, gw, xp, opp, is_home, dgw
      summary — DataFrame: fpl_id + xp_gwNN по каждому туру + xp_horizon
      meta    — источник lambda, число матчей, допущения, пропуски
    """
    fixtures = _load_fixtures(data_dir)
    boot_path = Path(data_dir) / "latest" / "bootstrap.json"
    boot = json.loads(boot_path.read_text(encoding="utf-8-sig"))
    team_names = {t["id"]: t["name"] for t in boot.get("teams", [])}

    # Срез клубных средних. Без явной передачи считаем по сезону и честно
    # помечаем это в meta, чтобы нельзя было принять за честный прогноз.
    meta = {"lam_source": "season_to_date", "lam_matches": None, "as_of": as_of_utc}
    rates = team_rates
    if rates is None:
        matches_path = Path(data_dir) / "markstats" / "matches_latest.json"
        if matches_path.exists():
            try:
                matches = json.loads(matches_path.read_text(encoding="utf-8-sig"))
                if as_of_utc:
                    rates, n = xm.rates_as_of(matches, as_of_utc)
                    meta = {
                        "lam_source": "matches_as_of_deadline",
                        "lam_matches": n,
                        "as_of": as_of_utc,
                    }
                else:
                    # build_team_rates возвращает только словарь ставок.
                    rates = xm.build_team_rates(matches)
                    meta["lam_matches"] = len(matches)
            except (OSError, ValueError):
                rates = None
    else:
        meta["lam_source"] = "matches_as_of_deadline"
        meta["lam_matches"] = len(rates)

    league = _league_average(rates) if rates else None
    by_team = _fixtures_by_team(
        fixtures, from_gw, from_gw + horizon - 1, team_names
    )

    gws = list(range(from_gw, from_gw + horizon))
    rows = []
    missing_fixtures = set()

    for rec in xp_df.to_dict("records"):
        club = teams.canonical(rec.get("team") or "")
        mins = rec.get("minutes_sq")
        if mins is None or pd.isna(mins):
            mins = 0.0
        mins = float(mins)

        for gw in gws:
            opps = by_team.get(club, {}).get(gw, [])
            if not opps:
                # Пустой тур: игрок не играет, очков нет.
                rows.append({
                    "fpl_id": rec.get("fpl_id"), "web_name": rec.get("web_name"),
                    "team": rec.get("team"), "pos": rec.get("pos"),
                    "gw": gw, "xp": 0.0, "opp": "—", "is_home": None,
                    "dgw": 0, "blank": True,
                })
                continue

            total = 0.0
            opp_names = []
            any_home = None
            for opp_club, is_home in opps:
                opp_names.append(
                    (opp_club.upper() if is_home else opp_club.lower())
                )
                if any_home is None:
                    any_home = is_home
                total += _xp_for_fixture(
                    rec, mins, club, opp_club, is_home, rates, league, gw
                )
                if rates and (club not in rates or opp_club not in rates):
                    missing_fixtures.add(f"{club} vs {opp_club}")

            rows.append({
                "fpl_id": rec.get("fpl_id"), "web_name": rec.get("web_name"),
                "team": rec.get("team"), "pos": rec.get("pos"),
                "gw": gw, "xp": round(total, 3),
                "opp": ", ".join(opp_names), "is_home": any_home,
                "dgw": len(opps) > 1, "blank": False,
            })

    per_gw = pd.DataFrame(rows)
    if per_gw.empty:
        return per_gw, pd.DataFrame(), meta

    wide = per_gw.pivot_table(
        index="fpl_id", columns="gw", values="xp", aggfunc="sum"
    ).fillna(0.0)
    wide.columns = [f"xp_gw{c}" for c in wide.columns]
    wide["xp_horizon"] = wide.sum(axis=1)
    wide = wide.reset_index()

    summary = wide.merge(
        per_gw.drop_duplicates("fpl_id")[
            ["fpl_id", "web_name", "team", "pos"]
        ],
        on="fpl_id", how="left",
    )
    meta["assumptions"] = ASSUMPTIONS
    meta["missing_rate_pairs"] = sorted(missing_fixtures)
    meta["gws"] = gws
    return per_gw, summary, meta


def _conceded_scale(rec, mins, lam_opp, old_p):
    """Во сколько раз изменится штраф за пропущенные при новой lambda.

    Базовый xp_conceded уже посчитан от lambda соперника ближайшего тура,
    а не от среднего по лиге. Эту lambda восстанавливаем из p_cs_avg
    (p = exp(-lambda)). Штраф идёт за каждые 2 полных гола, то есть
    нелинейно, поэтому берём ту же e_floor_poisson, что и xp_model.
    """
    if not old_p or not 0 < old_p < 1:
        return 1.0
    n_fix = rec.get("fixture_count")
    if n_fix is None or pd.isna(n_fix) or n_fix < 1:
        n_fix = 1
    share = mins / n_fix / 90
    base = xm.e_floor_poisson(-math.log(old_p) * share, 2)
    if base <= 0:
        return 1.0
    return xm.e_floor_poisson(lam_opp * share, 2) / base


def _xp_for_fixture(rec, mins, club, opp_club, is_home, rates, league, gw):
    """xP на один матч с учётом силы соперника.

    Зависимость от соперника нужна в двух местах:
      атака    — голы и ассисты против слабой защиты ценнее;
      оборона  — сухарь и пропущенные зависят от ожидаемых голов соперника.
    Без первой части форварды получали бы одинаковый xP во всех турах,
    и планирование на 5 туров для них теряло бы смысл.
    """
    xp = rec.get("xp_app") or 0.0          # выход на поле от соперника не зависит
    xp += rec.get("xp_saves") or 0.0
    xp += rec.get("xp_cards") or 0.0
    xp += rec.get("xp_bonus") or 0.0
    xp += rec.get("xp_defcon") or 0.0

    pair = None
    if rates and league:
        pair = _lam_pair(rates, club if is_home else opp_club,
                         opp_club if is_home else club, league)

    # --- атака: сила защиты соперника ---
    attack_scale = 1.0
    if rates and league:
        opp_rates = rates.get(opp_club)
        if opp_rates:
            # xGA соперника на матч относительно среднего по лиге.
            # Дома пропускают меньше, поэтому учитываем фактор поля.
            home_factor = xm.AWAY_ADV if is_home else xm.HOME_ADV
            attack_scale = (opp_rates[1] / league) / home_factor
            # Ограничиваем, чтобы один слабый клуб не давал двойной прирост.
            attack_scale = max(0.6, min(1.6, attack_scale))
    xp += (rec.get("xp_goals") or 0.0) * attack_scale
    xp += (rec.get("xp_assists") or 0.0) * attack_scale

    # --- оборона: сухарь и пропущенные ---
    if pair:
        # _lam_pair возвращает (хозяева, гости), поэтому для выездного
        # матча пару надо развернуть.
        lam_own, lam_opp = pair if is_home else pair[::-1]
        p_cs = math.exp(-lam_opp)
        xp_cs = rec.get("xp_cs") or 0.0
        old_p = rec.get("p_cs_avg")
        if old_p and old_p > 0:
            xp += xp_cs * (p_cs / old_p)
        else:
            xp += xp_cs
        old_conc = rec.get("xp_conceded") or 0.0
        if old_conc:
            xp += old_conc * _conceded_scale(rec, mins, lam_opp, old_p)
    else:
        xp += rec.get("xp_cs") or 0.0
        xp += rec.get("xp_conceded") or 0.0

    return xp
