"""Fetch the manager's picks for an explicit/next Gameweek using verified HTTPS."""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
BOOTSTRAP_FILE = DATA_DIR / "latest" / "bootstrap.json"
OUT_FILE = DATA_DIR / "latest" / "my_picks.json"
DEFAULT_ENTRY_ID = 7443730
FPL_API = "https://fantasy.premierleague.com/api"


def choose_target_gw(bootstrap: dict, explicit_gw: int | None) -> int:
    if explicit_gw is not None:
        if not any(int(event["id"]) == explicit_gw for event in bootstrap.get("events", [])):
            raise ValueError(f"GW {explicit_gw} отсутствует в bootstrap.json")
        return explicit_gw

    next_event = next((event for event in bootstrap.get("events", []) if event.get("is_next")), None)
    if next_event:
        return int(next_event["id"])

    current_event = next((event for event in bootstrap.get("events", []) if event.get("is_current")), None)
    if current_event and not current_event.get("finished", False):
        return int(current_event["id"])

    unfinished = [int(event["id"]) for event in bootstrap.get("events", []) if not event.get("finished", False)]
    if not unfinished:
        raise ValueError("В bootstrap.json нет незавершённых туров")
    return min(unfinished)


def validate_picks(data: dict, target_gw: int) -> None:
    picks = data.get("picks")
    if not isinstance(picks, list) or len(picks) != 15:
        raise ValueError(f"Ожидалось 15 игроков, получено: {len(picks) if isinstance(picks, list) else 'не список'}")

    ids = [item.get("element") for item in picks]
    if any(value is None for value in ids) or len(set(ids)) != 15:
        raise ValueError("В picks.json отсутствуют ID или есть повторяющиеся игроки")

    positions = [item.get("position") for item in picks]
    if sorted(positions) != list(range(1, 16)):
        raise ValueError("Позиции в picks.json должны быть числами от 1 до 15 без повторов")

    captains = [item for item in picks if item.get("is_captain")]
    vice_captains = [item for item in picks if item.get("is_vice_captain")]
    if len(captains) != 1 or len(vice_captains) != 1:
        raise ValueError("В picks.json должен быть ровно один капитан и один вице-капитан")

    history_event = (data.get("entry_history") or {}).get("event")
    if history_event is not None and int(history_event) != target_gw:
        raise ValueError(
            f"API вернул снимок GW {history_event}, хотя запрашивался GW {target_gw}. "
            "Существующий my_picks.json не будет перезаписан."
        )

    starters = [item for item in picks if int(item["position"]) <= 11]
    type_counts = {}
    for item in starters:
        element_type = item.get("element_type")
        type_counts[element_type] = type_counts.get(element_type, 0) + 1

    if (
        type_counts.get(1, 0) != 1
        or not 3 <= type_counts.get(2, 0) <= 5
        or not 2 <= type_counts.get(3, 0) <= 5
        or not 1 <= type_counts.get(4, 0) <= 3
    ):
        raise ValueError(f"Недопустимая формация в picks.json: {type_counts}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Download FPL squad picks for a Gameweek")
    parser.add_argument("--entry", type=int, default=DEFAULT_ENTRY_ID, help="FPL entry ID")
    parser.add_argument("--gw", type=int, default=None, help="Target Gameweek; default is bootstrap is_next")
    args = parser.parse_args()

    if not BOOTSTRAP_FILE.exists():
        print(f"Не найден {BOOTSTRAP_FILE}. Сначала запусти tools/collect.py", file=sys.stderr)
        return 1

    with BOOTSTRAP_FILE.open(encoding="utf-8") as file:
        bootstrap = json.load(file)

    try:
        target_gw = choose_target_gw(bootstrap, args.gw)
    except ValueError as exc:
        print(f"Ошибка выбора тура: {exc}", file=sys.stderr)
        return 1

    url = f"{FPL_API}/entry/{args.entry}/event/{target_gw}/picks/"
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128 Safari/537.36",
            "Accept": "application/json,text/plain,*/*",
            "Referer": "https://fantasy.premierleague.com/",
        },
    )

    print(f"Запрашиваем Entry {args.entry}, GW {target_gw}")
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = response.read()
        data = json.loads(raw.decode("utf-8"))
        validate_picks(data, target_gw)
    except urllib.error.HTTPError as exc:
        print(f"FPL API вернул HTTP {exc.code}. Попробуй запрос через сеть/VPN, доступную Python.", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Не удалось получить корректный состав: {exc}", file=sys.stderr)
        return 1

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_file = OUT_FILE.with_suffix(".json.tmp")
    with temp_file.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    os.replace(temp_file, OUT_FILE)

    print(f"Сохранено 15 игроков для GW {target_gw}: {OUT_FILE}")
    print("Капитан:", next(item["element"] for item in data["picks"] if item["is_captain"]))
    print("Вице-капитан:", next(item["element"] for item in data["picks"] if item["is_vice_captain"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
