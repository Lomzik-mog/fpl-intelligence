
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import pandas as pd
import streamlit as st

from tools.minutes_model import build_minutes_projection
from tools.sideline_quant import load_snapshot as load_sideline_snapshot
from tools.minutes_comparison import (
    LARGE_GAP_MINUTES,
    build_minutes_comparison,
    summarize_minutes_comparison,
)

st.set_page_config(page_title="FPL Intelligence", layout="wide")
st.title("🏆 FPL Intelligence Dashboard — v0.9.0")
st.caption("Minutes Comparison: собственная модель минут vs Sideline Quant. xP v2 (A6) в строю: 674/675 игроков, экзамен GW12 — MAE 1.85 против 2.01 у SQ. Подробности: command center.")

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
GOAL_POINTS = {"GK": 10, "DEF": 6, "MID": 5, "ATT": 4}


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
            sideline_rows, sideline_metadata = load_sideline_snapshot(SIDELINE_QUANT, next_gw)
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
            sideline_metadata = {**sideline_metadata, "status": "loaded", "error": None}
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
            next_opponent = " + ".join(f"{m['opponent']} ({m['venue']})" for m in next_matches)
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

st.sidebar.metric("Игроки FPL", f"{unique_players}")
st.sidebar.metric("MarkStats mapping", f"{mapped_count}/{markstats_count}")
minutes_covered = int(merged["expected_minutes_gw"].notna().sum()) if "expected_minutes_gw" in merged else 0
st.sidebar.metric("Прогноз минут", f"{minutes_covered}/{unique_players}")
sq_covered = int(merged["sq_xP_gw"].notna().sum()) if "sq_xP_gw" in merged else 0
st.sidebar.metric("Sideline Quant", f"{sq_covered}/{unique_players}")
comparison_covered = int(merged["minutes_comparable"].sum())
st.sidebar.metric("Сравнимые прогнозы минут", f"{comparison_covered}/{unique_players}")
if minutes_metadata.get("live_gws_available") is not None:
    st.sidebar.caption("Архивы live: " + (", ".join(f"GW{x}" for x in minutes_metadata["live_gws_available"]) or "нет"))
if mapping_issues["missing_markstats_names"]:
    st.warning(
        f"В player_map.csv пока нет сопоставлений для {len(mapping_issues['missing_markstats_names'])} "
        "игроков MarkStats. Остальная аналитика доступна; обнови карту через build_map.py. "
        f"Примеры: {', '.join(mapping_issues['missing_markstats_names'][:6])}"
    )
if mapping_issues["orphan_fpl_ids"]:
    st.warning(
        f"В карте найдены {len(mapping_issues['orphan_fpl_ids'])} FPL ID, отсутствующие в текущем bootstrap. "
        "Проверь актуальность player_map.csv."
    )
st.sidebar.info(f"📅 Целевой тур: **GW {next_gw}**")
st.sidebar.caption("Горизонт календаря: " + ", ".join(f"GW{x}" for x in horizon_gws))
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

st.info(
    "**Статус моделей:** собственный Expected Points (xP v2, A6) рассчитывается: 674/675 игроков, источник ставок помечен (MarkStats / fallback FPL). "
    "`FPL EP Next` — оценка FPL API; `SQ xP GW` — независимый прогноз Sideline Quant; "
    "`Атака / 90` — индикатор MarkStats, не прогноз очков. "
    "`Прогноз минут GW` — наша экспериментальная эвристика v0.1. Историческая проверка началась: GW12 отработан, метрики — на страницах backtest и command center."
)
if sideline_metadata.get("status") == "loaded":
    st.caption(
        f"Внешний benchmark: [Sideline Quant](https://sidelinequant.com/data), "
        f"GW{sideline_metadata.get('gameweek')}, generated {sideline_metadata.get('generated_at')}, "
        f"{sideline_metadata.get('n_rows')} fixture rows. Лицензия CC BY 4.0; "
        "атрибуция: Sideline Quant — https://sidelinequant.com."
    )
    accuracy = sideline_metadata.get("model_accuracy") or {}
    if accuracy:
        with st.expander("Метрики качества внешней модели Sideline Quant"):
            st.write(
                f"MAE: {accuracy.get('mae', '—')} · RMSE: {accuracy.get('rmse', '—')} · "
                f"n={accuracy.get('n', '—')}"
            )
            st.caption(
                "Метрики относятся к популяции, описанной поставщиком в model_accuracy.population; "
                "это не доказательство точности на всех игроках и не результат нашей независимой проверки."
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
pos_filter = st.sidebar.multiselect(
    "Позиция", ["GK", "DEF", "MID", "ATT"], default=["GK", "DEF", "MID", "ATT"]
)
cmin = st.sidebar.slider("Мин. цена (£ млн)", 4.0, 15.0, 4.0, step=0.5)
cmax = st.sidebar.slider("Макс. цена (£ млн)", 4.0, 15.0, 15.0, step=0.5)
max_diff = st.sidebar.slider("Макс. сложность 1 GW", 1.0, 5.0, 5.0, step=0.1)
max_diff_5 = st.sidebar.slider("Макс. сложность 5 GW", 1.0, 5.0, 5.0, step=0.1)
only_ms = st.sidebar.checkbox("Только с данными MarkStats", value=True)
show_all = st.sidebar.checkbox("📋 Показать всех", value=False)

out = merged[
    merged["position"].isin(pos_filter)
    & merged["price"].between(cmin, cmax)
    & merged["fixture_difficulty"].notna()
    & (merged["fixture_difficulty"] <= max_diff)
    & merged["difficulty_5gw"].notna()
    & (merged["difficulty_5gw"] <= max_diff_5)
].copy()
if only_ms:
    out = out[out["has_ms"]]

sort_options = [
    "SQ xP GW", "SQ минуты GW", "SQ шанс старта / матч", "Расхождение минут",
    "Атака / 90", "FPL EP Next", "Прогноз минут GW", "Вероятность старта",
]
default_sort_index = 0 if sideline_metadata.get("status") == "loaded" else 4
sort_choice = st.sidebar.selectbox("Сортировать по", sort_options, index=default_sort_index)
sort_col = {
    "SQ xP GW": "sq_xP_gw",
    "SQ минуты GW": "sq_e_mins_gw",
    "SQ шанс старта / матч": "sq_p_start_mean",
    "Расхождение минут": "minutes_abs_diff",
    "Атака / 90": "attack_points_per90_proxy",
    "FPL EP Next": "fpl_ep_next",
    "Прогноз минут GW": "expected_minutes_gw",
    "Вероятность старта": "start_probability_per_fixture",
}[sort_choice]
out_sorted = out.sort_values(sort_col, ascending=False, na_position="last")


def fmt_price(value):
    return "—" if pd.isna(value) else f"£{value:.1f}m"


tab_main, tab_team, tab_compare = st.tabs(["📊 Общий пул игроков", "👤 Моя команда (Entry 7443730)", "⏱ Сравнение минут"])

with tab_main:
    df_work = out_sorted if show_all else out_sorted.head(25)
    display_columns = [
        "web_name", "team_name", "position", "price", "next_opponent",
        "fixture_difficulty", "difficulty_5gw", "opponents_5gw", "fixtures_5gw",
        "minutes", "expected_minutes_gw", "start_probability_per_fixture",
        "sq_e_mins_gw", "minutes_diff_ours_minus_sq", "minutes_abs_diff", "minutes_agreement",
        "sq_p_start_mean", "sq_p_start60_mean", "sq_xP_gw",
        "sq_p_ge_6", "sq_p_ge_10", "sq_gw_p10", "sq_gw_p90",
        "recent_sample_fixtures", "confidence", "NPxG_per90", "OPxA_per90", "SPxA_per90",
        "attack_points_per90_proxy", "fpl_ep_next", "selected_by_percent_num",
    ]
    headers = [
        "Имя", "Клуб", "Поз", "Цена", "След. соперник(и)",
        "Сложн. 1 GW", "Сложн. 5 GW", "Календарь 5 GW", "Матчей 5 GW",
        "Минуты сезон", "Наша модель: минуты GW", "Наш шанс старта / матч %",
        "SQ минуты GW", "Δ минут (наша − SQ)", "|Δ| минут", "Согласие моделей",
        "SQ шанс старта / матч %", "SQ шанс 60+ / матч %", "SQ xP GW",
        "SQ вероятность 6+ %", "SQ вероятность 10+ %", "SQ GW P10", "SQ GW P90",
        "История (матчей)", "Надёжность минут", "NPxG/90", "OPxA/90", "SPxA/90",
        "Атака / 90", "FPL EP Next", "Ownership %",
    ]
    df_display = df_work[display_columns].copy()
    df_display.columns = headers
    df_display["Цена"] = df_display["Цена"].apply(fmt_price)
    for column in [
        "Сложн. 1 GW", "Сложн. 5 GW", "Наша модель: минуты GW", "Наш шанс старта / матч %",
        "SQ минуты GW", "Δ минут (наша − SQ)", "|Δ| минут", "SQ xP GW", "SQ GW P10", "SQ GW P90",
        "NPxG/90", "OPxA/90", "SPxA/90", "Атака / 90", "FPL EP Next", "Ownership %",
    ]:
        df_display[column] = pd.to_numeric(df_display[column], errors="coerce").round(2)
    for column in ["SQ шанс старта / матч %", "SQ шанс 60+ / матч %", "SQ вероятность 6+ %", "SQ вероятность 10+ %"]:
        df_display[column] = (pd.to_numeric(df_display[column], errors="coerce") * 100.0).round(1)
    st.header(f"📊 Игроки на GW {next_gw}")
    st.caption(f"Показано: **{len(df_display)}** игроков · MarkStats: {with_ms} из {markstats_count} сопоставлены с уникальными FPL ID")
    st.caption("Прогноз минут — ожидание на весь целевой GW; для DGW учитываются оба матча. Надёжность отражает только доступность истории, а не статистически откалиброванную точность.")
    st.dataframe(df_display, use_container_width=True, hide_index=True)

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
                        "squad_position", "Роль", "web_name", "team_name", "position",
                        "Капитан", "Вице", "price", "minutes", "expected_minutes_gw",
                        "start_probability_per_fixture", "sq_e_mins_gw", "minutes_diff_ours_minus_sq",
                        "minutes_agreement", "sq_p_start_mean", "sq_xP_gw", "sq_p_ge_6", "sq_p_ge_10",
                        "confidence", "fpl_ep_next",
                        "fixture_difficulty", "difficulty_5gw",
                    ]].copy()
                    pick_display.columns = [
                        "Позиция в заявке", "Роль", "Игрок", "Клуб", "Поз", "C", "VC",
                        "Цена", "Минуты сезон", "Наша модель: минуты GW", "Наш шанс старта / матч %",
                        "SQ минуты GW", "Δ минут (наша − SQ)", "Согласие моделей", "SQ шанс старта / матч %", "SQ xP GW",
                        "SQ вероятность 6+ %", "SQ вероятность 10+ %", "Надёжность минут",
                        "FPL EP Next", "Сложн. 1 GW", "Сложн. 5 GW",
                    ]
                    pick_display["Цена"] = pick_display["Цена"].apply(fmt_price)
                    for column in [
                        "Наша модель: минуты GW", "Наш шанс старта / матч %", "SQ минуты GW",
                        "Δ минут (наша − SQ)", "SQ xP GW", "FPL EP Next", "Сложн. 1 GW", "Сложн. 5 GW",
                    ]:
                        pick_display[column] = pd.to_numeric(pick_display[column], errors="coerce").round(2)
                    for column in ["SQ шанс старта / матч %", "SQ вероятность 6+ %", "SQ вероятность 10+ %"]:
                        pick_display[column] = (pd.to_numeric(pick_display[column], errors="coerce") * 100.0).round(1)
                    st.dataframe(pick_display, use_container_width=True, hide_index=True)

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

with tab_compare:
    st.header(f"⏱ Сравнение прогнозов минут · GW {next_gw}")
    st.caption(
        "Сравниваем два независимых прогноза на одинаковый набор матчей. "
        "Расхождение показывает несогласие моделей, а не то, какая модель точнее. "
        "Точность можно оценить только после сравнения сохранённых прогнозов с фактическими минутами."
    )

    if sideline_metadata.get("status") != "loaded":
        st.warning("Сравнение недоступно: нет корректного Sideline Quant snapshot для целевого тура.")
    else:
        comparison_summary = summarize_minutes_comparison(merged)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric(
            "Сравнимые игроки",
            f"{comparison_summary['players_comparable']}/{comparison_summary['players_with_target_fixtures']}",
        )
        mean_abs = comparison_summary["mean_abs_minutes_difference"]
        median_abs = comparison_summary["median_abs_minutes_difference"]
        c2.metric("Среднее |расхождение|", f"{mean_abs:.1f} мин" if mean_abs is not None else "—")
        c3.metric("Медиана |расхождения|", f"{median_abs:.1f} мин" if median_abs is not None else "—")
        c4.metric(f"Расхождение >{LARGE_GAP_MINUTES:g} мин", comparison_summary["over_20_minutes"])

        if comparison_summary["coverage_pct"] is not None:
            st.caption(
                f"Покрытие сравнения: {comparison_summary['coverage_pct']:.1f}% игроков с матчем в GW. "
                f"В пределах 10 минут: {comparison_summary['within_10_minutes']} из {comparison_summary['players_comparable']}; "
                f"в пределах {LARGE_GAP_MINUTES:g} минут: {comparison_summary['within_20_minutes']} из {comparison_summary['players_comparable']}."
            )
        start_gap = comparison_summary["mean_abs_start_probability_difference_pp"]
        if start_gap is not None:
            st.caption(f"Среднее абсолютное расхождение вероятности старта: {start_gap:.1f} процентного пункта.")

        # Направление расхождений: положительное значение означает,
        # что наша модель прогнозирует больше минут, отрицательное — что SQ.
        comparable_data = merged.loc[merged["minutes_comparable"]].copy()
        comparable_data["minutes_diff_ours_minus_sq"] = pd.to_numeric(
            comparable_data["minutes_diff_ours_minus_sq"], errors="coerce"
        )
        comparable_data = comparable_data.dropna(subset=["minutes_diff_ours_minus_sq"])
        signed_differences = comparable_data["minutes_diff_ours_minus_sq"]
        signed_mean = float(signed_differences.mean()) if not signed_differences.empty else None
        ours_higher = int((signed_differences > LARGE_GAP_MINUTES).sum())
        sq_higher = int((signed_differences < -LARGE_GAP_MINUTES).sum())

        st.subheader("Направление расхождений")
        d1, d2, d3 = st.columns(3)
        d1.metric(
            "Среднее Δ (наша − SQ)",
            f"{signed_mean:+.1f} мин" if signed_mean is not None else "—",
        )
        d2.metric(
            f"Наша модель выше SQ >{LARGE_GAP_MINUTES:g} мин",
            ours_higher,
        )
        d3.metric(
            f"SQ выше нашей модели >{LARGE_GAP_MINUTES:g} мин",
            sq_higher,
        )

        # Разбивка расхождений по игровым позициям.
        if not comparable_data.empty:
            position_summary = (
                comparable_data.groupby("position")["minutes_diff_ours_minus_sq"]
                .agg(
                    players="count",
                    mean_delta="mean",
                    mean_abs_delta=lambda values: values.abs().mean(),
                )
                .reindex(["GK", "DEF", "MID", "ATT"])
            )
            position_summary["ours_higher"] = comparable_data.groupby("position")[
                "minutes_diff_ours_minus_sq"
            ].apply(lambda values: int((values > LARGE_GAP_MINUTES).sum())).reindex(
                ["GK", "DEF", "MID", "ATT"]
            )
            position_summary["sq_higher"] = comparable_data.groupby("position")[
                "minutes_diff_ours_minus_sq"
            ].apply(lambda values: int((values < -LARGE_GAP_MINUTES).sum())).reindex(
                ["GK", "DEF", "MID", "ATT"]
            )
            position_summary = position_summary.dropna(subset=["players"]).reset_index()
            position_summary.columns = [
                "Позиция",
                "Игроков",
                "Среднее Δ, мин",
                "Среднее |Δ|, мин",
                f"Наша модель выше >{LARGE_GAP_MINUTES:g} мин",
                f"SQ выше >{LARGE_GAP_MINUTES:g} мин",
            ]
            for column in ["Среднее Δ, мин", "Среднее |Δ|, мин"]:
                position_summary[column] = position_summary[column].round(1)

            st.subheader("Расхождения по позициям")
            st.dataframe(
                position_summary,
                use_container_width=True,
                hide_index=True,
            )

        comparison_filter = st.selectbox(
            "Какие игроки показать",
            [
                "Все сравнимые",
                f"Сильное расхождение (>{LARGE_GAP_MINUTES:g} мин)",
                "Близкое совпадение (≤10 мин)",
                "Не сравниваются",
            ],
            key="minutes_comparison_filter",
        )
        if comparison_filter == "Все сравнимые":
            compare_view = merged.loc[merged["minutes_comparable"]].copy()
        elif comparison_filter == f"Сильное расхождение (>{LARGE_GAP_MINUTES:g} мин)":
            compare_view = merged.loc[merged["minutes_comparable"] & (merged["minutes_abs_diff"] > LARGE_GAP_MINUTES)].copy()
        elif comparison_filter == "Близкое совпадение (≤10 мин)":
            compare_view = merged.loc[merged["minutes_comparable"] & (merged["minutes_abs_diff"] <= 10)].copy()
        else:
            compare_view = merged.loc[~merged["minutes_comparable"]].copy()

        if compare_view.empty:
            st.info("Для выбранной категории игроков нет записей.")
        else:
            compare_view = compare_view.sort_values("minutes_abs_diff", ascending=False, na_position="last")
            compare_columns = [
                "web_name", "team_name", "position", "target_fixture_count", "sq_fixture_count",
                "expected_minutes_gw", "sq_e_mins_gw", "minutes_diff_ours_minus_sq", "minutes_abs_diff",
                "start_probability_per_fixture", "sq_p_start_mean",
                "start_probability_diff_pp_ours_minus_sq", "minutes_agreement", "start_agreement",
                "confidence", "minutes_comparison_status", "sq_xP_gw",
            ]
            compare_headers = [
                "Игрок", "Клуб", "Поз", "Матчей GW", "Матчей SQ", "Наша модель, мин",
                "Sideline, мин", "Δ минут (наша − SQ)", "|Δ| минут", "Наш старт %", "SQ старт %",
                "Δ старта, п.п.", "Согласие минут", "Согласие старта", "Надёжность нашей модели",
                "Статус сравнения", "SQ xP GW",
            ]
            compare_display = compare_view[compare_columns].copy()
            compare_display.columns = compare_headers
            compare_display["Наш старт %"] = pd.to_numeric(compare_display["Наш старт %"], errors="coerce").round(1)
            compare_display["SQ старт %"] = (pd.to_numeric(compare_display["SQ старт %"], errors="coerce") * 100).round(1)
            for column in ["Наша модель, мин", "Sideline, мин", "Δ минут (наша − SQ)", "|Δ| минут", "Δ старта, п.п.", "SQ xP GW"]:
                compare_display[column] = pd.to_numeric(compare_display[column], errors="coerce").round(1)
            if comparison_filter == "Все сравнимые":
                st.subheader("Наибольшие расхождения")
                st.dataframe(compare_display.head(20), use_container_width=True, hide_index=True)
                with st.expander("Весь список сравнимых игроков"):
                    st.dataframe(compare_display, use_container_width=True, hide_index=True)
            else:
                st.dataframe(compare_display, use_container_width=True, hide_index=True)

        st.info(
            f"Пороговые категории — описательные: ≤10 минут означает близкие прогнозы, "
            f"свыше 10 и до {LARGE_GAP_MINUTES:g} минут — умеренное расхождение, "
            f">{LARGE_GAP_MINUTES:g} минут — существенное. "
            "Это не вероятностные интервалы и не рейтинг качества моделей."
        )

st.markdown("---")
st.caption(
    "Сложность календаря — экспериментальный относительный индекс: 40% официального FPL FDR + "
    "60% ранга xGA соперника для атакующих и ранга xG соперника для защитников/вратарей. "
    "Это не прогноз очков и ещё не прошедшая историческую валидацию модель."
)
