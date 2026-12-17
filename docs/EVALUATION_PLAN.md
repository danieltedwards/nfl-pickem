# Pre-declared evaluation plan (frozen before any 2026 model results were computed)

Written 2026-12-17, before running any model or optimizer on 2026 outcomes.
Changing this plan after seeing 2026 results would invalidate the "held-out" label.

## Data
- Primary source: nflverse `schedules/games.csv` (scores, `spread_line`, roof, rest, QBs, coaches),
  nflverse play-by-play 2012–2026, nflverse weekly injury reports, nflverse 2026 depth charts.
- Line used for grading in all historical backtests: nflverse `spread_line` (a closing-type
  consensus line). This is a **closing-line benchmark**: CBS contest lines and Thursday-lock
  snapshots are not archived for past weeks. Where Dan supplied CBS lines (Weeks 13–14, 2026),
  picks are also graded at those lines.
- Weather forecasts are unavailable (no reachable archive). Only pre-game-knowable weather proxies
  are used: roof type and venue/month climatology computed from *prior seasons'* observations.

## Time discipline
- Weekly lock = first kickoff of the week (ET converted to UTC). Features use only games whose
  final whistle (kickoff + 4h) precedes the lock. Models are trained only on games completed
  before the lock.
- Expected starting QB = depth-chart QB1 at lock when a timestamped depth chart exists, else the QB
  who started the team's previous game. The actual starter is never used as a pre-game input.
- Injury reports carry no publication timestamp. The honest feature uses the team's *previous*
  week's report (known at lock). A "late info" variant using the current week's report is a
  labeled sensitivity only, never part of an honest headline record.

## Selection
- Per game choose the side with higher P(cover); rank all games; take top 5 distinct games.
  Tie-break by game_id. No exclusion by spread size, home/away, or favorite/underdog.
- 5–0 = five wins, no pushes. Accuracy = W/(W+L); also W/total and pushes.

## Protocol
1. Baselines on 2018–2026 W1–14: random (10,000 sims), all favorites, all home, all underdogs,
   original subjective 20-factor weights (unchanged), reduced-feature weights.
2. Nested walk-forward optimization. For each outer test season S in {2022, 2023, 2024, 2025, 2026}:
   search parameters using only seasons 2016..S-1 (objective computed on those seasons' Weeks 1–14,
   models fit only on games before each lock), freeze the champion, then evaluate S Weeks 1–14 once.
   The 2026 record from this procedure is the **honest held-out record**.
3. Objective (inner): mean top-5 wins per week − 0.25 × SD of per-season mean wins + 0.05 × perfect-week rate.
4. Budget: 2,000 trials per outer fold for the weighted model family; up to 300 configs for the
   regression families. All trials logged.
5. Separately labeled **in-sample target fit**: search directly on 2026 W1–14 outcomes to see whether
   46/70 and ≥2 perfect weeks are attainable at all. Reported only as in-sample, with a
   best-of-N random-model null distribution to quantify selection bias, and evaluated on 2023–2025
   to show how it generalizes.
6. Uncertainty: Wilson interval, exact binomial tail, week-block bootstrap, random-selection benchmark.
