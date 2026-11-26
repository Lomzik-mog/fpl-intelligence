# Changelog — v0.8.3

## Minutes Projection v0.1

- Added an experimental per-player expected-minutes projection for the target Gameweek.
- Uses season-to-date FPL minutes/starts divided by the number of team fixtures already started or finished before the target GW.
- Uses up to the latest five completed team-fixture slots from `data/history/live_gwN.json`, with recency weighting (`0.78 ** age`).
- Blends recent match evidence with the season baseline. Recent evidence gets up to 80% weight depending on how much of the five-fixture history window is actually available.
- Missing live archives are never interpreted as zero minutes; coverage is reported separately.
- Applies `chance_of_playing_next_round` when present. If the player has a non-available FPL status but no stated probability, the model suppresses the minutes projection instead of guessing.
- Handles Blank Gameweeks (0 target minutes) and Double Gameweeks (per-fixture estimate multiplied by target fixture count).
- Dashboard displays expected minutes for the target GW, start probability per fixture, recent-history sample count and a conservative coverage label.
- `tools/build_minutes_projection.py` writes `data/latest/minutes_projection.csv` and `minutes_model_status.json`.
- GitHub Actions runs unit tests and builds the minutes projection after collection.

## Limitations

- This is a transparent heuristic, not a trained or calibrated model and not Expected Points.
- The season baseline uses the player's current FPL club's started/finished fixture count. Mid-season club transfers can distort this denominator because the bootstrap season-minute total may include minutes played for a previous club.
- FPL live data aggregates statistics over a Gameweek. For DGWs, minutes/starts are divided by the number of that club's fixtures in the GW; individual match splits are unavailable in this input.
- The probability of at least one start in a DGW uses a simple independence assumption across fixtures.
- Confidence labels describe history coverage only, not proven forecast accuracy.
- A meaningful accuracy assessment requires collecting predictions before deadlines and comparing them with actual minutes after matches.
