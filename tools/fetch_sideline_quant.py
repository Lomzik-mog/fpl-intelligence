"""Fetch/cache Sideline Quant's public CC BY 4.0 feed using ETag."""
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
USER_AGENT = "FPL-Intelligence-personal-project/0.8.4 (attribution: Sideline Quant; https://sidelinequant.com)"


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


def main() -> int:
    LATEST.mkdir(parents=True, exist_ok=True)
    HISTORY.mkdir(parents=True, exist_ok=True)
    previous = {}
    if META.exists():
        try:
            previous = read_json(META)
        except Exception as exc:
            print(f"WARN: previous Sideline Quant meta unreadable: {exc}")

    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if previous.get("etag"):
        headers["If-None-Match"] = previous["etag"]
    request = urllib.request.Request(LATEST_URL, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            raw = response.read()
            response_etag = response.headers.get("ETag")
            final_url = response.geturl()
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            print("NOT MODIFIED: Sideline Quant ETag unchanged; local snapshot retained")
            return 0
        print(f"WARN: Sideline Quant HTTP {exc.code}; previous snapshot retained")
        return 0
    except Exception as exc:
        print(f"WARN: Sideline Quant fetch failed ({type(exc).__name__}: {exc}); previous snapshot retained")
        return 0

    try:
        payload = json.loads(raw.decode("utf-8-sig"))
        normalized = normalize_payload(payload)
    except Exception as exc:
        print(f"WARN: Sideline Quant payload rejected: {exc}; previous snapshot retained")
        return 0

    bootstrap_path = LATEST / "bootstrap.json"
    expected_gw = None
    if bootstrap_path.exists():
        try:
            expected_gw = current_target_gw(read_json(bootstrap_path))
        except Exception as exc:
            print(f"WARN: cannot determine target FPL GW: {exc}")

    feed_gw = int(normalized["metadata"]["gameweek"])
    if expected_gw is not None and feed_gw != expected_gw:
        print(f"WARN: Sideline Quant GW{feed_gw} != FPL target GW{expected_gw}; dashboard will not merge mismatched data")

    digest = hashlib.sha256(raw).hexdigest()
    fetched_at = dt.datetime.now(dt.timezone.utc).isoformat()
    if digest == previous.get("payload_sha256") and SNAPSHOT.exists():
        previous.update({"etag": response_etag or previous.get("etag"), "last_checked_at_utc": fetched_at, "source_final_url": final_url})
        atomic_write_json(META, previous)
        print(f"UNCHANGED: GW{feed_gw}; ETag/cache retained")
        return 0

    normalized["metadata"].update({
        "fetched_at_utc": fetched_at,
        "source_final_url": final_url,
        "payload_sha256": digest,
        "attribution": ATTRIBUTION,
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
        "etag": response_etag,
        "payload_sha256": digest,
        "generated_at": generated,
        "fetched_at_utc": fetched_at,
        "last_checked_at_utc": fetched_at,
        "gameweek": feed_gw,
        "n_players": normalized["metadata"]["n_players"],
        "n_rows": normalized["metadata"]["n_rows"],
        "expected_fpl_gameweek": expected_gw,
        "status": "updated",
    }
    atomic_write_json(META, meta)
    print(f"OK: Sideline Quant GW{feed_gw}; players={meta['n_players']}; rows={meta['n_rows']}")
    print(f"Generated: {generated}")
    print(f"Saved: {SNAPSHOT.relative_to(ROOT)}")
    print(f"History: {history_path.relative_to(ROOT)}")
    print(f"Attribution: {ATTRIBUTION}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
