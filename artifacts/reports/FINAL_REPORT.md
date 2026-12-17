# NFL Pick'em ATS engine — final report

Generated 2026-12-17 12:34 UTC. Target: Weeks 1–14 of 2026, five distinct games per week (70 picks). Grading line: nflverse `spread_line` (closing-type consensus); CBS contest lines were not archived, so all historical records are a closing-line benchmark.

## Direct answers

* **Honest held-out record for 2026 W1–14 (nested walk-forward, champion chosen only from 2016–2025):** 32-37-1, 0 perfect week(s). 46+ wins: no; ≥2 perfect weeks: no.
* **Retrospective best fit (IN-SAMPLE, tuned on 2026's own outcomes):** 50-20-0, 4 perfect week(s). 46+ wins: yes; ≥2 perfect weeks: yes. This is not a deployable historical result.
* **Pooled honest outer seasons 2022–2026:** **178-164-8** (350 picks, 70 weeks) — accuracy on decided picks 52.0% (Wilson 95% 46.8%–57.3%; week-block bootstrap 46.3%–58.0%); one-sided binomial p vs coin = 0.241; 5–0 weeks: 1; 4–1 weeks: 11.
* **Prospective generalisation remains unknown.** The only clean test is the live tracker from Week 15 on.

## Honest nested walk-forward results

| outer_season | inner_seasons | champion_family | record | perfect | weighted_best_outer | regression_best_outer |
|---|---|---|---|---|---|---|
| 2022 | 2016-2021 | weighted | 42-26-2 | 0 | 42-26-2 | 42-26-2 |
| 2023 | 2016-2022 | weighted | 34-33-3 | 0 | 34-33-3 | 33-33-4 |
| 2024 | 2016-2023 | weighted | 34-35-1 | 0 | 34-35-1 | 34-33-3 |
| 2025 | 2016-2024 | weighted | 36-33-1 | 1 | 36-33-1 | 40-30-0 |
| 2026 | 2016-2025 | weighted | 32-37-1 | 0 | 32-37-1 | 32-36-2 |

Inner-search objective vs out-of-sample result shows the overfitting gap: the best of 2,000 weighted configurations reaches ~60% on the seasons it was tuned on and regresses toward ~50% on the next season.

## Benchmarks

| model | 2026 W1-14 | 2026 5-0 wks | 2016-2026 W1-14 | 2016-26 acc |
|---|---|---|---|---|
| Original 20-factor (frozen) | 37-30-3 | 1 | 350-404-16 | 0.464 |
| Reduced-feature reconstruction | 37-31-2 | 1 | 349-401-20 | 0.465 |
| Original + current-week injuries (sensitivity) | 37-29-4 | 2 | 354-397-19 | 0.471 |
| Baseline: favorites | 36-31-3 | 1 | 368-389-13 | 0.486 |
| Baseline: underdogs | 34-33-3 | 0 | 395-362-13 | 0.522 |
| Baseline: home | 33-35-2 | 1 | 371-383-16 | 0.492 |
| Baseline: away | 37-30-3 | 1 | 371-380-19 | 0.494 |

Random five-pick strategy on 2026 W1–14 (10,000 sims): median 34 wins, 5th–95th pct 27–41, P(≥46) = 0.0027, mean perfect weeks 0.38, P(≥2 perfect) = 0.054.

Exact binomial for one pre-specified strategy: P(≥46/70) = 0.0058; P(5–0 in a week) = 1/32 (ignoring pushes).

## Honest 2026 picks (held-out champion)

**32-37-1** (70 picks, 14 weeks) — accuracy on decided picks 46.4% (Wilson 95% 35.1%–58.0%; week-block bootstrap 34.3%–57.1%); one-sided binomial p vs coin = 0.765; 5–0 weeks: 0; 4–1 weeks: 1

| season | week | rank | pick_team | pick_spread | home_team | away_team | p_cover | exp_home_cover_margin | cover_margin | result |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026 | 1 | 1 | GB | 1.50 | MIN | GB | 0.53 | -1.01 | -15.50 | L |
| 2026 | 1 | 2 | PHI | -6.00 | PHI | WAS | 0.51 | 0.87 | -4.00 | L |
| 2026 | 1 | 3 | PIT | -6.50 | PIT | ATL | 0.52 | 0.82 | 0.50 | W |
| 2026 | 1 | 4 | CHI | -3.00 | CAR | CHI | 0.51 | -0.73 | 19.00 | W |
| 2026 | 1 | 5 | LA | -3.50 | LA | SF | 0.52 | 0.67 | -23.50 | L |
| 2026 | 2 | 1 | BAL | -8.50 | BAL | NO | 0.54 | 1.28 | -15.50 | L |
| 2026 | 2 | 2 | PIT | 4.50 | NE | PIT | 0.53 | -0.93 | -12.50 | L |
| 2026 | 2 | 3 | TB | -8.50 | TB | CLE | 0.53 | 0.91 | -12.50 | L |
| 2026 | 2 | 4 | LAC | -6.50 | LAC | LV | 0.52 | 0.59 | -18.50 | L |
| 2026 | 2 | 5 | LA | -6.50 | LA | NYG | 0.52 | 0.58 | 15.50 | W |
| 2026 | 3 | 1 | TB | 1.50 | TB | MIN | 0.54 | 1.33 | -5.50 | L |
| 2026 | 3 | 2 | LAC | 7.00 | BUF | LAC | 0.52 | -1.28 | -1.00 | L |
| 2026 | 3 | 3 | CAR | -2.50 | CLE | CAR | 0.53 | -1.15 | -5.50 | L |
| 2026 | 3 | 4 | ARI | 7.50 | SF | ARI | 0.53 | -0.85 | 1.50 | W |
| 2026 | 3 | 5 | LA | 1.50 | DEN | LA | 0.52 | -0.73 | -2.50 | L |
| 2026 | 4 | 1 | PIT | -2.50 | CLE | PIT | 0.55 | -1.82 | -5.50 | L |
| 2026 | 4 | 2 | LAC | 7.00 | SEA | LAC | 0.52 | -1.25 | -0.00 | P |
| 2026 | 4 | 3 | MIA | 10.00 | MIN | MIA | 0.52 | -1.10 | 5.00 | W |
| 2026 | 4 | 4 | HOU | -3.00 | HOU | DAL | 0.52 | 1.07 | -7.00 | L |
| 2026 | 4 | 5 | KC | -4.50 | LV | KC | 0.52 | -0.68 | -1.50 | L |
| 2026 | 5 | 1 | PHI | 7.50 | JAX | PHI | 0.53 | -0.86 | 5.50 | W |
| 2026 | 5 | 2 | ATL | -3.50 | ATL | BAL | 0.52 | 0.77 | -10.50 | L |
| 2026 | 5 | 3 | PIT | -3.00 | PIT | IND | 0.51 | 0.75 | 9.00 | W |
| 2026 | 5 | 4 | LV | 3.50 | NE | LV | 0.52 | -0.63 | -24.50 | L |
| 2026 | 5 | 5 | GB | 1.50 | GB | CHI | 0.52 | 0.53 | 25.50 | W |
| 2026 | 6 | 1 | LAC | 7.50 | KC | LAC | 0.53 | -1.18 | -8.50 | L |
| 2026 | 6 | 2 | NYJ | 7.50 | NE | NYJ | 0.52 | -0.81 | 0.50 | W |
| 2026 | 6 | 3 | WAS | 7.50 | SF | WAS | 0.52 | -0.76 | 1.50 | W |
| 2026 | 6 | 4 | ARI | 12.50 | LA | ARI | 0.52 | -0.60 | 14.50 | W |
| 2026 | 6 | 5 | DAL | -1.50 | GB | DAL | 0.52 | -0.55 | -11.50 | L |
| 2026 | 7 | 1 | PHI | 4.50 | PHI | DAL | 0.52 | 0.82 | -12.50 | L |
| 2026 | 7 | 2 | ATL | 2.50 | ATL | SF | 0.52 | 0.65 | 11.50 | W |
| 2026 | 7 | 3 | MIA | 3.50 | NYJ | MIA | 0.52 | -0.65 | 6.50 | W |
| 2026 | 7 | 4 | BAL | 3.00 | BAL | CIN | 0.50 | 0.62 | -19.00 | L |
| 2026 | 7 | 5 | LA | -3.50 | LV | LA | 0.51 | -0.48 | 10.50 | W |
| 2026 | 8 | 1 | PHI | 6.00 | WAS | PHI | 0.52 | -1.31 | -11.00 | L |
| 2026 | 8 | 2 | LAC | 6.50 | LA | LAC | 0.52 | -0.70 | -8.50 | L |
| 2026 | 8 | 3 | TB | -2.50 | TB | ATL | 0.52 | 0.60 | 13.50 | W |
| 2026 | 8 | 4 | MIA | 7.00 | MIA | NE | 0.50 | 0.58 | 2.00 | W |
| 2026 | 8 | 5 | ARI | 7.00 | DAL | ARI | 0.50 | -0.56 | 10.00 | W |
| 2026 | 9 | 1 | BAL | 8.50 | BAL | JAX | 0.55 | 1.77 | -14.50 | L |
| 2026 | 9 | 2 | NO | -4.50 | NO | CLE | 0.52 | 0.64 | -3.50 | L |
| 2026 | 9 | 3 | TB | 6.50 | CHI | TB | 0.52 | -0.60 | 3.50 | W |
| 2026 | 9 | 4 | GB | 3.00 | NE | GB | 0.50 | -0.58 | 21.00 | W |
| 2026 | 9 | 5 | SEA | -8.50 | SEA | ARI | 0.52 | 0.57 | 5.50 | W |
| 2026 | 10 | 1 | TEN | 10.50 | TEN | JAX | 0.53 | 1.07 | -6.50 | L |
| 2026 | 10 | 2 | PIT | 4.50 | CIN | PIT | 0.53 | -0.91 | -15.50 | L |
| 2026 | 10 | 3 | NYJ | 8.50 | NYJ | BUF | 0.52 | 0.80 | -10.50 | L |
| 2026 | 10 | 4 | NO | -1.50 | NO | CAR | 0.52 | 0.74 | -4.50 | L |
| 2026 | 10 | 5 | IND | -4.50 | IND | MIA | 0.52 | 0.70 | -2.50 | L |
| 2026 | 11 | 1 | PHI | 3.50 | PHI | PIT | 0.53 | 1.15 | 6.50 | W |
| 2026 | 11 | 2 | LV | 11.50 | DEN | LV | 0.53 | -1.12 | -2.50 | L |
| 2026 | 11 | 3 | NYG | 6.00 | NYG | JAX | 0.51 | 0.92 | 11.00 | W |
| 2026 | 11 | 4 | MIA | 16.50 | BUF | MIA | 0.52 | -0.82 | -0.50 | L |
| 2026 | 11 | 5 | CHI | -11.50 | CHI | NO | 0.52 | 0.81 | -3.50 | L |
| 2026 | 12 | 1 | LV | 6.50 | CLE | LV | 0.53 | -1.10 | 9.50 | W |
| 2026 | 12 | 2 | GB | 2.50 | LA | GB | 0.53 | -0.95 | -10.50 | L |
| 2026 | 12 | 3 | HOU | -6.50 | HOU | BAL | 0.52 | 0.81 | -3.50 | L |
| 2026 | 12 | 4 | CIN | -9.50 | CIN | NO | 0.52 | 0.77 | 0.50 | W |
| 2026 | 12 | 5 | CAR | 3.50 | TB | CAR | 0.52 | -0.60 | 21.50 | W |
| 2026 | 13 | 1 | ARI | 3.50 | ARI | PHI | 0.54 | 1.45 | 4.50 | W |
| 2026 | 13 | 2 | NE | 8.50 | NE | BUF | 0.54 | 1.21 | 10.50 | W |
| 2026 | 13 | 3 | MIA | 16.50 | DEN | MIA | 0.53 | -1.00 | -14.50 | L |
| 2026 | 13 | 4 | ATL | 6.50 | ATL | DET | 0.53 | 0.85 | -1.50 | L |
| 2026 | 13 | 5 | CLE | 7.00 | CLE | CIN | 0.51 | 0.76 | 24.00 | W |
| 2026 | 14 | 1 | CAR | -6.00 | CAR | NO | 0.52 | 1.33 | 11.00 | W |
| 2026 | 14 | 2 | BAL | -2.50 | BAL | TB | 0.53 | 0.99 | -3.50 | L |
| 2026 | 14 | 3 | MIA | 16.50 | MIA | CHI | 0.53 | 0.87 | 10.50 | W |
| 2026 | 14 | 4 | NE | 4.50 | NE | MIN | 0.52 | 0.72 | 3.50 | W |
| 2026 | 14 | 5 | CLE | -3.50 | CLE | ATL | 0.51 | 0.46 | 10.50 | W |

## In-sample report

See `artifacts/runs/20261217T122122Z_insample_d4ac89ba13/insample_report.md`.

## Current week board

See `artifacts/live/board_2026_w15.md`.
