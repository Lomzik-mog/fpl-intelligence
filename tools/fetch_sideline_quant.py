"""Fetch/cache Sideline Quant's public CC BY 4.0 feed.

ИСПРАВЛЕНО 06.12.2026. Причина правки: официальная документация
(https://sidelinequant.com/data) прямо говорит:

    "One address per gameweek. Each gameweek has its own URL and latest
     redirects to the current one. I only keep the current gameweek.
     Once the feed moves on, the old address returns a 404."

Прежний код использовал только /data/latest.json с ETag. Проверка
06.12.2026 показала: /data/latest.json отдаёт 404, /data/gw/13/... и
/data/gw/14/... тоже 404, а /data/gw/15/projections.json — 200.
Любой не-304 ответ молча проглатывался (`return 0`), старый снимок
GW13 оставался на месте, и xp_model выдавал файл с нулём заполненных
xP. Конвейер при этом был зелёным — тихая деградация продукта.

Что теперь:
  1. Пробуем сначала /data/latest.json (follows redirect на per-GW URL).
  2. Если не вышло — пробуем /data/gw/{gw}/projections.json для GW из
     bootstrap и соседних (на случай, если FPL и SQ расходятся на тур).
  3. Каждый ответ проверяем на свежесть: gameweek должен совпадать с
     целевым, generated_at не старше MAX_AGE_HOURS.
  4. Отдельно различаем причины отказа и пишем их в meta: not_found,
     stale, gw_mismatch, network, payload_invalid.
  5. Скрипт возвращает ненулевой код, если свежий фид получить не
     удалось — это видно в Actions, а не только в дашборде.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.sideline_quant import ATTRIBUTION, LATEST_URL, normalize_payload  # noqa: E402

LATEST = ROOT / "data" / "latest"
HISTORY = ROOT / "data" / "history" / "sideline_quant"
SNAPSHOT = LATEST / "sideline_quant.json"
META = LATEST / "sideline_quant_meta.json"
USER_AGENT = "FPL-Intelligence-personal-project/0.9.0 (attribution: Sideline Quant; https://sidelinequant.com)"

# Насколько старый прогноз ещё считаем пригодным для расчёта xP.
# Фид обновляется раз в сутки около 03:30 UTC, поэтому 48 часов — с запасом
# на выходные, но заметно меньше, чем "снимок недельной давности".
MAX_AGE_HOURS = 48

# Пробуем не только целевой GW: FPL и SQ могут на день расходиться,
# и лучше взять соседний тур, чем ничего.
GW_PROBE_OFFSETS = (0, 1, -1)


def read_json(path: Path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def atomic_write_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
            file.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def current_target_gw(bootstrap: dict):
    events = bootstrap.get("events", [])
    event = next((item for item in events if item.get("is_next")), None)
    if event is None:
        event = next((item for item in events if item.get("is_current") and not item.get("finished")), None)
    if event is None:
        event = next((item for item in events if not item.get("finished")), None)
    return int(event["id"]) if event else None


def _parse_generated(value) -> dt.datetime | None:
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _fetch(url: str, etag: str | None = None):
    """Вернуть (raw, final_url, etag) или бросить исключение с типом ошибки."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if etag:
        headers["If-None-Match"] = etag
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            return response.read(), response.geturl(), response.headers.get("ETag"), None
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return None, url, etag, "not_modified"
        return None, url, None, f"http_{exc.code}"
    except Exception as exc:  # noqa: BLE001 - сетевые ошибки разных типов
        return None, url, None, f"network_{type(exc).__name__}"


def candidate_urls(target_gw: int | None) -> list[str]:
    urls = [LATEST_URL]
    if target_gw is not None:
        for offset in GW_PROBE_OFFSETS:
            gw = target_gw + offset
            if gw >= 1:
                urls.append(f"https://sidelinequant.com/data/gw/{gw}/projections.json")
    return urls


def main() -> int:
    LATEST.mkdir(parents=True, exist_ok=True)
    HISTORY.mkdir(parents=True, exist_ok=True)
    previous = {}
    if META.exists():
        try:
            previous = read_json(META)
        except Exception as exc:  # noqa: BLE001
            print(f"WARN: previous Sideline Quant meta unreadable: {exc}")

    bootstrap_path = LATEST / "bootstrap.json"
    expected_gw = None
    if bootstrap_path.exists():
        try:
            expected_gw = current_target_gw(read_json(bootstrap_path))
        except Exception as exc:  # noqa: BLE001
            print(f"WARN: cannot determine target FPL GW: {exc}")

    now = dt.datetime.now(dt.timezone.utc)
    attempts: list[dict] = []
    accepted = None

    for url in candidate_urls(expected_gw):
        raw, final_url, etag, error = _fetch(url, previous.get("etag"))
        if error == "not_modified" and SNAPSHOT.exists():
            # ETag не изменился: локальный снимок актуален, но проверим,
            # что он вообще свежий — иначе "не изменился" значит "застрял".
            try:
                stored = read_json(SNAPSHOT)["metadata"]
                stored_gen = _parse_generated(stored.get("generated_at"))
                stored_gw = int(stored.get("gameweek", -1))
                age_h = (now - stored_gen).total_seconds() / 3600 if stored_gen else None
                if age_h is not None and age_h <= MAX_AGE_HOURS and (
                    expected_gw is None or stored_gw == expected_gw
                ):
                    previous.update({
                        "etag": etag or previous.get("etag"),
                        "last_checked_at_utc": now.isoformat(),
                        "source_final_url": final_url,
                        "status": "not_modified_fresh",
                    })
                    atomic_write_json(META, previous)
                    print(f"NOT MODIFIED: GW{stored_gw} ETag unchanged and snapshot is fresh "
                          f"({age_h:.1f}h old); local snapshot retained")
                    return 0
                attempts.append({"url": url, "result": "not_modified_but_stale",
                                 "age_hours": round(age_h, 2) if age_h is not None else None,
                                 "stored_gw": stored_gw})
                continue
            except Exception as exc:  # noqa: BLE001
                attempts.append({"url": url, "result": f"not_modified_unreadable_{type(exc).__name__}"})
                continue
        if error:
            attempts.append({"url": url, "result": error})
            print(f"try {url} -> {error}")
            continue

        try:
            payload = json.loads(raw.decode("utf-8-sig"))
            normalized = normalize_payload(payload)
        except Exception as exc:  # noqa: BLE001
            attempts.append({"url": url, "result": "payload_invalid", "detail": str(exc)})
            print(f"try {url} -> payload_invalid: {exc}")
            continue

        meta = normalized["metadata"]
        feed_gw = int(meta["gameweek"])
        generated = _parse_generated(meta.get("generated_at"))
        age_h = (now - generated).total_seconds() / 3600 if generated else None

        if age_h is not None and age_h > MAX_AGE_HOURS:
            attempts.append({"url": url, "result": "stale",
                             "age_hours": round(age_h, 2), "gw": feed_gw})
            print(f"try {url} -> stale GW{feed_gw} ({age_h:.1f}h old)")
            continue
        if expected_gw is not None and feed_gw != expected_gw:
            attempts.append({"url": url, "result": "gw_mismatch",
                             "feed_gw": feed_gw, "expected_gw": expected_gw})
            print(f"try {url} -> GW mismatch (feed GW{feed_gw}, FPL GW{expected_gw})")
            continue

        accepted = (raw, final_url, etag, normalized, feed_gw, age_h)
        attempts.append({"url": url, "result": "ok", "gw": feed_gw})
        break

    if accepted is None:
        # Ничего свежего не нашли. Честно фиксируем это в meta, чтобы
        # health-check и дашборд увидели проблему, и возвращаем код 1.
        meta = dict(previous)
        meta.update({
            "status": "unavailable",
            "last_checked_at_utc": now.isoformat(),
            "expected_fpl_gameweek": expected_gw,
            "attempts": attempts,
        })
        atomic_write_json(META, meta)
        print("ERROR: no fresh Sideline Quant feed available. Previous snapshot retained.")
        print("       xP will be empty for this gameweek; this is a real failure, not a cache miss.")
        for attempt in attempts:
            print(f"       - {attempt.get('url')}: {attempt.get('result')}")
        return 1

    raw, final_url, etag, normalized, feed_gw, age_h = accepted
    digest = hashlib.sha256(raw).hexdigest()
    fetched_at = now.isoformat()

    if digest == previous.get("payload_sha256") and SNAPSHOT.exists():
        previous.update({
            "etag": etag or previous.get("etag"),
            "last_checked_at_utc": fetched_at,
            "source_final_url": final_url,
            "status": "unchanged",
            "attempts": attempts,
        })
        atomic_write_json(META, previous)
        print(f"UNCHANGED: GW{feed_gw}; payload identical, cache retained")
        return 0

    normalized["metadata"].update({
        "fetched_at_utc": fetched_at,
        "source_final_url": final_url,
        "payload_sha256": digest,
        "attribution": ATTRIBUTION,
        "age_hours_at_fetch": round(age_h, 2) if age_h is not None else None,
    })
    atomic_write_json(SNAPSHOT, normalized)

    generated = str(normalized["metadata"]["generated_at"])
    safe_generated = generated.replace(":", "").replace("-", "").replace("+00:00", "Z").replace(".", "")
    history_path = HISTORY / f"gw{feed_gw}" / f"gw{feed_gw}_{safe_generated}_{digest[:10]}.json"
    atomic_write_json(history_path, normalized)

    meta = {
        "source": "Sideline Quant",
        "source_url": LATEST_URL,
        "source_final_url": final_url,
        "license": "CC BY 4.0",
        "attribution": ATTRIBUTION,
        "etag": etag,
        "payload_sha256": digest,
        "generated_at": generated,
        "fetched_at_utc": fetched_at,
        "last_checked_at_utc": fetched_at,
        "gameweek": feed_gw,
        "n_players": normalized["metadata"]["n_players"],
        "n_rows": normalized["metadata"]["n_rows"],
        "expected_fpl_gameweek": expected_gw,
        "age_hours_at_fetch": round(age_h, 2) if age_h is not None else None,
        "status": "updated",
        "attempts": attempts,
    }
    atomic_write_json(META, meta)
    print(f"OK: Sideline Quant GW{feed_gw}; players={meta['n_players']}; rows={meta['n_rows']}; "
          f"age={meta['age_hours_at_fetch']}h")
    print(f"Generated: {generated}")
    print(f"Saved: {SNAPSHOT.relative_to(ROOT)}")
    print(f"History: {history_path.relative_to(ROOT)}")
    print(f"Attribution: {ATTRIBUTION}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
