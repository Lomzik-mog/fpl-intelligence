"""Build and save the experimental minutes projection snapshot."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.minutes_model import build_minutes_projection  # noqa: E402

DATA = ROOT / "data"
LATEST = DATA / "latest"
HISTORY = DATA / "history"


def main() -> int:
    with (LATEST / "bootstrap.json").open("r", encoding="utf-8") as file:
        bootstrap = json.load(file)
    with (LATEST / "fixtures.json").open("r", encoding="utf-8") as file:
        fixtures = json.load(file)

    target = next((e for e in bootstrap["events"] if e.get("is_next")), None)
    if target is None:
        target = next((e for e in bootstrap["events"] if e.get("is_current") and not e.get("finished")), None)
    if target is None:
        target = next((e for e in bootstrap["events"] if not e.get("finished")), None)
    if target is None:
        raise RuntimeError("Не удалось определить целевой Gameweek")

    projection, metadata = build_minutes_projection(
        bootstrap=bootstrap,
        fixtures=fixtures,
        history_dir=HISTORY,
        target_gw=int(target["id"]),
        lookback_fixtures=5,
    )
    LATEST.mkdir(parents=True, exist_ok=True)
    projection.to_csv(LATEST / "minutes_projection.csv", index=False, encoding="utf-8-sig")
    (LATEST / "minutes_model_status.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Minutes model: {metadata['model_version']}")
    print(f"Target GW: {metadata['target_gw']}")
    print(f"Live history available: {metadata['live_gws_available']}")
    print(
        "Projected players: "
        f"{metadata['players_with_minutes_projection']}/{metadata['players_total']}"
    )
    print(f"Players with recent live data: {metadata['players_with_recent_live_history']}")
    print(f"Saved: data/latest/minutes_projection.csv")
    print(f"Saved: data/latest/minutes_model_status.json")
    if metadata["live_history_errors"]:
        for error in metadata["live_history_errors"]:
            print(f"WARN: {error}")
    if metadata["players_with_recent_live_history"] == 0:
        print("WARN: no completed-GW live archives found; using season baseline only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
