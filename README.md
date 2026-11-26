# FPL Intelligence Dashboard — v0.8.3

A personal FPL analysis dashboard built around official FPL data and MarkStats CSVs.

> **Model status:** v0.8.2 is a data-integrity and fixture-analysis patch on top of v0.8.1. It does **not** yet provide a proprietary Expected Points model. `FPL EP Next` is the estimate supplied by the FPL API. `Attack / 90` is an attacking contribution proxy, not a next-Gameweek points forecast.

## Requirements

- Python 3.10+
- Windows, macOS or Linux
- Internet access for data collection

Install dependencies:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Run the dashboard

From the repository root:

```bash
python -m streamlit run dashboard.py
```

## Update data locally

```bash
python tools/collect.py
python tools/validate_data.py
```

`tools/collect.py` downloads FPL bootstrap and fixtures, MarkStats performance tables, auxiliary datasets and FPL live data. It preserves existing files when an optional source is temporarily unavailable. Historical finished Gameweeks are backfilled to `data/history/live_gwN.json` when not already present.

The experimental `Minutes Projection v0.1` uses season-to-date minutes/starts from the bootstrap plus the latest five completed team fixtures from `data/history/live_gwN.json`. It applies FPL `chance_of_playing_next_round` when supplied and handles Blank/Double Gameweeks. It is a transparent heuristic, not a trained or calibrated model and not Expected Points. Its coverage and confidence labels must be checked before using the numbers. Mid-season club transfers can affect the season-to-date baseline.

## Refresh the MarkStats-to-FPL player mapping

After MarkStats adds or removes players, run:

```bash
python build_map.py
python tools/validate_data.py
```

The mapping is stored in `data/player_map.csv` as UTF-8 with BOM and semicolon separators. The builder avoids surname-only fuzzy matching and leaves uncertain identities for manual review. Manual overrides are kept in `build_map.py`; review them whenever the season's player pool changes.

## Refresh your team picks

Try the API fetcher:

```bash
python fetch_team.py --entry 7443730
```

You can specify a Gameweek explicitly:

```bash
python fetch_team.py --entry 7443730 --gw 12
```

The FPL API may reject direct requests from some networks. The script does not bypass anti-bot protections. When it cannot reach the endpoint, save the official `picks` JSON from a browser into `data/latest/my_picks.json`. The dashboard checks the event number and warns when the snapshot is not for the target Gameweek.

## Data layout

- `data/latest/bootstrap.json` — FPL players, clubs, events and player metadata.
- `data/latest/fixtures.json` — FPL fixture list and official difficulty ratings.
- `data/latest/my_picks.json` — optional manager squad snapshot.
- `data/markstats/pl_perf_latest.csv` — MarkStats player metrics.
- `data/markstats/team_perf_latest.csv` — MarkStats team metrics.
- `data/player_map.csv` — one-to-one mapping between MarkStats and FPL player IDs.
- `data/history/bootstrap_daily.csv` — daily FPL bootstrap snapshots.
- `data/history/live_gwN.json` — per-Gameweek FPL live statistics.
- `data/latest/collection_status.json` — timestamps and result status for collection sources.
- `data/latest/minutes_projection.csv` — experimental per-player minutes projection for the target Gameweek.
- `data/latest/minutes_model_status.json` — model version, history coverage and warnings.

## Fixture index caveat

The fixture difficulty displayed by the dashboard is an **experimental relative index**. It combines official FPL difficulty with relative MarkStats opponent xGA for attacking players and opponent xG for defenders/goalkeepers. It is not calibrated to expected points and has not yet been historically validated.

## GitHub Actions

`.github/workflows/collect.yml` runs daily at 05:00 UTC (08:00 Moscow time), validates fetched data and commits updated `data/` snapshots. The collector uses Python 3.12 in Actions.

## Privacy and secrets

Do not commit VPN credentials, cookies, session tokens, passwords or private account information. `my_picks.json` contains a public team entry snapshot but can still reveal personal game strategy; decide whether you want it in a public repository.

`find_missing.py` creates a diagnostic report for unmatched MarkStats players. It never changes the mapping and avoids surname-only candidate matching.

## Sideline Quant external projection benchmark (v0.8.4)

The collector also fetches the public next-Gameweek projections feed from
[Sideline Quant](https://sidelinequant.com/data). The feed is published under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); attribution is
shown in the dashboard and stored with each snapshot:
**Sideline Quant — https://sidelinequant.com**.

The integration uses conditional ETag requests and archives each changed
snapshot under `data/history/sideline_quant/gwN/`. This is important because
the provider publishes only the current Gameweek at its live endpoint. The
saved copy intentionally keeps the provider's model outputs and player/fixture
join IDs, but not FPL-owned fields such as price, availability, news, total
points or ownership; those continue to come from the official FPL API.

The dashboard shows Sideline Quant xP/minutes/start probabilities separately
from FPL `ep_next` and from our own experimental Minutes Model. It does not
blend these sources. For Double Gameweeks, fixture-level xP and expected
minutes are summed; start probabilities are shown as per-fixture averages.

Run `tools/fetch_sideline_quant.py` manually to refresh the feed, or use the
updated `collect` GitHub Actions workflow. If the external feed is unavailable,
the last valid snapshot is preserved and core FPL collection continues.
