# V2.0 pre-declared evaluation plan

Written 2026-12-17 14:00 UTC, before any V2 model was fit or evaluated.

## Periods
| Period | Seasons (Weeks 1–14 unless noted) | Use |
|---|---|---|
| Warm-up / training only | 2012–2015 | feature history, model training |
| Development (outer folds) | 2016–2024 | model comparison, hyper-parameter selection, ablation decisions |
| Validation (untouched by V2 decisions) | 2025 W1–14, 2026 W1–14 | evaluated once, after all V2 choices are frozen |
| Prospective | 2026 Week 15 onward | live tracker (V1 and V2 picks side by side) |

Caveat: 2026 W1–14 outcomes were already seen while building V1, so 2026 is "untouched by V2
decisions", not pristine. 2025 W1–14 is the cleaner validation season. The live weeks are the only
truly prospective test.

## Leakage rules
- Weekly lock = first kickoff of the week. Every feature uses only games that ended before the lock.
- Injury reports: final game-status reports (published ~Friday) are NOT available at a Thursday lock.
  Honest injury features use (a) the previous week's report and (b) snap-count absences from the
  previous game. Current-week reports are a labelled sensitivity only.
- Starting QB: depth-chart QB1 at lock (2025+), otherwise the previous game's starter.
- Weather: observed kickoff weather is never a feature. Only roof type and prior-season venue
  climatology are. Observed weather is used for descriptive breakdowns only.
- Lines: the only line archived for 2021–2026 is the nflverse closing-type `spread_line`. Primary
  records use it as BOTH the feature line and the grading line ("closing-line benchmark": the market
  is at its sharpest). Line movement (close − early) is post-lock information and is never a feature.
  For 2016–2020 an earlier snapshot (`sc_lines`) exists: an early-line experiment uses it as the
  feature and grading line, and reports closing-line value (CLV) of the picks.

## Engines (each outputs projected home margin, expected cover margin, calibrated P(cover), predictive SD)
1 original weighted (V1 config, frozen) · 2 optimised weighted (V2 groups) · 3 Elo · 4 opponent-adjusted
EPA · 5 regularised regression · 6 gradient-boosted trees · 7 random forest · 8 Bayesian hierarchical
(conjugate Gaussian team effects) · 9 market-adjusted margin · 10 ensemble of models validated on
earlier seasons.

## Nested walk-forward
Every engine produces out-of-sample predictions for 2016–2026 using only data before each lock.
For outer season S: hyper-parameters, calibration maps and ensemble weights are chosen using only
seasons < S. Optimised-weighted search: 1,000 trials per fold, final weights = mean of the top 2% of
trials (robust to single-trial luck).

## Selection metric (inner)
Primary: Brier score of calibrated P(cover) on ALL games (far less noisy than top-5 wins).
Secondary (reported, tie-break only): top-5 wins/week, perfect weeks, SD of per-season accuracy.
No parameter is chosen because it reached 46+ wins.

## Ablation (development seasons 2019–2024 only)
Base engines: market-adjusted ridge (9) and optimised-weighted index. For each feature group, refit
without it. A group is removed if removing it improves Brier in ≥ 4 of 6 development seasons AND on
average. The pruned set is frozen before validation.

## Reported per engine
Top-5 W-L-P, perfect weeks, all-games ATS accuracy, Brier, log loss, calibration (slope, ECE), MAE of
projected spread vs result (vs market MAE), CLV (2016–2020), breakdowns by season, week, spread size,
home/away, favourite/underdog, roof and observed weather.

## Amendment 1 (2026-12-17 14:10 UTC, development data only; validation seasons untouched)
The declared ablation averaged the market-ridge and optimised-weighted engines. The weighted engine's
random search proved too noisy to be an ablation base: its baseline Brier varies by SD 0.00016 across
seeds (range 0.24969–0.25010), and removing almost any group "helped" because the search simply has fewer
dimensions. Groups are therefore judged on the deterministic market-ridge engine alone, with the same rule
(removal improves Brier in ≥ 4 of 6 seasons, 2019–2024, and on average). Results: `artifacts/v2/ablation_ridge.csv`
(original combined table: `artifacts/v2/ablation.csv`). No group's effect is statistically significant (|t| < 2).
"Retain all 20 original factors" is honoured: all 20 are still computed, shown on the board and used by the
original-weights engine; groups failing ablation are excluded only from the fitted engines' feature set.

## Amendment 2 — live champion rule (declared 2026-12-17 14:12 UTC, before any engine's final results were seen)
The V2 live selection engine is the ensemble (engine 10), whose members and weights are re-derived each
season from earlier seasons only. The weekly board also lists every engine's own five picks for comparison.
If the ensemble's development-period (2016–2024) mean Brier is not below 0.25, the board must state that
no engine has demonstrated skill against the line. V1's frozen champion keeps being tracked alongside.
