# FPL Intelligence - audit brief (every number is read or computed from repo files)
## 1. Exam scope
gameweeks: [12] | summary generated: 2026-11-30T17-44-38Z
GW12 snapshot forecast_2026-11-27T17-48-07Z.json generated 2026-11-27T17:48:07Z | FPL deadline 2026-11-27T18:30:00Z
CRITICAL CONTEXT: A6 fallback was introduced 2026-11-30 (commit 5c14613). The GW12 snapshot predates it,
so this exam measures the PRE-A6 model (MarkStats only, 245 players). Current model rates 674 of 675.
Do not judge the fallback or the keeper module by these metrics - they were absent from that snapshot.
## 2. Counts
```json
{
 "players": 674,
 "own_minutes_valid": 674,
 "sq_minutes_valid": 674,
 "minutes_intersection": 674,
 "own_start_valid": 674,
 "sq_start_valid": 674,
 "start_intersection": 674,
 "own_points_valid": 245,
 "sq_points_valid": 674,
 "points_intersection": 245
}
```
## 3. Points - like-for-like only (own_intersection vs sideline_quant_intersection)
| segment | n | own MAE | SQ MAE | own RMSE | SQ RMSE | own bias | SQ bias |
|---|---|---|---|---|---|---|---|
| ALL | 245 | 1.8585 | 1.9994 | 2.8994 | 2.8132 | -0.5908 | 0.0985 |
| DEF | 104 | 1.9409 | 2.0749 | 2.9062 | 2.8645 | -0.2932 | 0.3046 |
| FWD | 23 | 1.9435 | 1.9449 | 2.9522 | 2.6901 | -0.9991 | -0.3056 |
| GKP | 0 | null | null | null | null | null | null |
| MID | 118 | 1.7694 | 1.9435 | 2.8830 | 2.7911 | -0.7735 | -0.0044 |
## 4. Minutes and starts
```json
{
 "ALL": {
  "minutes": {
   "own": {
    "n": 674,
    "mae": 12.1193,
    "rmse": 21.4688,
    "bias": -1.7791
   },
   "sideline_quant": {
    "n": 674,
    "mae": 11.8123,
    "rmse": 20.5217,
    "bias": 1.8415
   },
   "own_intersection": {
    "n": 674,
    "mae": 12.1193,
    "rmse": 21.4688,
    "bias": -1.7791
   },
   "sideline_quant_intersection": {
    "n": 674,
    "mae": 11.8123,
    "rmse": 20.5217,
    "bias": 1.8415
   }
  },
  "starts": {
   "own": {
    "n": 674,
    "brier": 0.0955,
    "bias": -0.0209
   },
   "sideline_quant": {
    "n": 674,
    "brier": 0.0778,
    "bias": 0.0033
   },
   "own_intersection": {
    "n": 674,
    "brier": 0.0955,
    "bias": -0.0209
   },
   "sideline_quant_intersection": {
    "n": 674,
    "brier": 0.0778,
    "bias": 0.0033
   }
  }
 },
 "DEF": {
  "minutes": {
   "own": {
    "n": 219,
    "mae": 14.6553,
    "rmse": 24.4309,
    "bias": -1.0061
   },
   "sideline_quant": {
    "n": 219,
    "mae": 14.8552,
    "rmse": 24.5387,
    "bias": 2.641
   }
  },
  "starts": {
   "own": {
    "n": 219,
    "brier": 0.0923,
    "bias": -0.0133
   },
   "sideline_quant": {
    "n": 219,
    "brier": 0.0876,
    "bias": 0.0172
   }
  }
 },
 "FWD": {
  "minutes": {
   "own": {
    "n": 79,
    "mae": 9.6268,
    "rmse": 17.6145,
    "bias": -4.8916
   },
   "sideline_quant": {
    "n": 79,
    "mae": 7.4052,
    "rmse": 12.928,
    "bias": -0.7835
   }
  },
  "starts": {
   "own": {
    "n": 79,
    "brier": 0.0931,
    "bias": -0.0745
   },
   "sideline_quant": {
    "n": 79,
    "brier": 0.0534,
    "bias": -0.042
   }
  }
 },
 "GKP": {
  "minutes": {
   "own": {
    "n": 76,
    "mae": 2.7434,
    "rmse": 8.5192,
    "bias": -0.3566
   },
   "sideline_quant": {
    "n": 76,
    "mae": 2.3735,
    "rmse": 4.6492,
    "bias": -0.1768
   }
  },
  "starts": {
   "own": {
    "n": 76,
    "brier": 0.0084,
    "bias": -0.0041
   },
   "sideline_quant": {
    "n": 76,
    "brier": 0.0025,
    "bias": -0.0017
   }
  }
 },
 "MID": {
  "minutes": {
   "own": {
    "n": 300,
    "mae": 13.2997,
    "rmse": 22.354,
    "bias": -1.8842
   },
   "sideline_quant": {
    "n": 300,
    "mae": 13.1426,
    "rmse": 21.38,
    "bias": 2.4604
   }
  },
  "starts": {
   "own": {
    "n": 300,
    "brier": 0.1204,
    "bias": -0.0165
   },
   "sideline_quant": {
    "n": 300,
    "brier": 0.0962,
    "bias": 0.0063
   }
  }
 }
}
```
## 5. xP output facts (data/xp/gw13.csv)
rows 675 | with xP 674 | empty 1 | sources {"markstats": 243, "fpl_fallback": 432}
position/source crosstab: {"DEF/fpl_fallback": 117, "DEF/markstats": 102, "FWD/fpl_fallback": 56, "FWD/markstats": 23, "GKP/fpl_fallback": 76, "MID/fpl_fallback": 183, "MID/markstats": 118}
columns: fpl_id, web_name, team, pos, opponents, minutes_sq, p_start, p60, xg90, xa90, rate_source, xp_goals, xp_assists, xp_cs, xp_saves, xp_conceded, xp_cards, xp_app, xP, p_cs_avg
empty xP: Proctor (Sunderland MID)
## 6. Integrity checks over all rated rows
xP minus sum(components): max |residual| -0.0062 (Tete)
xp_app minus (p_start + p60): max |deviation| 0.0000 (Šeško)
xp_goals vs xg90*(minutes_sq/90)*goal_points[pos]: 0 of 674 rows deviate more than 0.01
## 7. Lowest start-probability rows - does minutes_sq already include p_start?
| player | pos | p_start | p60 | minutes_sq | xg90 | xp_goals |
|---|---|---|---|---|---|---|
| Digne | DEF | 0.0000 | 0.0000 | 0.0000 | 0.0600 | 0.0000 |
| G.Jesus | FWD | 0.0000 | 0.0000 | 0.0000 | 0.3500 | 0.0000 |
| Boscagli | DEF | 0.0000 | 0.0000 | 0.0000 | 0.0200 | 0.0000 |
| Elliott | MID | 0.0000 | 0.0000 | 0.0000 | 0.1400 | 0.0000 |
| C.Jones | MID | 0.0000 | 0.0000 | 0.0000 | 0.1400 | 0.0000 |
| Bajcetic | MID | 0.0000 | 0.0000 | 0.0000 | 0.1400 | 0.0000 |
| J.Rak-Sakyi | MID | 0.0000 | 0.0000 | 0.0000 | 0.1400 | 0.0000 |
| Cardines | DEF | 0.0000 | 0.0000 | 0.0000 | 0.0600 | 0.0000 |
Pearson corr(p_start, minutes_sq) n=674 : 0.9969
## 8. Implied team clean-sheet probability = xp_cs / p60 (6 lowest, 6 highest)
| player | team | opponents | pos | p60 | xp_cs | P(team CS) | lambda_opp |
|---|---|---|---|---|---|---|---|
| J.Murphy | Newcastle | Man Utd | MID | 0.4423 | 0.0630 | 0.1424 | 1.9489 |
| Elanga | Newcastle | Man Utd | MID | 0.7286 | 0.1040 | 0.1427 | 1.9468 |
| Barnes | Newcastle | Man Utd | MID | 0.8882 | 0.1270 | 0.1430 | 1.9450 |
| J.Ramsey | Newcastle | Man Utd | MID | 0.5032 | 0.0720 | 0.1431 | 1.9442 |
| Willock | Newcastle | Man Utd | MID | 0.5505 | 0.0790 | 0.1435 | 1.9415 |
| L.Miley | Newcastle | Man Utd | MID | 0.7730 | 0.1110 | 0.1436 | 1.9408 |
| Silva | Bournemouth | Brighton | DEF | 0.9228 | 0.8780 | 0.9515 | 0.0497 |
| Hill | Bournemouth | Brighton | DEF | 0.9047 | 0.8610 | 0.9517 | 0.0495 |
| Ajer | Brentford | Arsenal | DEF | 0.9218 | 0.9080 | 0.9850 | 0.0151 |
| Kayode | Brentford | Arsenal | DEF | 0.9347 | 0.9210 | 0.9853 | 0.0148 |
| Van den Berg | Brentford | Arsenal | DEF | 0.8706 | 0.8580 | 0.9855 | 0.0146 |
| Kelleher | Brentford | Arsenal | GKP | 0.9751 | 0.9610 | 0.9856 | 0.0145 |
## 9. Top 12 rated rows (raw csv)
```csv
fpl_id,web_name,team,pos,opponents,minutes_sq,p_start,p60,xg90,xa90,rate_source,xp_goals,xp_assists,xp_cs,xp_saves,xp_conceded,xp_cards,xp_app,xP,p_cs_avg
411,Haaland,Man City,FWD,Leeds,84.78357815399896,0.9482716562870901,0.9286608689137884,0.61,0.11,markstats,2.299,0.311,0.0,0.0,0.0,-0.0,1.8769325252008784,4.49,0.357
379,Isak,Liverpool,FWD,Sunderland,81.19777638410862,0.90654870871089,0.8816238290969136,0.68,0.08,markstats,2.454,0.217,0.0,0.0,0.0,-0.088,1.7881725378078035,4.37,0.305
249,Barry,Everton,FWD,Aston Villa,83.23349835917874,0.9226314231417481,0.9031690057265715,0.6,0.06,markstats,2.22,0.166,0.0,0.0,0.0,-0.0,1.8258004288683196,4.21,0.185
480,Gibbs-White,Nott'm Forest,MID,Hull City,85.9844071571221,0.962104808165182,0.9427448290413758,0.17,0.33,markstats,0.812,0.946,0.417,0.0,0.0,-0.0,1.9048496372065578,4.08,0.442
366,Wirtz,Liverpool,MID,Sunderland,78.22819917671364,0.8742419880715065,0.8254063655191202,0.28,0.37,markstats,1.217,0.965,0.252,0.0,0.0,-0.081,1.6996483535906268,4.05,0.305
68,Tavernier,Bournemouth,MID,Brighton,84.54767057536664,0.9416848852717035,0.9231170094047795,0.28,0.3,markstats,1.315,0.845,0.22,0.0,0.0,-0.332,1.864801894676483,3.91,0.238
467,Sels,Nott'm Forest,GKP,Hull City,86.19560795726437,0.9592184555468305,0.955595773161564,0.0,0.007058823529411765,fpl_fallback,0.0,0.02,1.69,0.665,-0.391,-0.0,1.9148142287083945,3.9,0.442
469,N.Williams,Nott'm Forest,DEF,Hull City,86.36808861883249,0.9641588556801298,0.9508551779363209,0.07,0.1,markstats,0.403,0.288,1.682,0.0,-0.392,-0.082,1.9150140336164507,3.81,0.442
53,Manzambi,Aston Villa,MID,Everton,80.73685702260508,0.9020498036576914,0.8684846968639683,0.3,0.2,markstats,1.346,0.538,0.245,0.0,0.0,-0.132,1.7705345005216597,3.77,0.282
28,Martinez,Chelsea,GKP,Crystal Palace,83.25018846173548,0.9289217661059258,0.9198666073345073,0.0,0.006239168110918545,fpl_fallback,0.0,0.017,1.087,1.301,-0.564,-0.0,1.8487883734404331,3.69,0.295
472,Murillo,Nott'm Forest,DEF,Hull City,85.1003071880676,0.9525087401783228,0.9298236128878997,0.11,0.05,markstats,0.624,0.142,1.645,0.0,-0.386,-0.315,1.8823323530662224,3.59,0.442
250,Leno,Fulham,GKP,Spurs,87.82708879091257,0.9781261959142412,0.9728967887254648,0.0,0.002941176470588235,fpl_fallback,0.0,0.009,1.264,0.895,-0.549,-0.0,1.951022984639706,3.57,0.325
```
## 10. Scoring formula reconstructed from outputs - verify against code
```text
xp_goals   = xg90 * (minutes_sq/90) * goal_points[pos]   # FWD 4, MID 5, DEF 6
xp_assists = xa90 * (minutes_sq/90) * 3
xp_cs      = P(team clean sheet) * p60 * cs_points[pos]  # MID 1, DEF/GK 4
xp_app     = p_start + p60  ==  2*p60 + max(0, p_start - p60)
xP = goals + assists + cs + saves + conceded + cards + app
```
## 11. OPEN QUESTIONS - answer each with FILE:LINE evidence
- Q1 Does minutes_sq already include start probability? xp_goals has no p_start factor: double count or omission?
- Q2 Is lam_pair called with correct home/away orientation? Compare Forest away CS vs Liverpool home CS in section 8.
- Q3 GKP own_points_valid = 0 while 76 keepers are rated. Where are keeper points dropped from snapshot/exam?
- Q4 FWD starts Brier 0.0931 vs SQ 0.0534, bias -0.0745. Propose calibration plus a test proving improvement.
- Q5 Is A6 shrinkage weight minutes/(minutes+450) justified? Propose a data-driven choice.
- Q6 Any look-ahead leakage in forecast_archive / forecast_actuals / forecast_backtest? Cite lines.
- Q7 Poisson clean sheet understates 0-0. Quantify expected gain from Dixon-Coles.
- Q8 continue-on-error on actuals/backtest/archive plus no-change-no-commit: how to detect silent failure?
- Q9 Is one gameweek (n=245) enough to claim MAE superiority? Give a power estimate and required n.
- Q10 Propose a naive baseline (last-5 form, minutes-only) and how to compare it on the SAME intersection.
## 12. Already known
FIXED: fabricated claim 'fallback validated on GW12 MAE 0.498 vs 0.542 on 431 players' removed (commit 040f580).
ACCEPTED: data/ is owned by the GitHub Actions bot; local runs are debug only.
CONSTRAINT: FPL API returns 403 from the author machine; collection runs only in CI.
