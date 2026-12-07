
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
st.markdown("""
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<style>
    
    .ms-table-container {
        overflow-x: auto;
        overflow-y: auto;
        max-height: 70vh;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        background: white;
    }
    .ms-table {
        /* 100% + проценты в <colgroup>: таблица занимает контейнер целиком
           и подстраивается под ширину окна, без пустой полосы справа. */
        width: 100%;
        border-collapse: collapse;
        /* auto, не fixed: при fixed браузер игнорирует min-width на th и
           сжимает колонки по процентам до обрезки имён. auto соблюдает
           и проценты, и минимумы — таблица занимает контейнер, но не уже
           суммы минимумов. */
        table-layout: auto;
        font-size: 13px;
        font-family: 'Inter', sans-serif !important;
    }
    .ms-table th {
        background: #F8FAFC;
        /* border-box: отступ входит в ширину колонки, а не добавляется
           сверх процентов из <col>. Иначе 13 колонок по 14px padding
           выталкивали таблицу на 182px за контейнер. */
        box-sizing: border-box;
        padding: 10px 6px;
        text-align: left;
        font-weight: 600;
        color: #475569;
        border-bottom: 2px solid #E2E8F0;
        border-right: 1px solid #E2E8F0;
        /* overflow:hidden обязателен: стрелка сортировки — отдельный <span>
           с nowrap, и без обрезки она выходила за границу последней
           колонки на 81px, растягивая scroll-width контейнера. Отсюда и
           была «лишняя» белая полоса справа. */
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        min-width: 0;
    }
    .ms-table th:last-child {
        border-right: none;
    }
    .ms-table th.sticky-col {
        background: #F8FAFC;
    }
    .ms-table th.sticky-col-2 {
        background: #F8FAFC;
    }
    .ms-table td {
        box-sizing: border-box;
        padding: 8px 6px;
        border-bottom: 1px solid #F1F5F9;
        border-right: 1px solid #F1F5F9;
        color: #0F172A;
        font-family: 'Inter', sans-serif !important;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .ms-table td:last-child {
        border-right: none;
    }
    /* Липкие колонки больше не нужны: проценты в <colgroup> гарантируют,
       что таблица занимает контейнер целиком и горизонтального скролла нет.
       А position:sticky на ячейках при table-layout:fixed расширял
       scroll-width контейнера на 81px — отсюда была «лишняя» белая полоса. */
    .ms-table td.sticky-col {
        font-weight: 600;
    }
    .ms-table tr {
        position: relative;
        transition: background-color 0.15s ease;
    }
    .ms-table tr:hover {
        background-color: #F1F5F9;
    }
    .ms-table tr:hover td.sticky-col,
    .ms-table tr:hover td.sticky-col-2 {
        background-color: #F1F5F9;
    }
    .ms-table tr::before {
        content: '';
        position: absolute;
        left: 0;
        top: 0;
        bottom: 0;
        width: 3px;
        background: #1E3A8A;
        opacity: 0;
        transition: opacity 0.15s ease;
    }
    .ms-table tr:hover::before {
        opacity: 1;
    }
    .ms-table td.mono {
        font-family: 'JetBrains Mono', monospace !important;
        font-variant-numeric: tabular-nums;
        text-align: right;
    }
    .ms-table td.spark-cell {
        text-align: right;
    }
    .ms-table th { cursor: pointer; user-select: none; }
    .ms-table th:hover { color: #0F172A; transition: color 0.15s ease; }
    .sort-icon { color: #94A3B8; font-size: 10px; }
    .spark-bar {
        height: 3px;
        background: #10B981;
        border-radius: 2px;
        margin-top: 4px;
    }
    /* Ширины колонок задаются <colgroup> при сборке таблицы. Здесь был
       хардкод min-width на 19 позиций: в сумме 1730px при контейнере
       1097px, поэтому таблица всегда уезжала за экран и требовала
       горизонтального скролла. */


</style>
""", unsafe_allow_html=True)


from tools.minutes_model import build_minutes_projection
from tools.sideline_quant import load_snapshot_with_fallback
from tools.minutes_comparison import (
    LARGE_GAP_MINUTES,
    build_minutes_comparison,
    summarize_minutes_comparison,
)

st.set_page_config(page_title="FPL Intelligence", layout="wide")
st.title("🏆 FPL Intelligence Dashboard — v0.9.0")

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
BOOTSTRAP = DATA_DIR / "latest" / "bootstrap.json"
MARKSTATS = DATA_DIR / "markstats" / "pl_perf_latest.csv"
PLAYER_MAP = DATA_DIR / "player_map.csv"
if not PLAYER_MAP.exists():
    _root_map = Path(__file__).resolve().parent / "player_map.csv"
    if _root_map.exists():
        PLAYER_MAP = _root_map  # раскладка репо: карта в корне, как в xp_model
FIXTURES = DATA_DIR / "latest" / "fixtures.json"
TEAM_PERF = DATA_DIR / "markstats" / "team_perf_latest.csv"
PICKS_FILE = DATA_DIR / "latest" / "my_picks.json"
COLLECTION_STATUS = DATA_DIR / "latest" / "collection_status.json"
SIDELINE_QUANT = DATA_DIR / "latest" / "sideline_quant.json"

# MarkStats player/team labels differ slightly from official FPL team labels.
MS_PLAYER_TEAM_TO_FPL = {
    "coventry": "coventry city",
    "hull": "hull city",
    "ipswich": "ipswich town",
    "nottingham forest": "nott m forest",
    "tottenham": "spurs",
}

# Official FPL team labels -> exact team labels in MarkStats team_perf_latest.csv.
FPL_TEAM_TO_MARKSTATS_TEAM = {
    "coventry city": "coventry",
    "hull city": "hull",
    "ipswich town": "ipswich",
    "nott m forest": "nottm forest",
    "crystal palace": "c palace",
}

POSITION_NAMES = {1: "GK", 2: "DEF", 3: "MID", 4: "ATT"}
# ИСПРАВЛЕНО 06.12.2026: было {"GK": 10, ...} — вратарь получает за гол 6
# очков, а не 10. Значение использовалось для расчёта атакующих очков в
# таблице, то есть завышало вклад гола вратаря в 1.67 раза.
GOAL_POINTS = {"GK": 6, "DEF": 6, "MID": 5, "ATT": 4}


def norm(value: object) -> str:
    """Normalize a name/team for comparisons without changing displayed labels."""
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def norm_series(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str).map(norm)


def read_json(path: Path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def expected_fpl_team(ms_team: str) -> str:
    key = norm(ms_team)
    return MS_PLAYER_TEAM_TO_FPL.get(key, key)


def markstats_team_key(fpl_team_name: str) -> str:
    key = norm(fpl_team_name)
    return FPL_TEAM_TO_MARKSTATS_TEAM.get(key, key)


def percentile_ratings(team_perf: pd.DataFrame) -> pd.DataFrame:
    """Create relative fixture ratings; lower opponent xGA helps attackers,
    while higher opponent xG makes life harder for defenders.
    """
    result = team_perf.copy()
    result["xga_pct"] = numeric(result["xGA (11v11)"]).rank(pct=True, method="average")
    result["xg_pct"] = numeric(result["xG (11v11)"]).rank(pct=True, method="average")
    return result
# Сокращение названий клубов. Считается один раз и до вкладок: колонку
# используют и «Статистика», и «Моя команда». Раньше она создавалась внутри
# первой вкладки, из-за чего вкладка команды падала с KeyError 'team_short'.
# Определён до расчёта next_opponent: там он тоже нужен.
TEAM_SHORT = {
    "Liverpool": "LIV", "Chelsea": "CHE", "Man City": "MCI", "Arsenal": "ARS",
    "Man Utd": "MUN", "Tottenham": "TOT", "Newcastle": "NEW", "Aston Villa": "AVL",
    "Brighton": "BHA", "West Ham": "WHU", "Crystal Palace": "CRY", "Bournemouth": "BOU",
    "Fulham": "FUL", "Wolves": "WOL", "Everton": "EVE", "Brentford": "BRE",
    "Not'tm Forest": "NFO", "Luton": "LUT", "Burnley": "BUR", "Sheffield Utd": "SHU",
    "Leeds": "LEE", "Ipswich": "IPS", "Leicester": "LEI", "Southampton": "SOU",
    "Hull City": "HUL", "Sunderland": "SUN", "Middlesbrough": "MID", "Norwich": "NOR",
    "Watford": "WAT", "Stoke": "STK", "Swansea": "SWA", "Cardiff": "CAR",
    "Spurs": "TOT", "Nott'm Forest": "NFO",
    # Текущий состав АПЛ-2026/27: без этих строк fallback давал COV/IPS/NOT
    "Coventry City": "COV", "Ipswich Town": "IPS", "Nottm Forest": "NFO",
}




def fixture_ratings(team_id: int, fixture: dict, teams: dict, perf_by_team: dict):
    is_home = fixture["team_h"] == team_id
    opponent_id = fixture["team_a"] if is_home else fixture["team_h"]
    opponent_name = teams.get(opponent_id, "Unknown")
    venue = "H" if is_home else "A"
    fdr_key = "team_h_difficulty" if is_home else "team_a_difficulty"
    fdr = numeric(pd.Series([fixture.get(fdr_key)])).iloc[0]

    opponent_key = markstats_team_key(opponent_name)
    opponent_stats = perf_by_team.get(opponent_key)

    if pd.isna(fdr):
        return None

    # If an opponent's advanced team data is missing, do not invent a score.
    if opponent_stats is None:
        return {
            "opponent": opponent_name,
            "venue": venue,
            "fdr": float(fdr),
            "attack": None,
            "defence": None,
            "missing_team_data": True,
        }

    xga_pct = opponent_stats["xga_pct"]
    xg_pct = opponent_stats["xg_pct"]
    if pd.isna(xga_pct) or pd.isna(xg_pct):
        attack_rating = defence_rating = None
    else:
        # Percentile 0 = best defence / hardest for attackers; percentile 1
        # = weakest defence / easiest for attackers.
        opponent_defence_difficulty = 5.0 - 4.0 * float(xga_pct)
        # Higher opponent xG means a more difficult clean-sheet fixture.
        opponent_attack_difficulty = 1.0 + 4.0 * float(xg_pct)
        attack_rating = 0.4 * float(fdr) + 0.6 * opponent_defence_difficulty
        defence_rating = 0.4 * float(fdr) + 0.6 * opponent_attack_difficulty

    return {
        "opponent": opponent_name,
        "venue": venue,
        "fdr": float(fdr),
        "attack": attack_rating,
        "defence": defence_rating,
        "missing_team_data": False,
    }


@st.cache_data(ttl=120)
def load_data():
    required_files = [BOOTSTRAP, MARKSTATS, PLAYER_MAP, FIXTURES, TEAM_PERF]
    missing_files = [str(path.relative_to(ROOT)) for path in required_files if not path.exists()]
    if missing_files:
        raise FileNotFoundError("Не найдены обязательные файлы: " + ", ".join(missing_files))

    boot = read_json(BOOTSTRAP)
    if not all(key in boot for key in ("elements", "teams", "events")):
        raise ValueError("bootstrap.json не содержит обязательные разделы elements/teams/events")

    players = pd.DataFrame(boot["elements"])
    if players.empty or "id" not in players or players["id"].duplicated().any():
        raise ValueError("FPL bootstrap: список игроков пуст или содержит повторяющиеся ID")

    team_names = {team["id"]: team["name"] for team in boot["teams"]}
    players["team_name"] = players["team"].map(team_names)
    players["position"] = players["element_type"].map(POSITION_NAMES)
    players["price"] = numeric(players["now_cost"]) / 10.0
    players["fpl_ep_next"] = numeric(players.get("ep_next", pd.Series(index=players.index, dtype="object")))
    players["selected_by_percent_num"] = numeric(players.get("selected_by_percent", pd.Series(index=players.index, dtype="object")))

    ms_raw = pd.read_csv(MARKSTATS, encoding="utf-8-sig")
    required_ms = {"Player", "Team", "Position", "xG", "Open-Play xGA", "SP xGA"}
    missing_ms = required_ms - set(ms_raw.columns)
    if missing_ms:
        raise ValueError(f"MarkStats player CSV: отсутствуют колонки {sorted(missing_ms)}")
    if ms_raw["Player"].duplicated().any():
        raise ValueError("MarkStats player CSV содержит дубли имён; объединение небезопасно")

    # MarkStats' player table labels its lead shooting metric NPxG and documents
    # player metrics as per-90 values. The raw CSV column is named `xG`.
    ms = ms_raw.rename(columns={
        "xG": "NPxG_per90",
        "Open-Play xGA": "OPxA_per90",
        "SP xGA": "SPxA_per90",
        "Team": "ms_team_source",
        "Player": "ms_name",
    })
    for col in ("NPxG_per90", "OPxA_per90", "SPxA_per90"):
        ms[col] = numeric(ms[col])

    pmap = pd.read_csv(PLAYER_MAP, sep=";", encoding="utf-8-sig", dtype={"fpl_id": "string"})
    required_map = {"ms_name", "ms_team", "fpl_name", "fpl_id", "status"}
    missing_map = required_map - set(pmap.columns)
    if missing_map:
        raise ValueError(f"player_map.csv: отсутствуют колонки {sorted(missing_map)}")

    pmap["fpl_id"] = pd.to_numeric(pmap["fpl_id"], errors="coerce")
    valid = pmap[pmap["status"].isin(["Matched", "Fixed"])].dropna(subset=["fpl_id"]).copy()
    valid["fpl_id"] = valid["fpl_id"].astype(int)

    # Ignore stale/corrupt map rows that do not exist in the current MarkStats
    # file, but require the active map itself to be one-to-one.
    valid = valid[valid["ms_name"].isin(set(ms["ms_name"]))].copy()
    duplicate_ms = valid.loc[valid["ms_name"].duplicated(False), "ms_name"].tolist()
    duplicate_ids = valid.loc[valid["fpl_id"].duplicated(False), "fpl_id"].tolist()
    if duplicate_ms or duplicate_ids:
        raise ValueError(
            "player_map.csv не является one-to-one. "
            f"Повторные MarkStats names: {sorted(set(duplicate_ms))[:8]}; "
            f"повторные FPL IDs: {sorted(set(duplicate_ids))[:8]}. Запусти build_map.py."
        )

    missing_names = sorted(set(ms["ms_name"]) - set(valid["ms_name"]))
    if valid.empty:
        raise ValueError("В player_map.csv нет активных сопоставлений для текущего MarkStats CSV")

    # Validate the recorded MarkStats club and its FPL club mapping.
    valid = valid.merge(ms, on="ms_name", how="inner", validate="one_to_one")
    wrong_ms_team = valid[norm_series(valid["ms_team"]) != norm_series(valid["ms_team_source"])]
    if not wrong_ms_team.empty:
        raise ValueError(
            "В player_map.csv есть несовпадения команд с MarkStats: "
            + ", ".join(wrong_ms_team["ms_name"].head(5).tolist())
        )

    valid["expected_fpl_team"] = valid["ms_team"].map(expected_fpl_team)
    orphan_map_ids = sorted(set(valid["fpl_id"]) - set(players["id"]))
    valid = valid[valid["fpl_id"].isin(set(players["id"]))].copy()
    merged = players.merge(
        valid.drop(columns=["status"], errors="ignore"),
        left_on="id", right_on="fpl_id", how="left", validate="one_to_one"
    )
    merged["has_ms"] = merged["NPxG_per90"].notna()

    name_mismatches = merged[
        merged["has_ms"]
        & (merged["fpl_name"].map(norm) != merged["web_name"].map(norm))
    ]
    if not name_mismatches.empty:
        details = name_mismatches[["web_name", "fpl_name", "ms_name"]].head(8).to_dict("records")
        raise ValueError(f"Имя в player_map.csv не совпадает с FPL web_name: {details}")

    team_mismatches = merged[
        merged["has_ms"] &
        (merged["expected_fpl_team"].map(norm) != merged["team_name"].map(norm))
    ]
    if not team_mismatches.empty:
        details = team_mismatches[["web_name", "team_name", "ms_name", "ms_team"]].head(8).to_dict("records")
        raise ValueError(f"Сопоставлены игроки из разных клубов: {details}")

    # Select the target Gameweek from bootstrap metadata.
    next_event = next((event for event in boot["events"] if event.get("is_next")), None)
    if next_event is None:
        current_event = next((event for event in boot["events"] if event.get("is_current")), None)
        if current_event is not None and not current_event.get("finished", False):
            next_event = current_event
        else:
            next_event = next((event for event in boot["events"] if not event.get("finished")), None)
    if next_event is None:
        raise ValueError("Не удалось определить ближайший незавершённый Gameweek")
    next_gw = int(next_event["id"])

    fixtures = read_json(FIXTURES)
    if not isinstance(fixtures, list):
        raise ValueError("fixtures.json должен содержать список матчей")

    # Minutes v0.1 is deliberately separate from xP. It uses season-to-date
    # baseline plus the most recent archived FPL live team fixtures.
    try:
        minutes_projection, minutes_metadata = build_minutes_projection(
            bootstrap=boot,
            fixtures=fixtures,
            history_dir=DATA_DIR / "history",
            target_gw=next_gw,
            lookback_fixtures=5,
        )
    except Exception as exc:
        minutes_metadata = {"error": str(exc), "model_version": "minutes-v0.1"}
        minutes_projection = pd.DataFrame({
            "id": players["id"],
            "target_fixture_count": None,
            "expected_minutes_per_fixture": None,
            "expected_minutes_gw": None,
            "start_probability_per_fixture": None,
            "start_probability_any_gw": None,
            "expected_starts_gw": None,
            "recent_minutes_per_fixture": None,
            "recent_start_probability": None,
            "recent_sample_fixtures": 0,
            "recent_coverage_pct": 0.0,
            "season_minutes_per_fixture": None,
            "availability_pct": None,
            "confidence": "Нет данных",
            "projection_status": "Model error",
            "availability_note": str(exc),
            "model_version": "minutes-v0.1",
        })
    merged = merged.merge(minutes_projection, on="id", how="left", validate="one_to_one")

    # Sideline Quant is an independent external benchmark. Its feed is at
    # player-fixture grain; xP and expected minutes are summed across DGW
    # fixtures, while start probabilities remain per-fixture averages.
    sideline_metadata = {"status": "missing", "error": None}
    sideline_columns = [
        "sq_fixture_count", "sq_xP_gw", "sq_e_mins_gw", "sq_p_start_mean",
        "sq_p_start60_mean", "sq_p_ge_6", "sq_p_ge_10", "sq_gw_sigma",
        "sq_gw_p10", "sq_gw_p90", "sq_xg_mean_gw", "sq_xa_mean_gw",
    ]
    for column in sideline_columns:
        merged[column] = float("nan")
    if SIDELINE_QUANT.exists():
        try:
            sideline_rows, sideline_metadata, sideline_info = load_snapshot_with_fallback(
                DATA_DIR, next_gw
            )
            if not sideline_info.get("used"):
                raise ValueError(sideline_info.get("reason") or "Sideline Quant недоступен")
            sideline_frame = pd.DataFrame(sideline_rows)
            if sideline_frame.empty or sideline_frame["player_id"].duplicated().any():
                raise ValueError("Sideline Quant player/GW aggregation is empty or contains duplicate IDs")
            sideline_frame = sideline_frame.rename(columns={"player_id": "id"})
            for column in sideline_columns:
                if column not in sideline_frame.columns:
                    sideline_frame[column] = float("nan")
            keep = ["id"] + sideline_columns
            merged = merged.drop(columns=sideline_columns).merge(
                sideline_frame[keep], on="id", how="left", validate="one_to_one"
            )
            # Fallback на предыдущий тур помечаем явно: цифры показываем,
            # но пользователь должен видеть, что они не про этот GW.
            sideline_metadata = {
                **sideline_metadata,
                "status": "stale_gw" if sideline_info.get("is_stale_gw") else "loaded",
                "error": None,
                "is_stale_gw": bool(sideline_info.get("is_stale_gw")),
                "snapshot_gw": sideline_info.get("snapshot_gw"),
                "stale_reason": sideline_info.get("reason"),
            }
        except Exception as exc:
            sideline_metadata = {"status": "invalid_or_mismatched", "error": str(exc)}
    else:
        sideline_metadata["error"] = "Файл data/latest/sideline_quant.json ещё не загружен"

    team_perf_raw = pd.read_csv(TEAM_PERF, encoding="utf-8-sig")
    team_perf_required = {"Team", "xG (11v11)", "xGA (11v11)"}
    missing_team_cols = team_perf_required - set(team_perf_raw.columns)
    if missing_team_cols:
        raise ValueError(f"MarkStats team CSV: отсутствуют колонки {sorted(missing_team_cols)}")
    if team_perf_raw["Team"].duplicated().any():
        raise ValueError("MarkStats team CSV содержит повторяющиеся команды")

    team_perf = percentile_ratings(team_perf_raw)
    team_perf["team_key"] = team_perf["Team"].map(norm)
    perf_by_team = {row["team_key"]: row for _, row in team_perf.iterrows()}

    # Ensure all FPL clubs can be connected to the MarkStats team table.
    missing_team_stats = []
    for team_id, fpl_name in team_names.items():
        key = markstats_team_key(fpl_name)
        if key not in perf_by_team:
            missing_team_stats.append((fpl_name, key))
    if missing_team_stats:
        raise ValueError(f"Не найдены команды в MarkStats team CSV: {missing_team_stats}")

    event_ids = [
        int(event["id"])
        for event in sorted(boot["events"], key=lambda item: item["id"])
        if int(event["id"]) >= next_gw and not event.get("finished", False)
    ][:5]
    if not event_ids:
        event_ids = [next_gw]

    fixtures_by_event = {}
    for fixture in fixtures:
        event_id = fixture.get("event")
        if event_id is not None:
            fixtures_by_event.setdefault(int(event_id), []).append(fixture)

    team_next = {}
    team_five = {}
    for team_id, fpl_name in team_names.items():
        next_matches = []
        for fixture in fixtures_by_event.get(next_gw, []):
            if fixture.get("team_h") == team_id or fixture.get("team_a") == team_id:
                item = fixture_ratings(team_id, fixture, team_names, perf_by_team)
                if item is not None:
                    next_matches.append(item)

        if next_matches:
            # Полное имя клуба нужно внутренним расчётам (markstats_team_key),
            # но в таблицу уходит трёхбуквенный код: «Crystal Palace (A)» —
            # 18 символов на игрока при том, что рядом уже есть «1 GW».
            next_opponent = " + ".join(
                f"{TEAM_SHORT.get(m['opponent'], m['opponent'][:3].upper())}"
                f" {m['venue']}"
                for m in next_matches
            )
            next_fdr = sum(m["fdr"] for m in next_matches) / len(next_matches)
            attack_values = [m["attack"] for m in next_matches if m["attack"] is not None]
            defence_values = [m["defence"] for m in next_matches if m["defence"] is not None]
            next_attack = sum(attack_values) / len(attack_values) if attack_values else None
            next_defence = sum(defence_values) / len(defence_values) if defence_values else None
        else:
            next_opponent = "BGW"
            next_fdr = next_attack = next_defence = None

        all_five_matches = []
        event_notes = []
        for event_id in event_ids:
            gw_matches = [
                fixture for fixture in fixtures_by_event.get(event_id, [])
                if fixture.get("team_h") == team_id or fixture.get("team_a") == team_id
            ]
            if not gw_matches:
                event_notes.append(f"GW{event_id}: BGW")
                continue
            match_labels = []
            for fixture in gw_matches:
                item = fixture_ratings(team_id, fixture, team_names, perf_by_team)
                if item is None:
                    continue
                all_five_matches.append(item)
                match_labels.append(f"{item['opponent']} ({item['venue']})")
            event_notes.append(f"GW{event_id}: " + " + ".join(match_labels))

        attack_values_5 = [m["attack"] for m in all_five_matches if m["attack"] is not None]
        defence_values_5 = [m["defence"] for m in all_five_matches if m["defence"] is not None]
        team_five[team_id] = {
            "attack": sum(attack_values_5) / len(attack_values_5) if attack_values_5 else None,
            "defence": sum(defence_values_5) / len(defence_values_5) if defence_values_5 else None,
            "opponents": "; ".join(event_notes),
            "fixture_count": len(all_five_matches),
            "blank_count": sum(1 for note in event_notes if "BGW" in note),
        }

        team_next[team_id] = {
            "opponent": next_opponent,
            "fdr": next_fdr,
            "attack": next_attack,
            "defence": next_defence,
            "fixture_count": len(next_matches),
        }

    merged["next_opponent"] = merged["team"].map(lambda team_id: team_next[team_id]["opponent"])
    merged["fdr_next"] = merged["team"].map(lambda team_id: team_next[team_id]["fdr"])
    merged["attack_difficulty_next"] = merged["team"].map(lambda team_id: team_next[team_id]["attack"])
    merged["defence_difficulty_next"] = merged["team"].map(lambda team_id: team_next[team_id]["defence"])
    merged["attack_difficulty_5gw"] = merged["team"].map(lambda team_id: team_five[team_id]["attack"])
    merged["defence_difficulty_5gw"] = merged["team"].map(lambda team_id: team_five[team_id]["defence"])
    merged["opponents_5gw"] = merged["team"].map(lambda team_id: team_five[team_id]["opponents"])
    merged["fixtures_5gw"] = merged["team"].map(lambda team_id: team_five[team_id]["fixture_count"])
    merged["blanks_5gw"] = merged["team"].map(lambda team_id: team_five[team_id]["blank_count"])

    # Position-specific schedule index: attackers face opponent xGA; defenders
    # and goalkeepers face opponent xG. This is a relative indicator, not xP.
    merged["fixture_difficulty"] = merged.apply(
        lambda row: row["defence_difficulty_next"] if row["position"] in ("GK", "DEF")
        else row["attack_difficulty_next"], axis=1
    )
    merged["difficulty_5gw"] = merged.apply(
        lambda row: row["defence_difficulty_5gw"] if row["position"] in ("GK", "DEF")
        else row["attack_difficulty_5gw"], axis=1
    )

    # An attacking contribution rate per 90, not a prediction for the next GW.
    merged["attack_points_per90_proxy"] = (
        merged["NPxG_per90"] * merged["position"].map(GOAL_POINTS)
        + (merged["OPxA_per90"] + merged["SPxA_per90"]) * 3
    )
    # Compare only same-GW, same-fixture-coverage projections. Missing provider
    # rows and Blank GWs remain missing rather than being converted to zero.
    merged = build_minutes_comparison(merged)
    mapping_issues = {
        "missing_markstats_names": missing_names,
        "orphan_fpl_ids": orphan_map_ids,
    }
    return merged, next_gw, event_ids, len(ms), len(valid), mapping_issues, minutes_metadata, sideline_metadata


try:
    merged, next_gw, horizon_gws, markstats_count, mapped_count, mapping_issues, minutes_metadata, sideline_metadata = load_data()
except Exception as exc:
    st.error(f"Не удалось загрузить данные: {exc}")
    st.stop()

unique_players = merged["id"].nunique()
with_ms = merged.loc[merged["has_ms"], "id"].nunique()


if mapping_issues["orphan_fpl_ids"]:
    st.warning(
        f"В карте найдены {len(mapping_issues['orphan_fpl_ids'])} FPL ID, отсутствующие в текущем bootstrap. "
        "Проверь актуальность player_map.csv."
    )
st.sidebar.info(f"📅 Целевой тур: **GW {next_gw}**")
if COLLECTION_STATUS.exists():
    try:
        collection_status = read_json(COLLECTION_STATUS)
        collected_at = collection_status.get("collected_at_utc", "неизвестно")
        st.sidebar.caption(f"Последний сбор (UTC): {collected_at}")
        stale_sources = [
            name for name, info in collection_status.get("sources", {}).items()
            if info.get("status") != "updated"
        ]
        if stale_sources:
            st.sidebar.warning("Источники не обновились: " + ", ".join(stale_sources[:4]))
    except Exception:
        st.sidebar.warning("Не удалось прочитать collection_status.json")



    accuracy = sideline_metadata.get("model_accuracy") or {}
    if accuracy:
        with st.expander("Метрики качества внешней модели Sideline Quant", expanded=False):
            st.write(
                f"MAE: {accuracy.get('mae', '—')} · RMSE: {accuracy.get('rmse', '—')} · "
                f"n={accuracy.get('n', '—')}"
            )
            st.caption(
                "Метрики относятся к популяции, описанной поставщиком в model_accuracy.population; "
                "это не доказательство точности на всех игроках и не результат нашей независимой проверки."
            )
elif sideline_metadata.get("status") == "stale_gw":
    st.warning(
        f"⚠️ Sideline Quant: показаны данные GW{sideline_metadata.get('snapshot_gw')}, "
        f"а не GW{next_gw}. Свежий прогноз провайдер ещё не выпустил. "
        "Колонки SQ xP и стартов относятся к прошлому туру — не используйте их для решений."
    )
elif sideline_metadata.get("error"):
    st.warning(
        "Внешний прогноз Sideline Quant пока недоступен: " + str(sideline_metadata["error"]) +
        ". Собственная таблица и FPL EP Next продолжают работать без него."
    )
if minutes_metadata.get("error"):
    st.warning("Модель минут не рассчиталась: " + str(minutes_metadata["error"]))
elif len(minutes_metadata.get("recent_live_gws_available", [])) < 3:
    recent_available = minutes_metadata.get("recent_live_gws_available", [])
    recent_considered = minutes_metadata.get("recent_finished_gws", [])
    st.warning(
        "В последних завершённых турах неполный архив FPL Live: "
        f"доступны {recent_available or 'нет'}, рассматриваются {recent_considered or 'нет'}. "
        "Прогноз минут пока имеет низкую надёжность."
    )

st.sidebar.header("Фильтры")
pos_all = st.sidebar.checkbox("Все позиции", value=True)
if pos_all:
    pos_filter = ["GK", "DEF", "MID", "ATT"]
else:
    pos_gk = st.sidebar.checkbox("GK", value=False)
    pos_def = st.sidebar.checkbox("DEF", value=False)
    pos_mid = st.sidebar.checkbox("MID", value=False)
    pos_att = st.sidebar.checkbox("ATT", value=False)
    pos_filter = []
    if pos_gk: pos_filter.append("GK")
    if pos_def: pos_filter.append("DEF")
    if pos_mid: pos_filter.append("MID")
    if pos_att: pos_filter.append("ATT")
_c1, _c2 = st.sidebar.columns(2)
cmin = _c1.number_input("Мин. цена (£ млн)", min_value=3.5, max_value=16.0, value=3.5, step=0.5)
cmax = _c2.number_input("Макс. цена (£ млн)", min_value=4.0, max_value=16.0, value=16.0, step=0.5)

# Фильтр по клубу. По умолчанию выбора нет — таблица показывает всех, как и
# раньше; клуб сужает выдачу, когда нужно сравнить игроков одной команды
# (например, при выборе замены с учётом лимита 3 из клуба).
team_options = sorted(merged["team_name"].dropna().unique().tolist())
team_filter = st.sidebar.multiselect(
    "Команда",
    team_options,
    default=[],
    placeholder="Все команды",
    help="Пусто — все клубы. Выбранные клубы складываются через «или».",
)

# Диапазон GW. Живёт отдельно от сезонных колонок: данные за выбранные туры
# считаются из архива FPL Live и кладутся в колонки с суффиксом _range, а
# сезонные minutes/total_points остаются нетронутыми — на них завязаны
# «|Δ| минут» и вкладка команды.
_hist_dir = DATA_DIR / "history"


def _live_gw_files(directory: Path) -> dict[int, Path]:
    """Номер тура -> файл архива. Разбирает имя, а не порядок в каталоге."""
    found = {}
    if not directory.exists():
        return found
    for path in directory.glob("live_gw*.json"):
        stem = path.stem
        tail = stem[len("live_gw"):]
        if tail.isdigit():
            found[int(tail)] = path
    return found


_gw_files = _live_gw_files(_hist_dir)
_available_gws = sorted(_gw_files)
if _available_gws:
    gw_lo, gw_hi = _available_gws[0], _available_gws[-1]
    gw_range = st.sidebar.slider(
        "Диапазон GW",
        min_value=gw_lo,
        max_value=gw_hi,
        value=(gw_lo, gw_hi),
        step=1,
        help="Статистика за выбранные туры считается по архиву FPL Live.",
    )
else:
    gw_range = None


def _stats_over_range(files: dict[int, Path], lo: int, hi: int) -> pd.DataFrame:
    """Суммы по игрокам за туры lo..hi.

    Возвращает пустой DataFrame, если в диапазоне нет файлов, — вызывающий
    код тогда не создаёт лишних колонок.
    """
    totals: dict[int, dict[str, float]] = {}
    for gw in sorted(files):
        if not (lo <= gw <= hi):
            continue
        payload = read_json(files[gw])
        for element in payload.get("elements", []) or []:
            pid = element.get("id")
            if pid is None:
                continue
            stats = element.get("stats") or {}
            acc = totals.setdefault(pid, {
                "minutes": 0.0, "total_points": 0.0,
                "goals_scored": 0.0, "assists": 0.0,
            })
            for key in acc:
                acc[key] += float(stats.get(key) or 0.0)
    if not totals:
        return pd.DataFrame()
    out_df = pd.DataFrame.from_dict(totals, orient="index")
    out_df.index.name = "id"
    return out_df.reset_index()


out = merged[
    merged["position"].isin(pos_filter)
    & merged["price"].between(cmin, cmax)
].copy()
if team_filter:
    out = out[out["team_name"].isin(team_filter)].copy()

# Статистика за диапазон кладётся рядом с сезонной, а не поверх неё.
if gw_range is not None:
    _range_stats = _stats_over_range(_gw_files, gw_range[0], gw_range[1])
    if not _range_stats.empty:
        _range_stats = _range_stats.rename(columns={
            "minutes": "minutes_range",
            "total_points": "points_range",
            "goals_scored": "goals_range",
            "assists": "assists_range",
        })
        out = out.merge(_range_stats, on="id", how="left")
        for _col in ("minutes_range", "points_range", "goals_range", "assists_range"):
            out[_col] = out[_col].fillna(0).astype(int)
        # Сколько туров реально покрыто: подпись не должна врать, если в
        # архиве не хватает файлов внутри выбранного окна.
        _covered = [g for g in _available_gws if gw_range[0] <= g <= gw_range[1]]
        st.sidebar.caption(
            f"GW {gw_range[0]}–{gw_range[1]}: {len(_covered)} тур(ов) в архиве"
        )
    else:
        st.sidebar.caption("В выбранном диапазоне нет архива туров.")

sort_col = "sq_xP_gw"
out_sorted = out.sort_values(sort_col, ascending=False, na_position="last")


def fmt_price(value):
    # Без «£» и «m»: единица одна на всю колонку, а в FPL цена всегда в
    # миллионах. «15.7» вместо «£15.7m» — экономия 3 символа в каждой строке.
    return "—" if pd.isna(value) else f"{value:.1f}"


out_sorted["team_short"] = out_sorted["team_name"].map(
    lambda name: TEAM_SHORT.get(name, str(name)[:3].upper())
)
# Вкладка команды мержит picks с merged, а не с out_sorted, поэтому колонка
# нужна в обоих: иначе KeyError 'team_short' при сборке таблицы состава.
if "team_short" not in merged.columns:
    merged["team_short"] = merged["team_name"].map(
        lambda name: TEAM_SHORT.get(name, str(name)[:3].upper())
    )


def _render_summary():
    """Сводка над вкладками: что делать в первую очередь.

    Всё остальное в дашборде — детали по отдельным вопросам. Этот блок
    собирает из них решение, чтобы не приходилось читать девять разделов
    вкладки «План» и складывать выводы самому.
    """
    import sys as _sys
    if str(ROOT) not in _sys.path:
        _sys.path.insert(0, str(ROOT))
    from tools import horizon as _hz
    from tools import squad as _sq
    from tools import weaknesses as _wk
    from tools import replacements as _rp
    from tools import personal_config as _pc
    from tools import captain as _cp
    from tools import fixture_calendar as _fc
    from tools import summary as _sum

    _xp_file = DATA_DIR / "xp" / f"gw{next_gw:02d}.csv"
    if not _xp_file.exists():
        st.info("Сводка появится, когда будет расчёт xP на этот тур.")
        return

    try:
        _xdf = pd.read_csv(_xp_file, encoding="utf-8-sig")
        _cfg = _pc.load_config(ROOT / "config" / "personal.json")
        _hg = int(_cfg.get("horizon_gws") or 5)

        _asof = None
        _lp = DATA_DIR / "xp" / f"gw{next_gw:02d}.lambda.json"
        if _lp.exists():
            try:
                _lj = json.loads(_lp.read_text(encoding="utf-8-sig"))
                if _lj.get("lam_source") == "matches_as_of_deadline":
                    _asof = _lj.get("lam_as_of")
            except (OSError, ValueError):
                _asof = None

        _pg, _sm, _ = _hz.build_horizon(
            DATA_DIR, _xdf, next_gw, _hg, as_of_utc=_asof
        )
        if _pg.empty:
            st.info("Сводка недоступна: нет календаря или ставок.")
            return

        _st = _sq.build_squad(DATA_DIR, _xdf)
        if _st.get("error"):
            st.info(f"Сводка недоступна: {_st['error']}")
            return

        _fnd = _wk.diagnose(_st, _sm, _pg)
        _cnd = _rp.build_candidates(_st, _sm, _cfg)
        _plan, _ = _rp.plan_transfers(_fnd, _st, _pg, _cnd, _cfg)
        _cap, _ = _cp.build_captain_plan(
            _st, _pg, _hg, _cfg, ceilings=_cp.load_ceilings(DATA_DIR)
        )
        _sl, _ = _fc.find_slumps(_st, _pg, _hg)

        _res = _sum.build_summary(
            _st, _sm, _pg,
            findings=_fnd, plan=_plan, captain_plan=_cap, slumps=_sl,
            horizon_gws=_hg,
        )
    except Exception as _exc:  # сводка не должна ронять дашборд
        st.info(f"Сводку собрать не удалось: {_exc}")
        return

    st.subheader("Что делать в первую очередь")
    if _res["has_action"]:
        st.warning(_res["headline"])
    else:
        st.success(_res["headline"])

    _icon = {"действие": "✅", "внимание": "⚠️", "фон": "·"}
    # У разных пунктов «число» означает разное: у расстановки и замены это
    # выигрыш в очках, у капитана — его xP, у провала — потеря. Один общий
    # заголовок заставлял бы читать плюс там, где на самом деле минус,
    # поэтому единица измерения пишется прямо в значении.
    _rows = []
    for _it in _res["items"]:
        _val = _it.get("value")
        if not isinstance(_val, (int, float)):
            _shown = "—"
        elif _it["kind"] == "slump":
            _shown = f"−{abs(_val):.2f} xP"
        elif _it["kind"] == "captain":
            _shown = f"{_val:.2f} xP"
        elif _it["kind"] == "lineup":
            _shown = f"+{_val:.2f} xP за тур"
        else:
            _shown = f"{_val:+.2f} xP за тур"
        _rows.append({
            "": _icon.get(_it["severity"], "·"),
            "Пункт": _it["title"],
            "Почему": _it["detail"],
            "Что даёт": _shown,
        })
    if _rows:
        st.dataframe(
            pd.DataFrame(_rows), width="stretch", hide_index=True
        )
    st.caption(
        "✅ — сделать до дедлайна · ⚠️ — посмотреть, но не обязательно · "
        "· — фон. Подробности — во вкладке «План на 5 туров»."
    )


try:
    _render_summary()
except Exception as _summary_exc:
    st.info(f"Сводка недоступна: {_summary_exc}")


tab_stats, tab_fc, tab_plan, tab_team = st.tabs([
    "📊 Статистика",
    "🔮 Прогноз",
    "🎯 План на 5 туров",
    "👤 Моя команда (Entry 7443730)",
])

with tab_stats:
    df_work = out_sorted

    # Пары «колонка в данных → заголовок». Диапазон GW подменяет сезонные
    # цифры на суммы за окно, а не дописывает их сбоку: иначе «Голы» остаются
    # сезонными при любом окне, и фильтр выглядит сломанным.
    # Диапазон подменяет только счётные колонки (минуты, голы, ассисты,
    # очки). xG и xA — продвинутая статистика MarkStats за сезон, у неё нет
    # разбивки по турам в архиве FPL Live, поэтому её оставляем как есть.
    _SEASON_TO_RANGE = {
        "minutes": ("minutes_range", "Min."),
        "goals_scored": ("goals_range", "Голы"),
        "assists": ("assists_range", "Ассисты"),
        "total_points": ("points_range", "Очки"),
    }
    _use_range = "minutes_range" in df_work.columns and gw_range is not None

    # «|Δ| минут», «6+ points» и «10+ points» убраны из этой вкладки: первая
    # дублирует Min. и путает, вторые — вероятности на тур, они уместны в
    # «Прогнозе», а не рядом с фактами сезона.
    # NPxG/90, OPxA/90 и SPxA/90 живут во вкладке «Прогноз»: это качество
    # игры на 90 минут, то есть предсказательная величина, а не факт сезона.
    _cols = [
        "web_name", "team_short", "position", "price", "next_opponent",
        "fixture_difficulty", "difficulty_5gw",
        "minutes", "expected_goals", "expected_assists",
        "goals_scored", "assists", "total_points",
    ]
    _names = {
        "web_name": "Имя", "team_short": "Клуб", "position": "Поз",
        "price": "Цена", "next_opponent": "Соперник",
        "fixture_difficulty": "1 GW", "difficulty_5gw": "5 GW",
        "minutes": "Min.", "expected_goals": "xG",
        "expected_assists": "xA", "goals_scored": "Голы",
        "assists": "Ассисты", "total_points": "Очки",
        "minutes_abs_diff": "|Δ| мин",
        "sq_p_ge_6": "6+", "sq_p_ge_10": "10+",
        "NPxG_per90": "NPxG/90", "OPxA_per90": "OPxA/90",
        "SPxA_per90": "SPxA/90",
        # NaN в xG/xA — это "нет продвинутой статистики", а не ноль.
        "goals_range": "Голы", "assists_range": "Ассисты",
        "minutes_range": "Min.", "points_range": "Очки",
    }
    if _use_range:
        _lo, _hi = gw_range
        for _season, (_rng, _label) in _SEASON_TO_RANGE.items():
            _names[_rng] = f"{_label} {_lo}–{_hi}"
        display_columns = [
            _SEASON_TO_RANGE[c][0] if c in _SEASON_TO_RANGE else c
            for c in _cols
        ]
    else:
        display_columns = list(_cols)
    headers = [_names[c] for c in display_columns]

    df_display = df_work[display_columns].copy()
    df_display.columns = headers
    df_display["Цена"] = df_display["Цена"].apply(fmt_price)
    for column in ["1 GW", "5 GW", "xG", "xA"]:
        df_display[column] = pd.to_numeric(df_display[column], errors="coerce").round(2)
    # Заголовки диапазона содержат номера туров, поэтому ищем их по префиксу.
    _count_cols = [c for c in df_display.columns
                   if c in ("Голы", "Ассисты", "Очки")
                   or c.startswith(("Голы ", "Ассисты ", "Очки "))]
    for column in _count_cols:
        df_display[column] = pd.to_numeric(df_display[column], errors="coerce").fillna(0).astype(int)
    st.markdown(f"<h2 style='margin-bottom: 16px;'>📊 Игроки на GW {next_gw}</h2>", unsafe_allow_html=True)
                
    # HTML-таблица с MarkStats-стилем
    import json
    df_json = df_display.to_json(orient='records', force_ascii=False)
    
    MS_CSS = """
    <style>

    .ms-table-container {
        overflow-x: auto;
        overflow-y: auto;
        max-height: 70vh;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        background: white;
    }
    .ms-table {
        /* 100% + проценты в <colgroup>: таблица занимает контейнер целиком
           и подстраивается под ширину окна, без пустой полосы справа. */
        width: 100%;
        border-collapse: collapse;
        /* auto, не fixed: при fixed браузер игнорирует min-width на th и
           сжимает колонки по процентам до обрезки имён. auto соблюдает
           и проценты, и минимумы — таблица занимает контейнер, но не уже
           суммы минимумов. */
        table-layout: auto;
        font-size: 13px;
        font-family: 'Inter', sans-serif !important;
    }
    .ms-table th {
        background: #F8FAFC;
        /* border-box: отступ входит в ширину колонки, а не добавляется
           сверх процентов из <col>. Иначе 13 колонок по 14px padding
           выталкивали таблицу на 182px за контейнер. */
        box-sizing: border-box;
        padding: 10px 6px;
        text-align: left;
        font-weight: 600;
        color: #475569;
        border-bottom: 2px solid #E2E8F0;
        border-right: 1px solid #E2E8F0;
        /* overflow:hidden обязателен: стрелка сортировки — отдельный <span>
           с nowrap, и без обрезки она выходила за границу последней
           колонки на 81px, растягивая scroll-width контейнера. Отсюда и
           была «лишняя» белая полоса справа. */
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        min-width: 0;
    }
    .ms-table th:last-child {
        border-right: none;
    }
    .ms-table th.sticky-col {
        background: #F8FAFC;
    }
    .ms-table th.sticky-col-2 {
        background: #F8FAFC;
    }
    .ms-table td {
        box-sizing: border-box;
        padding: 8px 6px;
        border-bottom: 1px solid #F1F5F9;
        border-right: 1px solid #F1F5F9;
        color: #0F172A;
        font-family: 'Inter', sans-serif !important;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .ms-table td:last-child {
        border-right: none;
    }
    /* Липкие колонки больше не нужны: проценты в <colgroup> гарантируют,
       что таблица занимает контейнер целиком и горизонтального скролла нет.
       А position:sticky на ячейках при table-layout:fixed расширял
       scroll-width контейнера на 81px — отсюда была «лишняя» белая полоса. */
    .ms-table td.sticky-col {
        font-weight: 600;
    }
    .ms-table tr {
        position: relative;
        transition: background-color 0.15s ease;
    }
    .ms-table tr:hover {
        background-color: #F1F5F9;
    }
    .ms-table tr:hover td.sticky-col,
    .ms-table tr:hover td.sticky-col-2 {
        background-color: #F1F5F9;
    }
    .ms-table tr::before {
        content: '';
        position: absolute;
        left: 0;
        top: 0;
        bottom: 0;
        width: 3px;
        background: #1E3A8A;
        opacity: 0;
        transition: opacity 0.15s ease;
    }
    .ms-table tr:hover::before {
        opacity: 1;
    }
    .ms-table td.mono {
        font-family: 'JetBrains Mono', monospace !important;
        font-variant-numeric: tabular-nums;
        text-align: right;
    }
    .ms-table td.spark-cell {
        text-align: right;
    }
    .spark-bar {
        height: 3px;
        background: #10B981;
        border-radius: 2px;
        margin-top: 4px;
    }
    /* Ширины колонок задаются <colgroup> при сборке таблицы. Здесь был
       хардкод min-width на 19 позиций: в сумме 1730px при контейнере
       1097px, поэтому таблица всегда уезжала за экран и требовала
       горизонтального скролла. */


    </style>
"""
    html_code = MS_CSS + """
    <div class="ms-table-container">
    <table class="ms-table">
    """
    
    # Заголовки.
    # Раньше это был хардкод списка заголовков, и каждая новая колонка ломала
    # сортировку: не попала в набор — значит, сортируется как строка, где
    # «9» больше «44». Теперь числовые наборы строятся из самих данных:
    # всё, что начинается с буквы — текст, остальное — число.
    _TEXT_HEADS = {"Имя", "Клуб", "Поз", "Соперник"}
    NUMERIC_COLS = {h for h in headers if h not in _TEXT_HEADS}
    # «Min.», «Голы» и т.п. бывают и с окном туров в заголовке.
    NUMERIC_COLS |= {h for h in headers
                     if h.startswith(("Min.", "Голы", "Ассисты", "Очки"))}
    SPARK_COLS = {h for h in headers
                  if h in ("1 GW", "5 GW", "6+", "10+",
                           "NPxG/90", "OPxA/90", "SPxA/90")}
    MAX_VALS = {"1 GW": 4.0, "5 GW": 4.0, "6+": 50, "10+": 20,
                "NPxG/90": 0.70, "OPxA/90": 0.40, "SPxA/90": 0.16}

    # Ширины задаются в процентах от контейнера, а не в пикселях: при
    # фиксированных px на узком окне (1366px) таблица не влезала и требовала
    # скролла, а на широком оставляла пустую полосу справа. Проценты решают
    # обе проблемы сразу — сумма всегда ровно 100%.
    # Проценты задают долю от контейнера, min-width — нижнюю границу, ниже
    # которой колонка не сжимается. Без минимума на узком окне (1366px)
    # имена превращались в «На…» и «B.F…». С ним таблица вместо обрезки
    # включает горизонтальный скролл — это меньшее зло.
    _COL_PCT = {
        "Имя": "17.0", "Клуб": "5.5", "Поз": "5.0", "Цена": "6.0",
        "Соперник": "8.5", "1 GW": "6.5", "5 GW": "6.5",
        "xG": "6.0", "xA": "6.0",
    }
    _COL_MIN = {
        "Имя": "132px", "Клуб": "42px", "Поз": "40px", "Цена": "48px",
        "Соперник": "66px", "1 GW": "52px", "5 GW": "52px",
        "xG": "46px", "xA": "46px",
    }
    # Сумма всех процентов должна быть ровно 100, иначе справа остаётся
    # полоса или появляется скролл. Фиксированные дают 67%, «Min.» берёт
    # 9% (четыре цифры), остальные три колонки — по 8%.
    _DEFAULT_PCT = "8.0"
    # min-width работает только на ячейках: <col> его игнорирует, поэтому
    # минимум ставится инлайном на <th>. Без него на узком окне имена
    # обрезались до «На…» и «B.F…».
    _COL_MIN = {
        "Имя": "132px", "Клуб": "42px", "Поз": "40px", "Цена": "48px",
        "Соперник": "66px", "1 GW": "52px", "5 GW": "52px",
        "xG": "46px", "xA": "46px",
    }
    _DEFAULT_MIN = "62px"
    html_code += "<colgroup>\n"
    for col in headers:
        w = _COL_PCT.get(col)
        if w is None:
            # Колонки с окном туров: «Min. 8–11», «Голы 8–11» и т.п.
            w = "9.0" if col.startswith("Min.") else _DEFAULT_PCT
        html_code += f'<col style="width:{w}%">\n'
    html_code += "</colgroup>\n"
    html_code += "<thead>\n<tr>\n"

    for i, col in enumerate(headers):
        sticky_class = ""
        if i == 0:
            sticky_class = "sticky-col"
        elif i == 1:
            sticky_class = "sticky-col-2"
        sort_type = "num" if col in NUMERIC_COLS else "str"
        mw = _COL_MIN.get(col)
        if mw is None:
            mw = "78px" if col.startswith("Min.") else _DEFAULT_MIN
        html_code += (
            f'<th class="{sticky_class}" data-sort="{sort_type}" data-col="{i}"'
            f' style="min-width:{mw}">{col} <span class="sort-icon">↕</span></th>\n'
        )

    html_code += "</tr>\n</thead>\n<tbody>\n"

    # Данные
    opponents_data = df_work["opponents_5gw"].tolist() if "opponents_5gw" in df_work.columns else []
    data = json.loads(df_json)
    for row_idx, row in enumerate(data):
        html_code += "<tr>\n"
        for i, col in enumerate(headers):
            val = row.get(col, "")
            sticky_class = ""
            mono_class = ""
            spark_class = ""

            if i == 0:
                sticky_class = "sticky-col"
            elif i == 1:
                sticky_class = "sticky-col-2"

            if col in NUMERIC_COLS:
                mono_class = "mono"

            try:
                raw = float(str(val).replace("£", "").replace("m", "").replace("%", "").replace("—", "").strip())
            except (ValueError, TypeError):
                raw = val
            if isinstance(raw, float) and pd.isna(raw):
                # Пустая ячейка не должна сортироваться как строка «nan».
                raw = -1e9

            if col in SPARK_COLS:
                spark_class = "spark-cell"
                max_val = MAX_VALS.get(col, 1)
                try:
                    num_val = float(val) if val != "—" else 0
                    pct = min(100, max(6, (num_val / max_val) * 100))
                    # Цветовая логика: для сложности - инвертированная (меньше = лучше)
                    if col in ("1 GW", "5 GW"):
                        if num_val <= 2.0:
                            bar_color = "#10B981"  # зелёный (хорошо)
                        elif num_val <= 3.0:
                            bar_color = "#F59E0B"  # жёлтый (средне)
                        else:
                            bar_color = "#EF4444"  # красный (плохо)
                    else:
                        # Для остальных: больше = лучше
                        if num_val >= max_val * 0.7:
                            bar_color = "#059669"  # тёмно-зелёный (очень хорошо)
                        elif num_val >= max_val * 0.4:
                            bar_color = "#10B981"  # зелёный (хорошо)
                        elif num_val >= max_val * 0.2:
                            bar_color = "#F59E0B"  # жёлтый (средне)
                        else:
                            bar_color = "#EF4444"  # красный (плохо)
                    # Для колонки 5 GW добавляем data-calendar
                    calendar_attr = ""
                    if col == "5 GW" and row_idx < len(opponents_data):
                        calendar_attr = f' data-calendar="{opponents_data[row_idx]}" style="cursor: pointer;"'
                    html_code += f'<td class="{sticky_class} {mono_class} {spark_class}" data-value="{num_val}"{calendar_attr}>{val}<div class="spark-bar" style="width: {pct}%; background: {bar_color}"></div></td>\n'
                except (ValueError, TypeError):
                    html_code += f'<td class="{sticky_class} {mono_class}" data-value="0">{val}</td>\n'
            else:
                html_code += f'<td class="{sticky_class} {mono_class}" data-value="{raw}">{val}</td>\n'

        html_code += "</tr>\n"

    html_code += """</tbody>
</table>
</div>
<script>
document.querySelectorAll('.ms-table th').forEach(function(th) {
    th.addEventListener('click', function() {
        var table = th.closest('table');
        var tbody = table.querySelector('tbody');
        var rows = Array.from(tbody.querySelectorAll('tr'));
        var dir = th.getAttribute('data-dir') === 'asc' ? 'desc' : 'asc';
        table.querySelectorAll('th').forEach(function(h) {
            h.removeAttribute('data-dir');
            var ic = h.querySelector('.sort-icon');
            if (ic) ic.textContent = '↕';
        });
        th.setAttribute('data-dir', dir);
        var icon = th.querySelector('.sort-icon');
        if (icon) icon.textContent = dir === 'asc' ? '↑' : '↓';
        var type = th.getAttribute('data-sort');
        var idx = parseInt(th.getAttribute('data-col'));
        rows.sort(function(a, b) {
            var va = a.children[idx].getAttribute('data-value');
            var vb = b.children[idx].getAttribute('data-value');
            if (type === 'num') {
                va = parseFloat(va) || 0;
                vb = parseFloat(vb) || 0;
                return dir === 'asc' ? va - vb : vb - va;
            } else {
                return dir === 'asc' ? String(va).localeCompare(String(vb)) : String(vb).localeCompare(String(va));
            }
        });
        rows.forEach(function(r) { tbody.appendChild(r); });
    });
});
</script>

<!-- Popup для календаря -->
<div id="calendar-popup" style="display: none; position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%); background: white; border: 1px solid #E2E8F0; border-radius: 8px; padding: 16px; box-shadow: 0 4px 12px rgba(0,0,0,0.15); z-index: 1000; max-width: 400px;">
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
        <strong style="font-size: 14px; color: #0F172A;">Календарь 5 GW</strong>
        <button id="calendar-close-btn" style="background: none; border: none; font-size: 20px; cursor: pointer; color: #64748B; line-height: 1;">&times;</button>
    </div>
    <div id="calendar-content" style="font-size: 13px; line-height: 1.8; color: #334155;"></div>
</div>
<div id="calendar-backdrop" style="display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.3); z-index: 999; pointer-events: none;"></div>

<script>
(function() {
    var popup = document.getElementById('calendar-popup');
    var backdrop = document.getElementById('calendar-backdrop');
    var closeBtn = document.getElementById('calendar-close-btn');
    
    function closePopup() {
        popup.style.display = 'none';
        backdrop.style.display = 'none';
        backdrop.style.pointerEvents = 'none';
    }
    
    function openPopup(calendar) {
        document.getElementById('calendar-content').innerHTML = calendar.replace(/;/g, '<br>');
        popup.style.display = 'block';
        backdrop.style.display = 'block';
        backdrop.style.pointerEvents = 'auto';
    }
    
    // Закрытие по кнопке
    closeBtn.addEventListener('click', function(e) {
        e.stopPropagation();
        closePopup();
    });
    
    // Закрытие по клику на backdrop
    backdrop.addEventListener('click', closePopup);
    
    // Закрытие по Escape
    document.addEventListener('keydown', function(e) {
        if (e.key === 'Escape') closePopup();
    });
    
    // Клик по ячейкам с календарём
    document.addEventListener('click', function(e) {
        var td = e.target.closest('td[data-calendar]');
        if (td) {
            e.stopPropagation();
            var calendar = td.getAttribute('data-calendar');
            openPopup(calendar);
        }
    });
})();
</script>"""

    components.html(html_code, height=750)
    
    # Карта пояснений
    st.markdown("""
    <div style="margin-top: 12px; padding: 12px 16px; background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 8px; font-size: 11px; color: #475569; line-height: 1.6;">
        <strong style="color: #0F172A;">Метрики MarkStats per-90:</strong>
        <span style="margin-left: 8px;">NPxG/90 — Non-Penalty xG на 90 минут</span>
        <span style="margin-left: 8px;">OPxA/90 — Open-Play xA на 90 минут</span>
        <span style="margin-left: 8px;">SPxA/90 — Set-Piece xA на 90 минут</span>
        <span style="margin-left: 16px; color: #94A3B8;">↕ — клик по заголовку для сортировки</span>
    </div>
    """, unsafe_allow_html=True)

with tab_fc:
    # Прогноз на целевой тур: только предиктивные колонки, отсортировано по xP.
    # В отличие от «Статистики» здесь нет фактических цифр сезона — чтобы
    # выбор состава не смешивался с тем, что игрок уже набрал.
    st.header(f"🔮 Прогноз на GW {next_gw}")
    df_fc = out_sorted.copy()
    fc_cols = [
        "web_name", "team_short", "position", "price", "next_opponent",
        "fixture_difficulty", "difficulty_5gw",
        "sq_xP_gw", "sq_p_ge_6", "sq_p_ge_10",
        "NPxG_per90", "OPxA_per90", "SPxA_per90",
    ]
    fc_headers = [
        "Имя", "Клуб", "Поз", "Цена", "Соперник",
        "1 GW", "5 GW",
        "xP", "6+", "10+",
        "NPxG/90", "OPxA/90", "SPxA/90",
    ]
    missing_fc = [c for c in fc_cols if c not in df_fc.columns]
    if missing_fc:
        st.error(f"В данных нет колонок для прогноза: {missing_fc}")
    else:
        df_fc_disp = df_fc[fc_cols].copy()
        df_fc_disp.columns = fc_headers
        df_fc_disp["Цена"] = df_fc_disp["Цена"].apply(fmt_price)
        for column in ["1 GW", "5 GW", "xP",
                       "NPxG/90", "OPxA/90", "SPxA/90"]:
            df_fc_disp[column] = pd.to_numeric(df_fc_disp[column], errors="coerce").round(2)
        for column in ["6+", "10+"]:
            df_fc_disp[column] = (
                pd.to_numeric(df_fc_disp[column], errors="coerce") * 100.0
            ).round(1)
        # Пересортировка внутри вкладки: xP по убыванию, пустые — в конце.
        df_fc_disp = df_fc_disp.sort_values("xP", ascending=False, na_position="last")
        st.caption(
            f"xP — ожидаемые очки Sideline Quant на GW {next_gw}. "
            "«1 GW» и «5 GW» — сложность ближайшего соперника и следующих "
            "пяти туров (меньше = легче). «6+» и «10+» — вероятность набрать "
            "6 и 10 очков и больше, %."
        )
        st.dataframe(df_fc_disp, width='stretch', hide_index=True)

        # Продвинутая статистика: качество игры, а не набранные очки. Объяснение
        # нужно прямо здесь — иначе аббревиатуры читаются как шум.
        st.caption(
            "**NPxG/90** — ожидаемые голы без пенальти на 90 минут: объём и "
            "качество создаваемого, а не удача. **OPxA/90** — ожидаемые "
            "ассисты из открытой игры на 90 минут. **SPxA/90** — ожидаемые "
            "ассисты со стандартов (угловые, штрафные) на 90 минут. "
            f"Пустая ячейка — нет данных MarkStats ({int(df_fc_disp['NPxG/90'].isna().sum())} "
            f"из {len(df_fc_disp)} игроков), это не ноль."
        )

    # Из чего складывается xP. Число без разложения нельзя проверить глазами:
    # непонятно, тащит ли игрока один гол или надёжный выход на поле. Здесь
    # компоненты лежат рядом, и видно, на чём именно держится прогноз.
    _xp_comp_path = DATA_DIR / "xp" / f"gw{next_gw:02d}.csv"
    _comp_cols = [
        ("xp_goals", "Голы"), ("xp_assists", "Ассисты"),
        ("xp_cs", "Сухие"), ("xp_saves", "Сейвы"),
        ("xp_defcon", "Defcon"), ("xp_bonus", "Бонус"),
        ("xp_app", "Выход"), ("xp_conceded", "Пропущ."),
        ("xp_cards", "Карточки"),
    ]
    if _xp_comp_path.exists():
        _comp_df = pd.read_csv(_xp_comp_path, encoding="utf-8-sig")
        _have_comp = [c for c, _ in _comp_cols if c in _comp_df.columns]
        if _have_comp and "xP" in _comp_df.columns:
            with st.expander("Из чего складывается xP"):
                st.caption(
                    "Разложение прогноза по компонентам. Сумма компонентов "
                    "и есть xP — если она расходится с таблицей выше, значит "
                    "источники разные, и это надо видеть."
                )
                _show = _comp_df.dropna(subset=["xP"]).sort_values(
                    "xP", ascending=False
                ).head(15)
                _rows = []
                for _, _r in _show.iterrows():
                    _row = {"Игрок": _r.get("web_name"),
                            "Клуб": _r.get("team"),
                            "Поз": _r.get("pos")}
                    for _c, _label in _comp_cols:
                        if _c in _show.columns:
                            _v = _r.get(_c)
                            _row[_label] = (f"{_v:+.2f}"
                                            if pd.notna(_v) and abs(_v) >= 0.005
                                            else "·")
                    _row["xP"] = f"{_r['xP']:.2f}"
                    _rows.append(_row)
                st.dataframe(pd.DataFrame(_rows), width="stretch",
                             hide_index=True)
                st.caption(
                    "Игроки без продвинутой статистики MarkStats в этот "
                    "список не попадают: их xP пуст, а не ноль."
                )

with tab_plan:
    # Вкладка отвечает на пять разных вопросов, и раньше все они лежали
    # одним свитком из девяти разделов: чтобы понять, что делать, надо было
    # дочитать до конца. Теперь вопросы разведены по под-вкладкам, а общий
    # контекст (деньги, трансферы, легальность состава) вынесен наверх и
    # виден всегда, чем бы ты ни занимался.
    _PLAN_SECTIONS = [
        "✅ Расстановка",
        "🧩 Слабые места",
        "🔁 Трансферы",
        "🎖 Капитан",
        "📅 Календарь",
    ]
    st.markdown("#### 🎯 План на 5 туров")

    try:
        import sys as _sys
        if str(ROOT) not in _sys.path:
            _sys.path.insert(0, str(ROOT))
        from tools import horizon as _horizon
        from tools import squad as _squad
        from tools import weaknesses as _weak
        from tools import replacements as _repl
        from tools import personal_config as _pcfg
        from tools import captain as _cap
        from tools import captaincy as _capm
        from tools import fixture_calendar as _fcal
        from tools import slump_fix as _sfix
        from tools import lineup as _lu

        def _fmt_formation(form):
            """Формация в привычном виде: 3-4-3."""
            if not form:
                return "—"
            return f"{form['DEF']}-{form['MID']}-{form['FWD']}"

        _cfg = _pcfg.load_config(ROOT / "config" / "personal.json")
        _hz_gws = int(_cfg.get("horizon_gws") or 5)

        _xp_path = DATA_DIR / "xp" / f"gw{next_gw:02d}.csv"
        if not _xp_path.exists():
            st.warning(f"Нет расчёта xP для GW{next_gw}. Дождись прогона робота.")
        else:
            _xp_df = pd.read_csv(_xp_path, encoding="utf-8-sig")
            _as_of = None
            _lam_path = DATA_DIR / "xp" / f"gw{next_gw:02d}.lambda.json"
            if _lam_path.exists():
                try:
                    _lam = json.loads(_lam_path.read_text(encoding="utf-8-sig"))
                    if _lam.get("lam_source") == "matches_as_of_deadline":
                        _as_of = _lam.get("lam_as_of")
                except (OSError, ValueError):
                    _as_of = None

            _per_gw, _summary, _hmeta = _horizon.build_horizon(
                DATA_DIR, _xp_df, next_gw, _hz_gws, as_of_utc=_as_of
            )

            if _summary.empty:
                st.warning("Не удалось посчитать горизонт: нет календаря или ставок.")
            else:
                _state = _squad.build_squad(DATA_DIR, _xp_df)
                if _state.get("error"):
                    st.error(_state["error"])
                else:
                    # --- Состояние команды: однострочный контекст ---
                    # Метрики занимали целый экран ради четырёх чисел и
                    # сдвигали ответ вниз. Одной строки текста хватает:
                    # цифры те же, а горизонта они почти не тратят.
                    _ft = _state.get("fts")
                    if _ft is None:
                        _manual_ft = st.number_input(
                            "Свободных трансферов сейчас", min_value=0,
                            max_value=5, value=1, step=1,
                            key="manual_ft",
                        )
                        _state["fts"] = int(_manual_ft)
                        _ft = _state["fts"]

                    # Легальность состава показывает только нарушение:
                    # «всё в порядке» в этом месте — шум, а не новость.
                    _limits = _squad.check_limits(_state["players"], _state["rules"])

                    # ================= ПОДСЧЁТ =================
                    # Всё считается до навигации: строка статуса у каждой
                    # под-вкладки — это результат, и он должен быть известен
                    # раньше, чем пользователь выберет, куда идти.
                    _gw_now = int(_per_gw["gw"].min())

                    _lu_players = []
                    _lu_mult = {}
                    _now_xp = _per_gw[
                        _per_gw["gw"] == _gw_now
                    ].set_index("fpl_id")["xp"]
                    for _p in _state["players"]:
                        _lu_players.append({
                            "fpl_id": _p["fpl_id"],
                            "web_name": _p["web_name"],
                            "pos": _p["pos"],
                            "xp": float(_now_xp.get(_p["fpl_id"], 0.0)),
                        })
                        _lu_mult[_p["fpl_id"]] = _p.get("multiplier") or 0

                    _cmp = _lu.compare_to_current(_lu_players, _lu_mult)

                    # Потери копятся каждый тур, поэтому показываем итог
                    # по всему горизонту, а не только текущий тур.
                    _loss_total = 0.0
                    _loss_rows = []
                    for _g in sorted(_per_gw["gw"].unique()):
                        _gx = _per_gw[_per_gw["gw"] == _g].set_index(
                            "fpl_id")["xp"]
                        _pl = [
                            {"fpl_id": _p["fpl_id"], "pos": _p["pos"],
                             "xp": float(_gx.get(_p["fpl_id"], 0.0))}
                            for _p in _state["players"]
                        ]
                        _r = _lu.compare_to_current(_pl, _lu_mult)
                        if _r:
                            _loss_total += _r["gain"]
                            _loss_rows.append({
                                "Тур": f"GW{_g}",
                                "Сейчас": f"{_r['current_total']:.2f}",
                                "Лучшая": f"{_r['best_total']:.2f}",
                                "Потери": f"{_r['gain']:+.2f}",
                            })

                    # Слабые места и сделки нужны ещё и разделу «Трансферы»:
                    # они строятся на тех же находках.
                    _findings = _weak.diagnose(_state, _summary, _per_gw)
                    _sm = _weak.summarise(_findings)
                    _cands = _repl.build_candidates(_state, _summary, _cfg)
                    _plan, _plan_note = _repl.plan_transfers(
                        _findings, _state, _per_gw, _cands, _cfg
                    )
                    _cap_plan, _cap_note = _cap.build_captain_plan(
                        _state, _per_gw, _hz_gws, _cfg,
                        ceilings=_cap.load_ceilings(DATA_DIR),
                    )
                    # Дифференциалам нужен ownership, которого нет в xp-файле:
                    # он лежит в bootstrap. Добавляем здесь, чтобы модуль
                    # tools/captaincy.py не знал про формат дашборда.
                    _xp_own = _xp_df.copy()
                    if "selected_by_percent_num" in merged.columns:
                        _xp_own["ownership"] = _xp_own["fpl_id"].map(
                            merged.set_index("id")["selected_by_percent_num"]
                        )
                    if "price" in merged.columns:
                        _xp_own["price"] = _xp_own["fpl_id"].map(
                            merged.set_index("id")["price"]
                        )
                    _slumps, _slump_note = _fcal.find_slumps(
                        _state, _per_gw, _hz_gws
                    )
                    _hard = _fcal.weakest_gameweeks(_state, _per_gw, _hz_gws)

                    # ================= НАВИГАЦИЯ =================
                    # Под-вкладки не должны прятать новость: у каждой свой
                    # итог одной строкой, и он виден до перехода внутрь.
                    _sec_gain = _cmp["gain"] if _cmp else 0.0
                    _sec_free = sum(1 for _p in _plan if _p["within_fts"])
                    _sec_hit = sum(
                        1 for _p in _plan
                        if not _p["within_fts"] and _p["worth_hit"]
                    )
                    _sec_worst = _sm.iloc[0]["худшее"] if not _sm.empty else "—"
                    _sec_status = {
                        _PLAN_SECTIONS[0]: (
                            f"−{_sec_gain:.2f} xP" if _sec_gain > 0.01
                            else "оптимальна"
                        ),
                        _PLAN_SECTIONS[1]: (
                            f"{len(_sm)} · {_sec_worst}" if len(_sm)
                            else "чисто"
                        ),
                        _PLAN_SECTIONS[2]: (
                            f"✅{_sec_free} 💰{_sec_hit}"
                            if _plan else "нечего менять"
                        ),
                        _PLAN_SECTIONS[3]: (
                            f"{_cap_plan[0]['captain']} в GW{next_gw}"
                            if _cap_plan else "нет"
                        ),
                        _PLAN_SECTIONS[4]: (
                            f"{len(_slumps)} серий" if _slumps
                            else "ровный"
                        ),
                    }
                    _plan_section = st.segmented_control(
                        "Раздел плана",
                        _PLAN_SECTIONS,
                        default=_PLAN_SECTIONS[0],
                        format_func=lambda _s: (
                            f"{_s} · {_sec_status.get(_s, '')}"
                        ),
                        key="plan_section",
                        label_visibility="collapsed",
                        width="stretch",
                    ) or _PLAN_SECTIONS[0]

                    st.caption(
                        f"GW{next_gw}–GW{next_gw + _hz_gws - 1} · "
                        f"банк **{_state['bank']:.1f}m** · "
                        f"стоимость **{_state['value']:.1f}m** · "
                        f"свободных трансферов **{_ft}** · "
                        f"{_state.get('ft_note')}"
                    )
                    if _limits:
                        st.error("Состав нарушает правила: " + "; ".join(_limits))

                    # ================= РАССЧЁТНЫЕ РАЗДЕЛЫ =================
                    # --- Расстановка: кто должен быть в основе ---
                    if _plan_section == _PLAN_SECTIONS[0]:
                        st.caption(
                            "Единственная правка, которая даёт очки "
                            "бесплатно: состав уже куплен, менять надо только "
                            "порядок до дедлайна."
                        )

                        if _cmp is None:
                            st.caption("Расстановку не посчитать: нет состава.")
                        elif _cmp["gain"] <= 0.01:
                            st.success(
                                "Расстановка оптимальна: сильнейшие "
                                "уже в основе."
                            )
                        else:
                            st.warning(
                                f"Расстановка теряет **{_cmp['gain']:.2f} очка** "
                                f"в GW{_gw_now} по сравнению с лучшей: "
                                f"сейчас {_cmp['current_total']:.2f}, "
                                f"лучшая {_cmp['best_total']:.2f}. "
                                f"Формация {_fmt_formation(_cmp['formation'])}."
                            )
                            if _loss_total > _cmp["gain"] + 0.01:
                                st.caption(
                                    f"За весь горизонт — **{_loss_total:.2f} "
                                    f"очка**, если ничего не менять."
                                )

                            _fix_rows = []
                            _sw = _cmp["swaps"]
                            for _p in _sw["pairs"]:
                                _fix_rows.append({
                                    "Поднять в основу": _p["up"]["web_name"],
                                    "Поз": _p["up"]["pos"],
                                    "xP": f"{_p['up']['xp']:.2f}",
                                    "На скамейку": _p["down"]["web_name"],
                                    "Поз ": _p["down"]["pos"],
                                    "xP ": f"{_p['down']['xp']:.2f}",
                                })
                            # Игроки без пары по позиции — их не меняют местами
                            # напрямую, но они всё равно входят в лучшую основу.
                            for _u in _sw["left_up"]:
                                _fix_rows.append({
                                    "Поднять в основу": _u["web_name"],
                                    "Поз": _u["pos"],
                                    "xP": f"{_u['xp']:.2f}",
                                    "На скамейку": "—",
                                    "Поз ": "—",
                                    "xP ": "—",
                                })
                            for _d in _sw["left_down"]:
                                _fix_rows.append({
                                    "Поднять в основу": "—",
                                    "Поз": "—",
                                    "xP": "—",
                                    "На скамейку": _d["web_name"],
                                    "Поз ": _d["pos"],
                                    "xP ": f"{_d['xp']:.2f}",
                                })
                            if _fix_rows:
                                st.dataframe(
                                    pd.DataFrame(_fix_rows), width="stretch",
                                    hide_index=True,
                                )
                            with st.expander("Потери по турам"):
                                st.dataframe(
                                    pd.DataFrame(_loss_rows), width="stretch",
                                    hide_index=True,
                                )
                            st.caption(
                                "Расстановка меняется перед дедлайном без "
                                "трансфера: это единственная правка, которая "
                                "даёт очки бесплатно."
                            )

                    # --- Слабые места ---
                    if _plan_section == _PLAN_SECTIONS[1]:
                        st.caption(
                            "Что мешает составу набирать очки: форма, минуты, "
                            "календарь, цена. Строки отсортированы по весу, "
                            "сверху — самое дорогое."
                        )
                        if _sm.empty:
                            st.success("Явных слабых мест не найдено.")
                        else:
                            _sev_color = {
                                "критично": "🔴", "важно": "🟠",
                                "внимание": "🟡"
                            }
                            _sm_show = _sm.copy()
                            _sm_show.insert(
                                0, "", _sm_show["худшее"].map(
                                    lambda s: _sev_color.get(s, "•")
                                )
                            )
                            _sm_show = _sm_show.rename(columns={
                                "player": "Игрок", "team": "Клуб", "pos": "Поз",
                                "price": "Цена", "проблем": "Проблем",
                                "худшее": "Худшее", "причины": "Что не так",
                            })
                            _sm_show = _sm_show.drop(columns=["вес"])
                            st.dataframe(
                                _sm_show, width="stretch", hide_index=True
                            )

                        # --- Разбор по игроку ---
                        if _findings:
                            _names = _sm["player"].tolist()
                            _pick = st.selectbox(
                                "Разобрать игрока и подобрать замену", _names,
                                key="plan_player",
                            )
                            _mine = [
                                f for f in _findings
                                if f["player"] == _pick
                            ]
                            for _f in _mine:
                                st.markdown(
                                    f"- **{_f['severity']}** · {_f['kind']}: "
                                    f"{_f['detail']}"
                                )

                            _target = next(
                                (f for f in _mine if f.get("fpl_id")), None
                            )
                            if _target:
                                _variants, _note = _repl.replacements_for(
                                    _target, _state, _per_gw, _cands, _cfg
                                )
                                st.caption(_note)
                                if _variants:
                                    _vf = pd.DataFrame(
                                        _variants
                                    ).rename(columns={
                                        "web_name": "Игрок", "team": "Клуб",
                                        "pos": "Поз", "price": "Цена",
                                        "xp_horizon": f"xP за {_hz_gws} туров",
                                        "delta": "Прирост xP",
                                        "affordable": "Хватает денег",
                                    })
                                    _vf = _vf.drop(columns=["fpl_id"])
                                    st.dataframe(_vf, width="stretch",
                                                 hide_index=True)
                                else:
                                    st.info("Легальных вариантов замены нет.")

                    # --- План трансферов ---
                    if _plan_section == _PLAN_SECTIONS[2]:
                        st.caption(
                            "Сделки по убыванию прироста. Прирост считается "
                            "через лучшую основу: покупка, которая сядет на "
                            "скамейку, честно показывает ноль."
                        )
                        st.caption(_plan_note)
                        _plan_rows = []
                        for _p in _plan:
                            _fd = _p["finding"]
                            _best = _p["variants"][0] if _p["variants"] else None
                            if _p["within_fts"]:
                                _verdict = "свободный"
                            elif _p["worth_hit"]:
                                _verdict = "окупает −4"
                            else:
                                _verdict = "не окупает −4"
                            _plan_rows.append({
                                "": "✅" if _p["within_fts"] else (
                                    "💰" if _p["worth_hit"] else "⏸"
                                ),
                                "#": _p["priority"],
                                "Продать": _fd["player"],
                                "Причина": _fd["kind"],
                                "Купить": _best["web_name"] if _best else "—",
                                "Цена": (f"{_best['price']:.1f}m"
                                         if _best else "—"),
                                "xP за тур": (f"{_p['delta_per_gw']:+.2f}"
                                              if _best else "—"),
                                "Штраф": (f"−{_p['hit_cost']}"
                                          if _p["hit_cost"] else "0"),
                                "Чистыми": (f"{_p['net']:+.2f}"
                                            if _best else "—"),
                                "Вердикт": _verdict,
                            })
                        st.dataframe(
                            pd.DataFrame(_plan_rows), width="stretch",
                            hide_index=True,
                        )
                        st.caption(
                            "✅ — укладывается в свободные трансферы · "
                            "💰 — сверх свободных, но прирост перекрывает −4 · "
                            "⏸ — не окупает штраф, ждёт следующего тура."
                        )

                        # --- Запреты ---
                        _excluded = _repl.excluded_report(_cands, _cfg)
                        if _excluded:
                            st.caption(
                                "Исключены из рекомендаций по твоим "
                                "настройкам: " + ", ".join(_excluded)
                                + " · правится в config/personal.json"
                            )

                    # --- Капитан по турам ---
                    if _plan_section == _PLAN_SECTIONS[3] and not _cap_plan:
                        st.info(_cap_note)
                    elif _plan_section == _PLAN_SECTIONS[3]:
                        st.caption(
                            "Капитан выбирается по среднему xP, но рядом "
                            "показан потолок (90-й процентиль): игрок с "
                            "высоким средним и низким потолком — ловушка."
                        )
                        st.caption(_cap_note)
                        _cap_rows = []
                        for _c in _cap_plan:
                            _cap_rows.append({
                                "Тур": f"GW{_c['gw']}",
                                "Капитан": _c["captain"],
                                "xP": f"{_c['captain_xp']:.2f}",
                                "Потолок": (f"{_c['captain_p90']:.0f}"
                                            if _c.get("captain_p90")
                                            else "—"),
                                "Вице": _c["vice"] or "—",
                                "xP вице": (f"{_c['vice_xp']:.2f}"
                                            if _c["vice_xp"] else "—"),
                                "Разрыв": f"{_c['gap']:.2f}",
                                "Уверенность": _c["confidence"],
                                "Почему": _c["reason"],
                            })
                        st.dataframe(
                            pd.DataFrame(_cap_rows), width="stretch",
                            hide_index=True,
                        )
                        _cap_sum = _cap.captain_summary(_cap_plan)
                        _cc1, _cc2, _cc3 = st.columns(3)
                        _cc1.metric("Капитан за горизонт",
                                    f"{_cap_sum['rotating_total']:.1f}")
                        _cc2.metric(
                            f"Один капитан ({_cap_sum['fixed_best']})",
                            f"{_cap_sum['fixed_total']:.1f}",
                        )
                        _cc3.metric("Выигрыш ротации",
                                    f"{_cap_sum['gain']:+.2f}")
                        if _cap_sum["gain"] <= 0.5:
                            st.caption(
                                "Ротация почти ничего не даёт — можно "
                                "поставить одного капитана на весь горизонт "
                                "и не думать об этом."
                            )

                        # --- Толпа и дифференциалы ---
                        # Капитан — это не только «сколько наберёт», но и «что
                        # потеряю, если угадаю один, а поле угадает другого».
                        # Без ownership решение о риске невозможно.
                        st.markdown("**Капитан толпы**")
                        _own_col = "selected_by_percent_num"
                        if _own_col in _summary.columns and _cap_plan:
                            _own_df = _summary.dropna(
                                subset=["sq_xP_gw", _own_col]
                            )
                            if not _own_df.empty:
                                _crowd = _own_df.sort_values(
                                    _own_col, ascending=False
                                ).iloc[0]
                                _mine = _cap_plan[0]
                                if _crowd["web_name"] == _mine["captain"]:
                                    st.caption(
                                        f"Модель согласна с полем: "
                                        f"**{_crowd['web_name']}** — "
                                        f"{_crowd[_own_col]:.0f}% взяли, "
                                        f"{_crowd['sq_xP_gw']:.2f} xP."
                                    )
                                else:
                                    _diff_xp = (_mine["captain_xp"]
                                                - _crowd["sq_xP_gw"])
                                    st.caption(
                                        f"Поле ставит **{_crowd['web_name']}** "
                                        f"({_crowd[_own_col]:.0f}%), "
                                        f"модель — **{_mine['captain']}** "
                                        f"({_mine['captain_xp']:.2f} против "
                                        f"{_crowd['sq_xP_gw']:.2f} xP, "
                                        f"разница {_diff_xp:+.2f}). "
                                        + (
                                            "Ставка против поля: угадаете — "
                                            "отыграете, ошибётесь — "
                                            "потеряете вдвойне."
                                            if _diff_xp > 0
                                            else "Модель не видит выигрыша "
                                                 "в ставке против поля."
                                        )
                                    )

                        # Дифференциалы: очки там, где их мало кто ищет.
                        # Считается тем же модулем, что и в tools/captaincy.py,
                        # поэтому цифры совпадают с CLI.
                        st.markdown("**Дифференциалы — очки мимо поля**")
                        st.caption(
                            "Diff Score = xP × (1 − ownership) × P(start). "
                            "Высокий счёт у игрока, которого почти никто не "
                            "взял: его очки отыгрывают место в мини-лиге."
                        )
                        _diff = _capm.differentials(
                            _xp_own, max_ownership=20.0,
                            min_p_start=0.5, top_n=8,
                        )
                        if _diff.empty:
                            st.info(
                                "Под порог (ownership ≤ 20%, "
                                "P(start) ≥ 0.5) никто не попал."
                            )
                        else:
                            _d_rows = []
                            for _, _d in _diff.iterrows():
                                _d_rows.append({
                                    "Игрок": _d["web_name"],
                                    "Клуб": _d["team"],
                                    "Поз": _d["pos"],
                                    "Соперник": _d["opponents"],
                                    "xP": f"{_d['xP']:.2f}",
                                    "P(старт)": f"{_d['p_start']:.0%}",
                                    "Взяли": f"{_d['ownership']:.1f}%",
                                    "Цена": f"£{_d['price']:.1f}m",
                                    "Diff": f"{_d['diff_score']:.2f}",
                                })
                            st.dataframe(
                                pd.DataFrame(_d_rows), width="stretch",
                                hide_index=True,
                            )

                    # --- Календарь ---
                    # Таблица по турам остаётся на первом экране раздела:
                    # по ней видно, откуда берутся и провалы, и провальные туры.
                    if _plan_section == _PLAN_SECTIONS[4]:
                        st.caption(
                            f"xP состава по турам. Справа — провалы календаря: "
                            f"серии, где игрок теряет относительно своей нормы."
                        )
                        _cal = _summary[
                            _summary["fpl_id"].isin(
                                [p["fpl_id"] for p in _state["players"]]
                            )
                        ].sort_values("xp_horizon", ascending=False)
                        _cal_cols = [
                            c for c in _cal.columns if c.startswith("xp_gw")
                        ]
                        _cal_show = _cal[
                            ["web_name", "team", "pos"] + _cal_cols
                            + ["xp_horizon"]
                        ].rename(columns={
                            "web_name": "Игрок", "team": "Клуб", "pos": "Поз",
                            "xp_horizon": "Всего",
                        })
                        st.dataframe(
                            _cal_show.round(2), width="stretch",
                            hide_index=True,
                        )

                        # --- Провалы календаря и окно замены ---
                        st.markdown("**Где календарь проседает**")
                        st.caption(_slump_note)
                        if _slumps:
                            _sl_rows = []
                            for _s in _slumps:
                                _opps = ", ".join(
                                    f"GW{g['gw']} "
                                    f"{'д' if g['is_home'] else 'г'} {g['opp']}"
                                    for g in _s["gws"]
                                )
                                _sl_rows.append({
                                    "Игрок": _s["player"],
                                    "Туры": (f"GW{_s['start_gw']}–"
                                             f"{_s['end_gw']}"),
                                    "Длина": _s["length"],
                                    "Норма xP": f"{_s['avg_xp']:.2f}",
                                    "Потеря": f"{_s['lost']:.2f}",
                                    "Успеть до": f"GW{_s['sell_before_gw']}",
                                    "Решение": _s["verdict"],
                                    "Матчи": _opps,
                                })
                            st.dataframe(
                                pd.DataFrame(_sl_rows), width="stretch",
                                hide_index=True,
                            )

                        _windows, _win_note = _fcal.slump_windows(
                            _slumps, _state.get("fts")
                        )
                        if _windows:
                            st.caption(_win_note)
                            for _w in _windows:
                                st.markdown(
                                    f"- **до GW{_w['gw']}** — "
                                    + ", ".join(_w["players"])
                                    + " (суммарная потеря "
                                    f"{_w['total_lost']:.2f} xP)"
                                )
                        else:
                            st.info(
                                "Серий, ради которых стоит тратить трансфер, "
                                "нет. Календарь ровный — переждать дешевле, "
                                "чем менять."
                            )

                        # Самые тяжёлые туры для команды целиком.
                        if _hard:
                            st.markdown("**Самые тяжёлые туры для команды**")
                            _hd_rows = []
                            for _h in _hard:
                                _hd_rows.append({
                                    "Тур": f"GW{_h['gw']}",
                                    "xP состава": f"{_h['total_xp']:.1f}",
                                    "К среднему": f"{_h['vs_average']:+.2f}",
                                    "Тянут вниз": ", ".join(
                                        f"{x['player']} ({x['xp']:.1f})"
                                        for x in _h["hardest"]
                                    ),
                                })
                            st.dataframe(
                                pd.DataFrame(_hd_rows), width="stretch",
                                hide_index=True,
                            )

                            # --- Кого купить под провальный тур ---
                            st.markdown(
                                f"**Кем усилить GW{_hard[0]['gw']}**"
                            )
                            st.caption(
                                "Кандидаты оцениваются по этому туру и по "
                                "остатку горизонта: игрок, который блеснёт "
                                "один раз, перенесёт проблему дальше."
                            )
                            _fix, _fix_note = _sfix.best_replacement_for_week(
                                _state, _per_gw, _hard[0]["gw"],
                                limit=5, config=_cfg,
                            )
                            st.caption(_fix_note)
                            if _fix:
                                _fx_rows = [{
                                    "Игрок": x["web_name"],
                                    "Клуб": x["team"],
                                    "Поз": x["pos"],
                                    f"xP в GW{_hard[0]['gw']}": (
                                        f"{x['xp_target']:.2f}"
                                    ),
                                    "Матч": (f"{'д' if x['is_home'] else 'г'} "
                                             f"{x['opp']}"),
                                } for x in _fix]
                                st.dataframe(
                                    pd.DataFrame(_fx_rows), width="stretch",
                                    hide_index=True,
                                )

                        # Замены под конкретные провалы игроков.
                        _slump_plans, _sp_note = _sfix.plan_for_slumps(
                            _slumps, _state, _per_gw,
                            horizon_end=next_gw + _hz_gws - 1,
                        )
                        if _slump_plans:
                            st.markdown("**Замена под провал календаря**")
                            st.caption(_sp_note)
                            for _sp in _slump_plans:
                                _sl = _sp["slump"]
                                st.markdown(
                                    f"_{_sl['player']}_ — GW{_sl['start_gw']}–"
                                    f"{_sl['end_gw']}, потеря "
                                    f"{_sl['lost']:.2f} xP"
                                )
                                if _sp["candidates"]:
                                    _sp_rows = [{
                                        "Купить": c["web_name"],
                                        "Клуб": c["team"],
                                        f"xP в GW{_sl['start_gw']}": (
                                            f"{c['xp_target']:.2f}"
                                        ),
                                        "Дальше": f"{c['xp_rest']:.2f}",
                                        "Оценка": f"{c['score']:.2f}",
                                        "Δ в туре": f"{c['delta_target']:+.2f}",
                                    } for c in _sp["candidates"]]
                                    st.dataframe(
                                        pd.DataFrame(_sp_rows),
                                        width="stretch", hide_index=True,
                                    )
                                else:
                                    st.caption(_sp["note"])

                    # --- Допущения ---
                    # Последним: сначала ответ, потом оговорки к нему.
                    with st.expander("Что модель предполагает (важно понимать)"):
                        st.caption(
                            "Минуты и вероятности старта взяты из ближайшего "
                            "тура — это допущение, а не прогноз травм."
                        )
                        for _a in _hmeta.get("assumptions", []):
                            st.markdown(f"- {_a}")
                        st.caption(
                            f"Источник силы клубов: {_hmeta.get('lam_source')}, "
                            f"матчей {_hmeta.get('lam_matches')}, "
                            f"срез на {_hmeta.get('as_of') or 'сезон'}."
                        )
    except Exception as _exc:
        st.error(f"План не построен: {type(_exc).__name__}: {_exc}")

with tab_team:
    st.header(f"👤 Анализ команды на GW {next_gw}")
    if not PICKS_FILE.exists():
        st.warning("Файл my_picks.json не найден. Получи состав через fetch_team.py или сохрани JSON вручную.")
    else:
        try:
            team_data = read_json(PICKS_FILE)
            picks = team_data.get("picks", [])
            entry_history = team_data.get("entry_history") or {}
            picks_gw = entry_history.get("event")
            if len(picks) != 15:
                st.error(f"В my_picks.json найдено {len(picks)} игроков вместо 15. Расчёт состава остановлен.")
            elif len({item.get("element") for item in picks}) != 15:
                st.error("В my_picks.json есть повторяющиеся ID игроков. Расчёт состава остановлен.")
            else:
                if picks_gw != next_gw:
                    st.warning(
                        f"Состав загружен для GW {picks_gw}, а дашборд анализирует GW {next_gw}. "
                        "Это устаревший снимок: возможные последующие трансферы в нём не отражены. "
                        "Не используй его для рекомендаций на целевой тур."
                    )
                st.success(f"Состав загружен: {len(picks)} игроков · снимок GW {picks_gw}")

                pick_df = pd.DataFrame(picks).rename(columns={
                    "element": "id", "position": "squad_position",
                    "element_type": "pick_element_type",
                })
                team_df = pick_df.merge(merged, on="id", how="left", validate="one_to_one")
                missing_ids = team_df[team_df["web_name"].isna()]["id"].tolist()
                if missing_ids:
                    st.error(f"Не найдены FPL ID в bootstrap: {missing_ids}")
                else:
                    team_df["Роль"] = team_df["squad_position"].apply(lambda value: "Старт" if value <= 11 else "Скамейка")
                    team_df["Капитан"] = team_df["is_captain"].map({True: "C", False: ""})
                    team_df["Вице"] = team_df["is_vice_captain"].map({True: "VC", False: ""})
                    team_df = team_df.sort_values("squad_position")

                    captain_rows = team_df[team_df["is_captain"] == True]
                    vice_rows = team_df[team_df["is_vice_captain"] == True]
                    if len(captain_rows) != 1 or len(vice_rows) != 1:
                        st.warning("Проверь капитана и вице-капитана: в picks.json ожидается ровно по одному каждому.")

                    cols = st.columns(3)
                    cols[0].metric("Стартовый состав", int((team_df["squad_position"] <= 11).sum()))
                    cols[1].metric("Скамейка", int((team_df["squad_position"] > 11).sum()))
                    cols[2].metric("Капитан", captain_rows.iloc[0]["web_name"] if len(captain_rows) == 1 else "Не определён")

                    pick_display = team_df[[
                        "squad_position", "Роль", "web_name", "team_short", "position",
                        "Капитан", "Вице", "price", "minutes", "expected_minutes_gw",
                        "start_probability_per_fixture", "sq_e_mins_gw", "minutes_diff_ours_minus_sq",
                        "minutes_agreement", "sq_p_start_mean", "sq_xP_gw", "sq_p_ge_6", "sq_p_ge_10",
                        "confidence", "fpl_ep_next",
                        "fixture_difficulty", "difficulty_5gw",
                    ]].copy()
                    pick_display.columns = [
                        "Поз. в заявке", "Роль", "Игрок", "Клуб", "Поз", "C", "VC",
                        "Цена", "Min.", "Наши мин. GW", "Наш старт %",
                        "SQ мин. GW", "Δ мин.", "Согласие", "SQ старт %", "SQ xP",
                        "6+", "10+", "Надёжн.",
                        "EP Next", "1 GW", "5 GW",
                    ]
                    pick_display["Цена"] = pick_display["Цена"].apply(fmt_price)
                    for column in [
                        "Наши мин. GW", "Наш старт %", "SQ мин. GW",
                        "Δ мин.", "SQ xP", "EP Next", "1 GW", "5 GW",
                    ]:
                        pick_display[column] = pd.to_numeric(pick_display[column], errors="coerce").round(2)
                    for column in ["SQ старт %", "6+", "10+"]:
                        pick_display[column] = (pd.to_numeric(pick_display[column], errors="coerce") * 100.0).round(1)
                    st.dataframe(pick_display, width='stretch', hide_index=True)

                    starting_types = team_df.loc[team_df["squad_position"] <= 11, "pick_element_type"].value_counts().to_dict()
                    formation = (
                        int(starting_types.get(2, 0)),
                        int(starting_types.get(3, 0)),
                        int(starting_types.get(4, 0)),
                    )
                    valid_formation = (
                        int(starting_types.get(1, 0)) == 1
                        and 3 <= formation[0] <= 5
                        and 2 <= formation[1] <= 5
                        and 1 <= formation[2] <= 3
                        and len(team_df[team_df["squad_position"] <= 11]) == 11
                    )
                    valid_captains = len(captain_rows) == 1 and len(vice_rows) == 1

                    if picks_gw == next_gw:
                        if not valid_formation or not valid_captains:
                            st.warning("Прогноз состава не рассчитывается: сначала исправь формацию или капитана/вице-капитана.")
                        else:
                            starters = team_df[team_df["squad_position"] <= 11]
                            bench = team_df[team_df["squad_position"] > 11]
                            if starters["fpl_ep_next"].notna().all():
                                base_ep = starters["fpl_ep_next"].sum()
                                captain_extra = captain_rows.iloc[0]["fpl_ep_next"]
                                total_ep = base_ep + captain_extra
                                if team_data.get("active_chip") == "bboost":
                                    total_ep += bench["fpl_ep_next"].fillna(0).sum()
                                st.metric("Прогноз по FPL EP Next (не наша модель)", f"{total_ep:.1f}")
                                st.caption("Стартовые 11 + дополнительный прогноз капитана. Bench Boost добавляет скамейку. Автозамены не моделируются.")
                            else:
                                st.info("В FPL API отсутствует прогноз EP Next для одного или нескольких игроков стартового состава.")
                    else:
                        st.info("Сумму прогноза не показываем: снимок состава относится к другому туру.")

                    if entry_history:
                        bank = entry_history.get("bank")
                        value = entry_history.get("value")
                        cols = st.columns(2)
                        if bank is not None:
                            cols[0].metric("Банк в снимке", f"£{bank / 10:.1f}m")
                        if value is not None:
                            cols[1].metric("Стоимость команды в снимке", f"£{value / 10:.1f}m")

                    st.subheader("Проверки состава")
                    st.write(f"Формация из picks.json: **{formation[0]}–{formation[1]}–{formation[2]}**")
                    if valid_formation:
                        st.success("Формация соответствует ограничениям FPL.")
                    else:
                        st.error("Формация в picks.json не соответствует ограничениям FPL.")

        except Exception as exc:
            st.error(f"Ошибка чтения или анализа my_picks.json: {exc}")
