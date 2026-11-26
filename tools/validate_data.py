"""Validate the local FPL Intelligence data snapshot without third-party packages."""

from __future__ import annotations

import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

TEAM_ALIASES_MS_TO_FPL = {
    "coventry": "coventry city",
    "hull": "hull city",
    "ipswich": "ipswich town",
    "nottingham forest": "nott m forest",
    "tottenham": "spurs",
}
TEAM_ALIASES_FPL_TO_MS = {
    "coventry city": "coventry",
    "hull city": "hull",
    "ipswich town": "ipswich",
    "nott m forest": "nottm forest",
    "crystal palace": "c palace",
}


def norm(value: object) -> str:
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def read_json(path: Path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def read_csv(path: Path, delimiter: str = ","):
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)
        return reader.fieldnames or [], list(reader)


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []

    required = [
        DATA / "latest" / "bootstrap.json",
        DATA / "latest" / "fixtures.json",
    ]
    for path in required:
        if not path.exists():
            errors.append(f"Нет обязательного файла: {path.relative_to(ROOT)}")
    if errors:
        return report(errors, warnings)

    bootstrap = read_json(DATA / "latest" / "bootstrap.json")
    players = bootstrap.get("elements", [])
    teams = bootstrap.get("teams", [])
    events = bootstrap.get("events", [])
    player_by_id = {int(player["id"]): player for player in players}
    team_by_id = {int(team["id"]): team["name"] for team in teams}

    if len(player_by_id) != len(players):
        errors.append("В bootstrap.json повторяются ID игроков")
    if len(team_by_id) != len(teams) or len(teams) != 20:
        errors.append(f"Ожидалось 20 уникальных клубов FPL, получено {len(team_by_id)}")
    if len(events) != 38:
        errors.append(f"Ожидалось 38 игровых недель, получено {len(events)}")

    fixtures = read_json(DATA / "latest" / "fixtures.json")
    fixture_ids = [fixture.get("id") for fixture in fixtures]
    if len(fixture_ids) != len(set(fixture_ids)):
        errors.append("В fixtures.json есть повторяющиеся ID матчей")
    if len(fixtures) != 380:
        warnings.append(f"В fixtures.json {len(fixtures)} матчей, а не ожидаемые 380; проверь полноту календаря")

    ms_path = DATA / "markstats" / "pl_perf_latest.csv"
    team_path = DATA / "markstats" / "team_perf_latest.csv"
    map_path = DATA / "player_map.csv"
    ms_rows = []
    team_rows = []
    map_rows = []
    markstats_available = ms_path.exists() and team_path.exists() and map_path.exists()
    if not markstats_available:
        warnings.append("Один или несколько файлов MarkStats/player_map отсутствуют; проверена только основная часть FPL")
    else:
        ms_headers, ms_rows = read_csv(ms_path)
        required_ms = {"Player", "Team", "Position", "xG", "Open-Play xGA", "SP xGA"}
        if not required_ms.issubset(set(ms_headers)):
            errors.append(f"В MarkStats player CSV нет колонок: {sorted(required_ms - set(ms_headers))}")
        ms_names = [row.get("Player", "").strip() for row in ms_rows]
        if len(ms_names) != len(set(ms_names)):
            errors.append("В MarkStats player CSV повторяются имена")

        team_headers, team_rows = read_csv(team_path)
        required_team = {"Team", "xG (11v11)", "xGA (11v11)"}
        if not required_team.issubset(set(team_headers)):
            errors.append(f"В MarkStats team CSV нет колонок: {sorted(required_team - set(team_headers))}")
        markstats_team_keys = {norm(row.get("Team")) for row in team_rows}
        for team_id, fpl_name in team_by_id.items():
            fpl_key = norm(fpl_name)
            expected = TEAM_ALIASES_FPL_TO_MS.get(fpl_key, fpl_key)
            if expected not in markstats_team_keys:
                errors.append(f"Для клуба FPL '{fpl_name}' нет строки в MarkStats team CSV (ожидался ключ '{expected}')")

        map_headers, map_rows = read_csv(map_path, delimiter=";")
        required_map = {"ms_name", "ms_team", "fpl_name", "fpl_id", "status"}
        if not required_map.issubset(set(map_headers)):
            errors.append(f"В player_map.csv нет колонок: {sorted(required_map - set(map_headers))}")
            return report(errors, warnings)

    if markstats_available:
        active = [row for row in map_rows if row.get("status") in {"Matched", "Fixed"} and row.get("fpl_id", "").strip()]
        active_names = [row["ms_name"].strip() for row in active]
        try:
            active_ids = [int(row["fpl_id"]) for row in active]
        except ValueError:
            active_ids = []
            errors.append("В player_map.csv есть нечисловой fpl_id")

        if len(active_names) != len(set(active_names)):
            errors.append("В player_map.csv повторяются активные MarkStats names")
        if len(active_ids) != len(set(active_ids)):
            errors.append("В player_map.csv повторяются активные FPL IDs")

        ms_by_name = {row.get("Player", "").strip(): row for row in ms_rows}
        missing_map = sorted(set(ms_names) - set(active_names))
        if missing_map:
            warnings.append(f"Не сопоставлено {len(missing_map)} MarkStats игроков: {', '.join(missing_map[:8])}")

        orphan_ids = []
        for row in active:
            name = row["ms_name"].strip()
            try:
                fpl_id = int(row["fpl_id"])
            except ValueError:
                continue
            fpl_player = player_by_id.get(fpl_id)
            ms_player = ms_by_name.get(name)
            if fpl_player is None:
                orphan_ids.append(fpl_id)
                continue
            if ms_player is None:
                errors.append(f"Активное сопоставление '{name}' отсутствует в текущем MarkStats CSV")
                continue
            if norm(row.get("fpl_name")) != norm(fpl_player.get("web_name")):
                errors.append(
                    f"Имя FPL не совпадает для '{name}': карта='{row.get('fpl_name')}', "
                    f"bootstrap='{fpl_player.get('web_name')}'"
                )
            if norm(row.get("ms_team")) != norm(ms_player.get("Team")):
                errors.append(f"Команда MarkStats не совпадает в карте для '{name}'")
            ms_team_key = norm(row.get("ms_team"))
            expected_fpl_team = TEAM_ALIASES_MS_TO_FPL.get(ms_team_key, ms_team_key)
            actual_fpl_team = norm(team_by_id.get(int(fpl_player.get("team", -1)), ""))
            if expected_fpl_team != actual_fpl_team:
                errors.append(
                    f"Клуб не совпадает для '{name}': MarkStats='{row.get('ms_team')}', "
                    f"FPL='{team_by_id.get(int(fpl_player.get('team', -1)), 'Unknown')}'"
                )
        if orphan_ids:
            warnings.append(f"В карте есть {len(orphan_ids)} FPL ID, отсутствующих в текущем bootstrap")

        if len(active) != len(ms_rows):
            warnings.append(f"Активных сопоставлений {len(active)} при {len(ms_rows)} игроках MarkStats")

    next_event = next((event for event in events if event.get("is_next")), None)
    if next_event is None:
        current_event = next((event for event in events if event.get("is_current") and not event.get("finished")), None)
        next_event = current_event or next((event for event in events if not event.get("finished")), None)
    next_gw = int(next_event["id"]) if next_event else None

    picks_path = DATA / "latest" / "my_picks.json"
    if picks_path.exists():
        picks_data = read_json(picks_path)
        picks = picks_data.get("picks", [])
        if len(picks) != 15:
            errors.append(f"my_picks.json содержит {len(picks)} игроков, ожидалось 15")
        else:
            ids = [item.get("element") for item in picks]
            positions = [item.get("position") for item in picks]
            if len(set(ids)) != 15:
                errors.append("my_picks.json содержит повторяющиеся player IDs")
            if sorted(positions) != list(range(1, 16)):
                errors.append("my_picks.json: position должен быть уникальным от 1 до 15")
            if sum(bool(item.get("is_captain")) for item in picks) != 1:
                errors.append("my_picks.json: должен быть ровно один капитан")
            if sum(bool(item.get("is_vice_captain")) for item in picks) != 1:
                errors.append("my_picks.json: должен быть ровно один вице-капитан")
            starters = [item for item in picks if item.get("position", 99) <= 11]
            counts = {}
            for item in starters:
                kind = item.get("element_type")
                counts[kind] = counts.get(kind, 0) + 1
            valid_formation = (
                counts.get(1, 0) == 1
                and 3 <= counts.get(2, 0) <= 5
                and 2 <= counts.get(3, 0) <= 5
                and 1 <= counts.get(4, 0) <= 3
                and len(starters) == 11
            )
            if not valid_formation:
                errors.append(f"my_picks.json: недопустимая формация {counts}")
            pick_event = (picks_data.get("entry_history") or {}).get("event")
            if next_gw is not None and pick_event != next_gw:
                warnings.append(f"Состав сохранён для GW {pick_event}, целевой тур сейчас GW {next_gw}: снимок устарел")
    else:
        warnings.append("my_picks.json отсутствует; проверка состава пропущена")

    live_history_dir = DATA / "history"
    live_paths = sorted(live_history_dir.glob("live_gw*.json"), key=lambda path: int(path.stem.replace("live_gw", "")))
    valid_live_gws = []
    for live_path in live_paths:
        try:
            live_payload = read_json(live_path)
            if not isinstance(live_payload, dict) or not isinstance(live_payload.get("elements"), list):
                errors.append(f"{live_path.name}: ожидается объект с elements[]")
                continue
            live_ids = [row.get("id") for row in live_payload["elements"] if isinstance(row, dict)]
            if not live_ids or len(live_ids) != len(set(live_ids)):
                errors.append(f"{live_path.name}: список игроков пуст или содержит повторяющиеся ID")
                continue
            valid_live_gws.append(int(live_path.stem.replace("live_gw", "")))
        except Exception as exc:
            errors.append(f"{live_path.name}: не удалось прочитать архив ({exc})")
    if valid_live_gws:
        print(f"FPL live archives: {len(valid_live_gws)} GWs ({', '.join(map(str, valid_live_gws[-8:]))})")
    else:
        warnings.append("Нет архивов data/history/live_gwN.json: модель минут будет опираться только на сезонные показатели bootstrap")
    if len(valid_live_gws) < 3:
        warnings.append(f"Для модели минут доступно только {len(valid_live_gws)} архивов FPL Live; желательно не менее 3–5")

    # Optional Sideline Quant open projection snapshot. Its fields are not
    # required for the rest of the dashboard; mismatched target GWs are warnings.
    sideline_path = DATA / "latest" / "sideline_quant.json"
    if sideline_path.exists():
        try:
            sideline = read_json(sideline_path)
            meta = sideline.get("metadata", {})
            rows = sideline.get("rows", [])
            sq_gw = int(meta.get("gameweek", -1))
            if not rows:
                errors.append("sideline_quant.json: пустой список rows")
            elif next_gw is not None and sq_gw != next_gw:
                warnings.append(f"Sideline Quant snapshot GW{sq_gw}, целевой FPL GW{next_gw}: внешний прогноз не будет подключён")
            pairs = [(int(row["player_id"]), int(row["fixture_id"])) for row in rows]
            if len(pairs) != len(set(pairs)):
                errors.append("sideline_quant.json: повторяются пары player_id/fixture_id")
            for row in rows:
                if int(row.get("gameweek", -1)) != sq_gw:
                    errors.append("sideline_quant.json: gameweek строки не совпадает с metadata")
                    break
                minutes = float(row.get("e_mins"))
                if not 0 <= minutes <= 90:
                    errors.append("sideline_quant.json: e_mins вне диапазона 0–90 на матч")
                    break
            if meta.get("licence") != "CC BY 4.0" or "Sideline Quant" not in str(meta.get("attribution", "")):
                errors.append("sideline_quant.json: отсутствует ожидаемая лицензия/атрибуция Sideline Quant")
            if len(rows) != int(meta.get("n_rows", len(rows))):
                errors.append("sideline_quant.json: n_rows не совпадает с количеством строк")
            print(f"Sideline Quant: GW{sq_gw} · rows={len(rows)} · players={len({p[0] for p in pairs})}")
        except Exception as exc:
            errors.append(f"sideline_quant.json: не удалось проверить snapshot ({exc})")
    else:
        warnings.append("Sideline Quant feed не загружен; внешний benchmark отключён")

    history_path = DATA / "history" / "bootstrap_daily.csv"
    if history_path.exists():
        _, history_rows = read_csv(history_path)
        history_dates = sorted({row.get("date") for row in history_rows if row.get("date")})
        if len(history_dates) <= 1:
            warnings.append("История bootstrap пока содержит не более одной даты: для временной валидации её недостаточно")
        else:
            print(f"История bootstrap: {len(history_dates)} уникальных дат")

    if markstats_available:
        print(f"FPL players: {len(players)} · MarkStats players: {len(ms_rows)} · active mapping: {len(active)}")
        print(f"FPL teams: {len(teams)} · MarkStats teams: {len(team_rows)} · fixtures: {len(fixtures)} · target GW: {next_gw}")
    else:
        print(f"FPL players: {len(players)} · FPL teams: {len(teams)} · fixtures: {len(fixtures)} · target GW: {next_gw}")
    return report(errors, warnings)


def report(errors: list[str], warnings: list[str]) -> int:
    for warning in warnings:
        print(f"WARN: {warning}")
    for error in errors:
        print(f"ERROR: {error}")
    if errors:
        print(f"FAILED: {len(errors)} error(s), {len(warnings)} warning(s)")
        return 1
    print(f"OK: data integrity checks passed; {len(warnings)} warning(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
