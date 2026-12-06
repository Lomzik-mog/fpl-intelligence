#!/usr/bin/env python3
"""Fetch the latest publicly available FPL squad snapshot by Team ID.

This uses the public /entry/{team_id}/event/{gw}/picks/ endpoint.
It does NOT log in, use a VPN, or store FPL credentials/cookies.
Only gameweeks whose deadline has passed are queried. The file is replaced
only after the response has been validated.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP_FILE = ROOT / "data" / "latest" / "bootstrap.json"
OUTPUT_FILE = ROOT / "data" / "latest" / "my_picks.json"
META_FILE = ROOT / "data" / "latest" / "my_picks_meta.json"
HISTORY_FILE = ROOT / "data" / "latest" / "my_history.json"
ENTRY_ID = os.environ.get("FPL_ENTRY_ID", "7443730").strip()
BASE_URL = "https://fantasy.premierleague.com/api"
USER_AGENT = "FPL-Intelligence/0.8.x (personal FPL analytics; public endpoint)"


def parse_deadline(value: str) -> datetime:
    """Parse FPL ISO timestamp into an aware UTC datetime."""
    if not value:
        raise ValueError("event has no deadline_time")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def latest_deadline_passed_event(events: list[dict], now: datetime) -> dict:
    candidates = []
    for event in events:
        try:
            deadline = parse_deadline(event.get("deadline_time", ""))
        except (TypeError, ValueError):
            continue
        if deadline <= now:
            candidates.append((deadline, event))
    if not candidates:
        raise RuntimeError("No gameweek deadline has passed yet; there is no public squad snapshot to fetch.")
    candidates.sort(key=lambda item: (item[0], int(item[1].get("id", 0))), reverse=True)
    return candidates[0][1]


def get_json(url: str) -> dict:
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise RuntimeError(f"HTTP {status} from FPL")
            body = response.read()
    except HTTPError as exc:
        detail = {
            403: "FPL returned 403 for the public picks endpoint. No file was overwritten; check Actions logs and try later.",
            404: "FPL has no public picks response for this gameweek yet (or the endpoint changed). No file was overwritten.",
            429: "FPL rate-limited the request (429). No file was overwritten; retry later.",
        }.get(exc.code, f"FPL returned HTTP {exc.code}. No file was overwritten.")
        raise RuntimeError(detail) from exc
    except URLError as exc:
        raise RuntimeError(f"Could not reach FPL API: {exc.reason}. No file was overwritten.") from exc

    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("FPL response was not valid JSON. No file was overwritten.") from exc
    if not isinstance(data, dict):
        raise RuntimeError("Unexpected FPL response shape (expected JSON object). No file was overwritten.")
    return data


def atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def main() -> int:
    if not ENTRY_ID.isdigit():
        raise RuntimeError("FPL_ENTRY_ID must contain only digits.")
    if not BOOTSTRAP_FILE.exists():
        raise RuntimeError(f"Missing {BOOTSTRAP_FILE}; run the main collect workflow first.")

    with BOOTSTRAP_FILE.open("r", encoding="utf-8") as file:
        bootstrap = json.load(file)
    events = bootstrap.get("events", [])
    now = datetime.now(timezone.utc)
    event = latest_deadline_passed_event(events, now)
    gw = int(event["id"])

    url = f"{BASE_URL}/entry/{ENTRY_ID}/event/{gw}/picks/"
    print(f"Team ID: {ENTRY_ID}")
    print(f"Latest passed deadline: GW{gw} ({event.get('deadline_time')})")
    print(f"Fetching public picks: {url}")

    picks_data = get_json(url)
    picks = picks_data.get("picks")
    if not isinstance(picks, list) or len(picks) != 15:
        count = len(picks) if isinstance(picks, list) else "missing"
        raise RuntimeError(f"Expected 15 picks, received {count}. No file was overwritten.")

    element_ids = [p.get("element") for p in picks]
    if any(not isinstance(element_id, int) for element_id in element_ids):
        raise RuntimeError("Picks contain missing/invalid player IDs. No file was overwritten.")
    if len(set(element_ids)) != 15:
        raise RuntimeError("Picks contain duplicate player IDs. No file was overwritten.")

    entry_history = picks_data.get("entry_history", {})
    response_event = entry_history.get("event") if isinstance(entry_history, dict) else None
    if response_event is not None and int(response_event) != gw:
        raise RuntimeError(
            f"FPL response is for GW{response_event}, but GW{gw} was requested. No file was overwritten."
        )

    captains = [p for p in picks if p.get("is_captain")]
    vice_captains = [p for p in picks if p.get("is_vice_captain")]
    if len(captains) != 1 or len(vice_captains) != 1:
        raise RuntimeError("Expected exactly one captain and one vice-captain. No file was overwritten.")

    # Keep the original FPL response shape so dashboard.py can read it unchanged.
    atomic_write_json(OUTPUT_FILE, picks_data)
    metadata = {
        "entry_id": int(ENTRY_ID),
        "event": gw,
        "fetched_at_utc": now.isoformat(),
        "source": "public_fpl_entry_event_picks",
        "authenticated": False,
        "picks_count": len(picks),
        "note": "Public locked squad snapshot. Transfers/draft changes for a future GW are not visible before that GW deadline.",
    }
    atomic_write_json(META_FILE, metadata)

    captain = captains[0].get("element")
    print(f"SUCCESS: saved 15 unique picks for GW{gw}; captain element ID={captain}")
    print(f"Updated: {OUTPUT_FILE.relative_to(ROOT)}")
    print(f"Metadata: {META_FILE.relative_to(ROOT)}")

    # История туров нужна, чтобы посчитать свободные трансферы: публичный
    # API не отдаёт их напрямую, но отдаёт число сделанных трансферов по
    # каждому туру, из которого накопление восстанавливается по правилам.
    try:
        history = get_json(f"{BASE_URL}/entry/{ENTRY_ID}/history/")
        rows = history.get("current") or []
        if not isinstance(rows, list) or not rows:
            print("WARN: history is empty; free transfers stay unknown")
        else:
            atomic_write_json(HISTORY_FILE, history)
            print(f"History: {HISTORY_FILE.relative_to(ROOT)} ({len(rows)} gameweeks)")
    except Exception as exc:  # история не должна валить снимок состава
        print(f"WARN: entry history not fetched: {exc}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
