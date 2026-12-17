# Data audit — 2026

Generated 2026-12-17 11:59 UTC. Data manifest hash `4fdf079e40ed0c7f`.

## Sources

* Schedules/scores/lines/roof/QBs: nflverse `schedules/games.csv` (GitHub release).
* Play-by-play 2010+: nflverse `pbp` releases. Injury reports: nflverse `injuries` (weekly, no timestamp).
* Depth charts 2025+: nflverse `depth_charts` (timestamped daily snapshots).
* NOT available: archived weather forecasts (Open-Meteo/NOAA unreachable from this environment), timestamped historical line snapshots, CBS contest lines (except those Dan supplied).

## Schedule completeness (2026 regular season)

272 games, 32 teams; games per team: min 17, max 17.

| week | games | completed | spread | roof_unknown | kickoff_first |
|---|---|---|---|---|---|
| 1 | 16 | 16 | 16 | 0 | 2026-09-10 00:20:00+00:00 |
| 2 | 16 | 16 | 16 | 0 | 2026-09-18 00:15:00+00:00 |
| 3 | 16 | 16 | 16 | 0 | 2026-09-25 00:15:00+00:00 |
| 4 | 16 | 16 | 16 | 0 | 2026-10-02 00:15:00+00:00 |
| 5 | 15 | 15 | 15 | 0 | 2026-10-09 00:15:00+00:00 |
| 6 | 14 | 14 | 14 | 0 | 2026-10-16 00:15:00+00:00 |
| 7 | 14 | 14 | 14 | 0 | 2026-10-23 00:15:00+00:00 |
| 8 | 14 | 14 | 14 | 0 | 2026-10-30 00:15:00+00:00 |
| 9 | 15 | 15 | 15 | 0 | 2026-11-06 01:15:00+00:00 |
| 10 | 14 | 14 | 14 | 0 | 2026-11-13 01:15:00+00:00 |
| 11 | 13 | 13 | 13 | 0 | 2026-11-20 01:15:00+00:00 |
| 12 | 16 | 16 | 16 | 0 | 2026-11-26 01:00:00+00:00 |
| 13 | 14 | 14 | 14 | 0 | 2026-12-04 01:15:00+00:00 |
| 14 | 15 | 15 | 15 | 0 | 2026-12-11 01:15:00+00:00 |
| 15 | 16 | 0 | 16 | 2 | 2026-12-18 01:15:00+00:00 |
| 16 | 16 | 0 | 16 | 3 | 2026-12-25 01:15:00+00:00 |
| 17 | 16 | 0 | 0 | 3 | 2027-01-01 01:15:00+00:00 |
| 18 | 16 | 0 | 0 | 3 | 2027-01-10 18:00:00+00:00 |

## Feature coverage

Max missing share among 60 features: x_srs_edge_f 11.8%, x_srs_edge_m 11.8%, x_abs_spread 11.8%, x_srs_edge_s 11.8%, x_spread 11.8%, x_rush_f 0.0%, x_st_f 0.0%, x_to_f 0.0%

Expected-QB source: {'depth_chart/depth_chart': 240, 'prev_starter/prev_starter': 32}

Previous-week injury report missing for 6.6% of games (Week 1 by design).

Expected starting QB at lock matched the actual starter in 92.1% of 2026 team-games (the actual starter is never used as a pre-game input).

## Source conflicts — Week 15 projected QBs

| week | team | schedule_qb | depth_chart_qb1 |
|---|---|---|---|
| 15 | NO | Spencer Rattler | Tyler Shough |

## Verification of prior chat claims (handoff §2)

### Original Week 13–14 selections

| week | pick | opponent | score | market_line | result_at_reported_line | result_at_market_line | reported | matches |
|---|---|---|---|---|---|---|---|---|
| 13 | DET -5.5 | ATL | 20-12 | -6.5 | W | W | W | yes |
| 13 | WAS -5.5 | TEN | 20-27 | -3.5 | L | L | L | yes |
| 13 | PIT +2.5 | HOU | 13-10 | +2.5 | W | W | W | yes |
| 13 | GB -6.5 | NO | 33-20 | -6.5 | W | W | W | yes |
| 13 | CLE +7.5 | CIN | 27-10 | +7 | W | W | W | yes |
| 14 | DEN -2.5 | NYJ | 24-22 | -3 | L | L | L | yes |
| 14 | CAR -5.5 | NO | 52-35 | -6 | W | W | W | yes |
| 14 | SF -5.5 | LA | 27-12 | -4.5 | W | W | W | yes |
| 14 | DET -9.5 | TEN | 31-24 | -9.5 | L | L | L | yes |
| 14 | BUF -2.5 | GB | 40-37 | -2.5 | W | W | W | yes |
| 14 | CLE -5.5 | ATL | 27-13 | -3.5 | W | W | W | yes |

### Previously reported partial backtest (teams only; graded at nflverse market line)

Lines used in the chat were not recorded, so each team is graded at the nflverse line.

| week | teams | graded_at_market | market_WLP | reported_WLP | matches |
|---|---|---|---|---|---|
| 2 | NYJ NYG LV JAX KC | WLWLL | 2-3-0 | 2-3-0 | yes |
| 3 | NYJ MIN BUF CHI SF | PWWWL | 3-1-1 | 3-1-1 | yes |
| 4 | MIN DAL SEA BUF CAR | LWPLW | 2-2-1 | 2-2-1 | yes |
| 5 | JAX TEN CHI LV MIN | LLLLW | 1-4-0 | 1-4-0 | yes |
| 6 | NYG SF KC JAX CHI | LLWLW | 2-3-0 | 2-3-0 | yes |
| 7 | SF NYJ LV NYG KC | LLLWL | 1-4-0 | 1-4-0 | yes |
| 8 | MIN DEN CHI LAR ATL | LWWWL | 3-2-0 | 3-2-0 | yes |
| 9 | NYG CLE HOU LV JAX | WWWLW | 4-1-0 | 4-1-0 | yes |
| 10 | NYG GB LV CAR SF | LLLWW | 2-3-0 | 2-3-0 | yes |
| 11 | PIT IND CIN DEN NYJ | LLLWW | 2-3-0 | 2-3-0 | yes |
| 12 | WAS SF CLE JAX BUF | WWLWP | 3-1-1 | 3-1-1 | yes |
| 13 | WAS DET PIT BUF TB | LWWLW | 3-2-0 | 3-2-0 | yes |
| 14 | LV CLE TB CHI IND | LWWLW | 3-2-0 | 3-2-0 | yes |

Market-line total: 31-31-3 (reported 31-31-3).

