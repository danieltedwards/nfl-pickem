# IN-SAMPLE target fit — 2026 Weeks 1–14 (NOT a held-out result)

Run `20261217T122122Z_insample_d4ac89ba13`. 5000 weighted-model configurations were searched **using 2026's own outcomes**. The record below is therefore an optimistic, in-sample fit. It is not what a deployable model would have produced in real time.

## Best in-sample record

**50-20-0** (70 picks, 14 weeks) — accuracy on decided picks 71.4% (Wilson 95% 59.9%–80.7%; week-block bootstrap 60.0%–82.9%); one-sided binomial p vs coin = 0.000; 5–0 weeks: 4; 4–1 weeks: 2

Target 46+ wins: reached; ≥2 perfect weeks: yes.

## Selection-bias context

* Across all 5000 trials, wins ranged 24–50 (median 47).
* Random five-pick strategies (5000 sims, no information): median 34 wins, 95th pct 41, 99th pct 44, max 49.
* Expected max of 5000 independent random strategies ≈ 48 wins (the searched configurations are correlated, so this is a rough guide).
* P(≥46 of 70 | fair coin) = 0.0058 for ONE pre-specified strategy.

## Same configuration applied to other seasons (generalisation check)

| season | record | acc | perfect |
|---|---|---|---|
| 2016 | 25-43-2 | 0.368 | 0 |
| 2017 | 30-37-3 | 0.448 | 0 |
| 2018 | 37-28-5 | 0.569 | 0 |
| 2019 | 39-28-3 | 0.582 | 1 |
| 2020 | 35-35-0 | 0.500 | 0 |
| 2021 | 47-23-0 | 0.671 | 1 |
| 2022 | 31-37-2 | 0.456 | 0 |
| 2023 | 32-35-3 | 0.478 | 0 |
| 2024 | 38-32-0 | 0.543 | 0 |
| 2025 | 31-39-0 | 0.443 | 0 |

Pooled other seasons: **345-337-18** (700 picks, 140 weeks) — accuracy on decided picks 50.6% (Wilson 95% 46.8%–54.3%; week-block bootstrap 46.9%–54.4%); one-sided binomial p vs coin = 0.394; 5–0 weeks: 2; 4–1 weeks: 27

## Configuration

```json
{
 "weights": {
  "off_def_matchup": 0.0,
  "home_away_ats": 0.6468809647919254,
  "qb_perf": 0.4955942713014332,
  "qb_avail": 0.0,
  "team_ats_after_result": 0.0,
  "qb_after_result": 0.0,
  "recent_form": 0.6660013631792026,
  "other_injuries": 0.5226601973001384,
  "rush_matchup": 0.7330475771500614,
  "pass_matchup": 0.0,
  "qb_weather": 0.0,
  "season_ats": 0.2690266527965532,
  "indoor_outdoor": 0.9342670872801717,
  "climate": 0.9667578646537378,
  "coaching_matchups": 0.4247534424837217,
  "divisional": 0.0,
  "weather": 0.2842332611939121,
  "special_teams": 0.0,
  "playoff": 0.8181509681323842,
  "rest_travel": 0.9959474330080118,
  "turnover_regression": 0.5746073742322204,
  "market_favorite": 0.7368496935848471
 },
 "speed": "f",
 "residualize": true,
 "signs": {},
 "late_info": false,
 "name": "weighted_search"
}
```

## Picks

| season | week | rank | pick_team | pick_spread | home_team | away_team | p_cover | exp_home_cover_margin | cover_margin | result |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026 | 1 | 1 | NO | 7.00 | DET | NO | 0.49 | -0.17 | 6.00 | W |
| 2026 | 1 | 2 | BAL | -3.00 | IND | BAL | 0.49 | -0.16 | 15.00 | W |
| 2026 | 1 | 3 | NYG | 3.00 | NYG | DAL | 0.49 | 0.13 | 11.00 | W |
| 2026 | 1 | 4 | ATL | 6.50 | PIT | ATL | 0.50 | -0.11 | -0.50 | L |
| 2026 | 1 | 5 | CIN | -3.50 | CIN | TB | 0.50 | 0.07 | 2.50 | W |
| 2026 | 2 | 1 | CLE | 8.50 | TB | CLE | 0.50 | -0.15 | 12.50 | W |
| 2026 | 2 | 2 | SEA | -3.50 | ARI | SEA | 0.50 | -0.14 | 20.50 | W |
| 2026 | 2 | 3 | NO | 8.50 | BAL | NO | 0.50 | -0.14 | 15.50 | W |
| 2026 | 2 | 4 | LV | 6.50 | LAC | LV | 0.50 | -0.13 | 18.50 | W |
| 2026 | 2 | 5 | MIN | 4.50 | CHI | MIN | 0.50 | -0.10 | 10.50 | W |
| 2026 | 3 | 1 | BUF | -7.00 | BUF | LAC | 0.49 | 0.17 | 1.00 | W |
| 2026 | 3 | 2 | ARI | 7.50 | SF | ARI | 0.50 | -0.14 | 1.50 | W |
| 2026 | 3 | 3 | CHI | 3.50 | CHI | PHI | 0.50 | 0.12 | 23.50 | W |
| 2026 | 3 | 4 | MIN | -1.50 | TB | MIN | 0.50 | -0.11 | 5.50 | W |
| 2026 | 3 | 5 | LV | 3.50 | NO | LV | 0.50 | -0.10 | 11.50 | W |
| 2026 | 4 | 1 | LV | 4.50 | LV | KC | 0.50 | 0.16 | 1.50 | W |
| 2026 | 4 | 2 | ATL | 1.50 | NO | ATL | 0.50 | -0.14 | 22.50 | W |
| 2026 | 4 | 3 | DAL | 3.00 | HOU | DAL | 0.49 | -0.13 | 7.00 | W |
| 2026 | 4 | 4 | TEN | 11.50 | BAL | TEN | 0.50 | -0.13 | 5.50 | W |
| 2026 | 4 | 5 | NYG | 2.50 | NYG | ARI | 0.50 | 0.11 | 14.50 | W |
| 2026 | 5 | 1 | BAL | 3.50 | ATL | BAL | 0.51 | -0.18 | 10.50 | W |
| 2026 | 5 | 2 | TB | 9.50 | DAL | TB | 0.50 | -0.16 | 17.50 | W |
| 2026 | 5 | 3 | MIN | -2.50 | NO | MIN | 0.50 | -0.16 | 7.50 | W |
| 2026 | 5 | 4 | IND | 3.00 | PIT | IND | 0.49 | -0.10 | -9.00 | L |
| 2026 | 5 | 5 | NYG | 3.50 | WAS | NYG | 0.50 | -0.09 | 3.50 | W |
| 2026 | 6 | 1 | KC | -7.50 | KC | LAC | 0.51 | 0.23 | 8.50 | W |
| 2026 | 6 | 2 | LV | 5.50 | LV | BUF | 0.50 | 0.15 | 2.50 | W |
| 2026 | 6 | 3 | TEN | 6.50 | IND | TEN | 0.50 | -0.14 | 12.50 | W |
| 2026 | 6 | 4 | ARI | 12.50 | LA | ARI | 0.50 | -0.11 | 14.50 | W |
| 2026 | 6 | 5 | NYJ | 7.50 | NE | NYJ | 0.50 | -0.10 | 0.50 | W |
| 2026 | 7 | 1 | CIN | -3.00 | BAL | CIN | 0.49 | -0.14 | 19.00 | W |
| 2026 | 7 | 2 | KC | 3.00 | SEA | KC | 0.49 | -0.14 | -14.00 | L |
| 2026 | 7 | 3 | NYG | 10.00 | HOU | NYG | 0.49 | -0.11 | 16.00 | W |
| 2026 | 7 | 4 | PIT | -3.00 | NO | PIT | 0.49 | -0.10 | 3.00 | W |
| 2026 | 7 | 5 | NE | 3.00 | CHI | NE | 0.49 | -0.09 | -3.00 | L |
| 2026 | 8 | 1 | NYJ | -1.50 | NYJ | LV | 0.50 | 0.12 | -6.50 | L |
| 2026 | 8 | 2 | CHI | 3.00 | SEA | CHI | 0.49 | -0.11 | 20.00 | W |
| 2026 | 8 | 3 | ATL | 2.50 | TB | ATL | 0.50 | -0.11 | -13.50 | L |
| 2026 | 8 | 4 | BUF | -3.00 | BUF | BAL | 0.49 | 0.11 | 23.00 | W |
| 2026 | 8 | 5 | ARI | 7.00 | DAL | ARI | 0.49 | -0.07 | 10.00 | W |
| 2026 | 9 | 1 | ARI | 8.50 | SEA | ARI | 0.51 | -0.25 | -5.50 | L |
| 2026 | 9 | 2 | JAX | -8.50 | BAL | JAX | 0.51 | -0.18 | 14.50 | W |
| 2026 | 9 | 3 | WAS | 4.50 | WAS | LA | 0.50 | 0.16 | -2.50 | L |
| 2026 | 9 | 4 | CLE | 4.50 | NO | CLE | 0.50 | -0.13 | 3.50 | W |
| 2026 | 9 | 5 | NYG | -3.00 | PHI | NYG | 0.49 | -0.12 | 5.00 | W |
| 2026 | 10 | 1 | PIT | 4.50 | CIN | PIT | 0.51 | -0.20 | -15.50 | L |
| 2026 | 10 | 2 | MIA | 4.50 | IND | MIA | 0.50 | -0.15 | 2.50 | W |
| 2026 | 10 | 3 | CAR | 1.50 | NO | CAR | 0.50 | -0.14 | 4.50 | W |
| 2026 | 10 | 4 | LV | 6.50 | LV | SEA | 0.50 | 0.11 | -1.50 | L |
| 2026 | 10 | 5 | KC | -3.00 | ATL | KC | 0.49 | -0.07 | 19.00 | W |
| 2026 | 11 | 1 | TEN | 7.50 | DAL | TEN | 0.51 | -0.23 | -13.50 | L |
| 2026 | 11 | 2 | TB | 3.50 | DET | TB | 0.51 | -0.22 | -6.50 | L |
| 2026 | 11 | 3 | IND | 12.50 | HOU | IND | 0.51 | -0.19 | -10.50 | L |
| 2026 | 11 | 4 | PIT | -3.50 | PHI | PIT | 0.50 | -0.13 | -6.50 | L |
| 2026 | 11 | 5 | WAS | 6.00 | WAS | CIN | 0.49 | 0.09 | 8.00 | W |
| 2026 | 12 | 1 | CLE | -6.50 | CLE | LV | 0.51 | 0.25 | -9.50 | L |
| 2026 | 12 | 2 | SF | 1.50 | SF | SEA | 0.51 | 0.18 | 4.50 | W |
| 2026 | 12 | 3 | NYG | -4.50 | IND | NYG | 0.50 | -0.16 | -0.50 | L |
| 2026 | 12 | 4 | BAL | 6.50 | HOU | BAL | 0.50 | -0.11 | 3.50 | W |
| 2026 | 12 | 5 | PIT | 4.50 | PIT | DEN | 0.50 | 0.11 | 26.50 | W |
| 2026 | 13 | 1 | DET | -6.50 | ATL | DET | 0.51 | -0.29 | 1.50 | W |
| 2026 | 13 | 2 | WAS | -3.50 | TEN | WAS | 0.51 | -0.24 | -10.50 | L |
| 2026 | 13 | 3 | CAR | 6.50 | MIN | CAR | 0.51 | -0.17 | -6.50 | L |
| 2026 | 13 | 4 | PIT | 2.50 | PIT | HOU | 0.50 | 0.17 | 5.50 | W |
| 2026 | 13 | 5 | GB | -6.50 | NO | GB | 0.50 | -0.13 | 6.50 | W |
| 2026 | 14 | 1 | TB | 2.50 | BAL | TB | 0.50 | -0.16 | 3.50 | W |
| 2026 | 14 | 2 | NYG | 9.50 | SEA | NYG | 0.50 | -0.14 | -18.50 | L |
| 2026 | 14 | 3 | NE | 4.50 | NE | MIN | 0.50 | 0.10 | 3.50 | W |
| 2026 | 14 | 4 | LV | -3.00 | LV | LAC | 0.49 | 0.10 | -26.00 | L |
| 2026 | 14 | 5 | WAS | 3.00 | WAS | HOU | 0.49 | 0.09 | 6.00 | W |