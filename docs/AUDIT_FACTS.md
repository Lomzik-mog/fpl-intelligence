# FPL Intelligence - machine-generated facts (01.12.2026, after 8 patches)
Every number below was computed from repo files by a script, not typed by a human.
Independently reproduce each one with your own code before accepting it.

## 2. Coverage of data/xp/gw13.csv
rows 675 | rated 675 | empty 0 | sources {"markstats": 243, "fpl_fallback": 432}
crosstab {"DEF/fpl_fallback": 117, "DEF/markstats": 102, "FWD/fpl_fallback": 56, "FWD/markstats": 23, "GKP/fpl_fallback": 76, "MID/fpl_fallback": 183, "MID/markstats": 118}
empty xP: 

## 3. Formula integrity over all rated rows
xP minus sum(9 components): max |residual| 0.0070 (Martinez); rounding bound 0.008
xp_app minus (p_start+p60): max |deviation| 0.0000
xp_goals vs xg90*(minutes_sq/90)*GOAL_PTS[pos]: 0 of 675 rows deviate >0.01
rows with nonzero xp_bonus or xp_defcon: 539 of 675
mean xp_bonus 0.0901 | mean xp_defcon 0.1185
components in xP: goals, assists, cs, saves, conceded, cards, bonus, defcon, app
threshold rule: saves = E[floor(Poisson(saves90*mins/90)/3)], conceded = E[floor(Poisson(lam_opp*mins/90)/2)]

## 4. Exam GW12 (pre-A6 model, MarkStats only)
gameweeks [12] | counts {"players": 674, "own_minutes_valid": 674, "sq_minutes_valid": 674, "minutes_intersection": 674, "own_start_valid": 674, "sq_start_valid": 674, "start_intersection": 674, "own_points_valid": 245, "sq_points_valid": 674, "points_intersection": 245}
| segment | n | own MAE | SQ MAE | own RMSE | SQ RMSE | own bias | SQ bias |
|---|---|---|---|---|---|---|---|
| ALL | 245 | 1.8585 | 1.9994 | 2.8994 | 2.8132 | -0.5908 | 0.0985 |
| DEF | 104 | 1.9409 | 2.0749 | 2.9062 | 2.8645 | -0.2932 | 0.3046 |
| FWD | 23 | 1.9435 | 1.9449 | 2.9522 | 2.6901 | -0.9991 | -0.3056 |
| GKP | 0 | null | null | null | null | null | null |
| MID | 118 | 1.7694 | 1.9435 | 2.8830 | 2.7911 | -0.7735 | -0.0044 |
minutes own {"n": 674, "mae": 12.1193, "rmse": 21.4688, "bias": -1.7791} SQ {"n": 674, "mae": 11.8123, "rmse": 20.5217, "bias": 1.8415} | starts brier own {"n": 674, "brier": 0.0955, "bias": -0.0209} SQ {"n": 674, "brier": 0.0778, "bias": 0.0033}

## 5. Paired statistics on the SAME 245 players (computed from gw12_rows.csv)
MAE own 1.8585 SQ 1.9994 | bias own -0.5908 SQ 0.0985
RMSE own 2.8994 SQ 2.8132
sd|e| own 2.2300 SQ 1.9831 | corr(|e_own|,|e_sq|) 0.9323
paired gain mean 0.1409 sd 0.8120 SE 0.0519 t 2.72 | 95% CI 0.0392 .. 0.2426
with DEFF 1.7 (within-gw clustering) t = 2.08

## 6. Median vs mean (why MAE and RMSE disagree)
actual mean 2.5796 median 2.0000 | own pred mean 1.9888 | SQ pred mean 2.6781
median minus mean -0.5796 vs own bias -0.5908 -> own model targets the median

## 7. MAE by own_xP bucket (own advantage lives in low buckets)
| own_xP | n | own MAE | SQ MAE |
|---|---|---|---|
| [0,1) | 49 | 0.7280 | 0.8555 |
| [1,2) | 66 | 1.5879 | 1.8801 |
| [2,3) | 83 | 2.2645 | 2.3161 |
| [3,4) | 42 | 2.4421 | 2.5574 |
| [4,99) | 5 | 4.8700 | 4.8413 |

## 8. Decision metrics (ranking quality)
Spearman own 0.4725 | SQ 0.4876
top1 actual mean: own 9.0000 | SQ 7.0000 | best possible 14.0000
top5 actual mean: own 8.2000 | SQ 2.8000 | best possible 13.2000
top20 actual mean: own 4.4000 | SQ 5.3000 | best possible 10.4500

## 9. Sideline Quant per-player bonus and defcon (aggregated)
sq_bonus_mean_gw n=675 mean 0.0901
sq_xp_defcon_gw n=675 mean 0.1185
sq_p_defcon_mean n=675 mean 0.0593
sq_xP_gw n=675 mean 1.3384
sq_e_mins_gw n=675 mean 30.5986
sq_p_start_mean n=675 mean 0.3237
check: sq_xp_defcon_gw should equal 2 * sq_p_defcon_mean (threshold rule)
check: sq_bonus_mean_gw * players should be close to 60 (league distributes 3+2+1 per match)

## 10. FPL scoring identity verified on all 675 players
mismatches 0 of 675 (formula: appearance + goals*GP + assists*3 + CS*CSP + floor(saves/3) - floor(gc/2) - cards + pens + own + bonus + defcon(2 if threshold))
threshold effects measured: GKP saves linear 1.0000 vs floor 0.6500 (over-credit 0.3500) | conceded linear 0.7208 vs floor 0.5500 (over-penalty 0.1708)

## 11. Home/away calibration on 120 finished matches
league_avg (MarkStats mean xG 11v11) 1.3605 | current HOME_ADV 1.10 AWAY_ADV 0.95 ratio 1.1579
actual goals home 1.5667 away 1.2333 | ratio 1.2703
Poisson MLE h 1.1624 a 0.9080 ratio 1.2802
bootstrap 95% CI of ratio 1.0240 .. 1.5807 | current 1.1579 inside? True -> DECISION: constants NOT changed
clean sheet: HOME pred 0.2930 actual 0.3000 (-0.0070) | AWAY pred 0.2432 actual 0.2667 (-0.0235) with current constants
with MLE constants the AWAY clean-sheet error becomes -0.0414 (worse) -> fitting to 120 matches would hurt

## 12. Look-ahead protection (timestamps)
GW12 deadline 2026-11-27T18:30:00Z | 5 pre-match snapshots | latest 2026-11-27T17:48:07Z
GW13 deadline 2026-12-01T18:30:00Z | 10 pre-match snapshots | latest 2026-12-01T10:37:20Z
exam rule (forecast_backtest.py:112-134): filter target_gw==gw AND is_pre_match, then take LATEST by timestamp

## 13. pipeline_health.json
ok False | problems ["экзамен не отработал туры: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11"]
checks {"next_gw": 13, "snapshot_gws": [12, 13], "last_snapshot_age_hours": 0.0, "next_gw_snapshot": true, "next_gw_xp_file": true, "ready_gws": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], "exam_gws": [12], "actuals_missing": [], "exam_missing": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]}
