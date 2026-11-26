# FPL Intelligence v0.8.5 — Minutes Comparison Dashboard

## Added
- New `⏱ Сравнение минут` dashboard tab.
- Side-by-side comparison of the local Minutes Model and Sideline Quant expected minutes for the target Gameweek.
- Comparison of start probabilities in percentage points.
- Summary measures: coverage, mean/median absolute difference, players within 10/20 minutes, and players with a gap above 20 minutes.
- Filters for all comparable players, material disagreement, close agreement, and uncomparable rows.
- Difference and agreement columns in the main player table and the user's team table.
- Sort option by absolute minutes disagreement.

## Safety and interpretation
- A player is compared only if both sources cover the same number of fixtures in the target Gameweek.
- Blank Gameweeks are not counted as model agreement.
- Missing provider rows or missing model values are never converted to zero.
- Sideline Quant probabilities are fractions (0–1); the local Minutes Model stores start probabilities as percentages (0–100). The comparison module explicitly normalizes their units to percentage points.
- The dashboard labels these statistics as **inter-model agreement**, not forecast accuracy. Accuracy requires stored predictions to be compared with actual minutes after the matches.
- No model averaging or automatic recommendation was introduced.

## Tests
- Added `tools/test_minutes_comparison.py`.
- The existing GitHub Actions test command discovers `test_*.py` in `tools`, so no workflow change is needed.
