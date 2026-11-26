# FPL Intelligence v0.8.4 — Sideline Quant External Forecast Benchmark

## Added
- Fetches the public Sideline Quant next-Gameweek projections JSON feed.
- Uses `If-None-Match` / ETag conditional requests and keeps the last valid snapshot on feed/network errors.
- Archives each changed projection feed under `data/history/sideline_quant/gwN/` so the provider's current-only endpoint does not erase our own forecast history.
- Stores only the provider's model-output allow-list; FPL-owned price, availability, news, total-points and ownership fields remain sourced from the official FPL API.
- Joins projections to FPL players by stable `player_id`, not names.
- Displays Sideline Quant expected points, expected minutes, start/60+ probabilities, haul probabilities and gameweek floor/ceiling separately from FPL EP Next and the project's own experimental Minutes Model.
- Handles Double Gameweeks by summing fixture-level expected points and minutes. Fixture-level start probabilities are displayed as per-fixture averages; no independence assumption is used to fabricate an “any fixture” probability.
- Shows source timestamp, model-reported validation metrics and CC BY 4.0 attribution in the dashboard.
- Adds unit tests for the feed parser, field filtering, duplicate detection, probability normalization, DGW aggregation and target-Gameweek checks.

## Important interpretation
- Sideline Quant xP is an independent external benchmark, not the project's proprietary xP model.
- Do not average it with FPL EP Next or the local Minutes Model until a date-safe historical comparison has been completed.
- The provider's public feed is fixture-grain. Per-fixture xP/e_mins are summed to a Gameweek total. Gameweek-level `gw_sigma`, `gw_p10`, `gw_p90`, `p_ge_6` and `p_ge_10` are retained once, not summed.
- Attribution is required: Sideline Quant — https://sidelinequant.com. The feed is identified as CC BY 4.0 by its publisher. Embedded FPL-owned fields are excluded from our saved copy.

## Not included
- No predicted lineup scraping from The Boot Room/StraightRed yet.
- No transfer recommendations based on Sideline Quant yet.
- No custom Expected Points model yet.
