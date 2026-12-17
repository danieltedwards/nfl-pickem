# NFL Pick'em ATS engine

> **GRIDIRON OS** — web dashboard over every engine (board, matchup analyzer, pick'em and parlay builders,
> custom engine builder, backtesting lab, tracker, data center). Run locally with
> `pip install -r requirements.lock.txt -r requirements-app.txt && PYTHONPATH=src uvicorn nfl_pickem.app.main:app`.
> Pages, deployment (Render / Fly.io / Docker) and limitations: [`docs/GRIDIRON_OS.md`](docs/GRIDIRON_OS.md).

A reproducible research and weekly prediction engine. It ranks both sides of every NFL game against the spread and picks the five strongest games each week. Results reports: `artifacts/reports/FINAL_REPORT.md`. Pre-declared protocol: `docs/EVALUATION_PLAN.md`.

## V2.0 (ten competing engines) — current

V1.0 is preserved unchanged: its code still runs (`python -m nfl_pickem ...`), and its configs, champion, reports and
Week 15 picks are frozen with checksums in `artifacts/v1_frozen/`. V2 lives in `src/nfl_pickem/v2/`.

Weekly (before the first kickoff of the week; about 6 minutes in total):

```bash
PYTHONPATH=src python -m nfl_pickem.v2 build --refresh-current 2026   # fresh nflverse data -> V2 features
PYTHONPATH=src python -m nfl_pickem.v2 run                            # 10 engines, walk-forward, ensemble (~4 min)
PYTHONPATH=src python -m nfl_pickem.v2 predict --season 2026 --week 16
# after the week's games:
PYTHONPATH=src python -m nfl_pickem.v2 settle --season 2026 --week 16
PYTHONPATH=src python -m nfl_pickem.v2 report                         # optional: audits + comparative report
```

* Board: `artifacts/v2/live/board_<season>_w<week>.md`. It shows the champion (ensemble) picks, the V1 picks,
  every engine's top five and every game for every engine (projected spread, expected cover margin, P(cover), SD).
* Every `predict` saves a new immutable, timestamped version in `artifacts/v2/live/versions/<season>_w<week>/` (read-only,
  `SHA256SUMS`); nothing is overwritten. The official version for a week is the latest one saved before the first kickoff
  (or one you designate before the lock). Legacy `picks_*.csv` files are kept for reference.
* Prospective record for V1 and all ten V2 engines: `artifacts/v2/live/prospective_tracker.csv`.
* Full comparison: `artifacts/v2/V2_COMPARATIVE_REPORT.md`. Protocol: `docs/V2_EVALUATION_PLAN.md`.
* The feature set is frozen in `configs/v2_feature_set.json`. Changing it means a new version, not a weekly tweak.

Honest status: the market-adjusted and regularised-regression engines went 409-343 and 408-343 (54.4%) on top-five picks in
2016–2026. That gives p ≈ 0.01 against 50%, or about 0.1 after allowing for ten engines tested. Their probability calibration is only
slightly better than a coin (Brier 0.2486 vs 0.2500), and the ensemble's is not better at all. This is an improvement on V1's 46%,
but well short of the 46/70 (66%) goal.

## Install

```bash
cd nfl-pickem
pip install -e .            # or: pip install -r requirements.lock.txt
python -m pytest -q          # 18 tests: grading, selection, leakage/as-of, spread sign
```

## One-time historical setup (about 5 minutes, about 350 MB)

```bash
python -m nfl_pickem ingest --seasons 2010:2026                 # nflverse schedules, pbp, injuries, depth charts
python -m nfl_pickem build  --seasons 2015:2026                 # games, team/QB game stats, as-of features
python -m nfl_pickem audit-data --season 2026                   # coverage, conflicts, prior-claim verification
python -m nfl_pickem backtest --season 2016:2026 --weeks 1:14 --config original
python -m nfl_pickem optimize --outer 2022:2026 --trials 2000 --seed 42 --final   # honest nested + live champion
python -m nfl_pickem insample --season 2026 --weeks 1:14 --trials 5000            # labelled IN-SAMPLE fit
```

`--config` accepts `original`, `reduced`, `original_late_info` (sensitivity), a saved model name such as `champion`, or a baseline: `favorites`, `underdogs`, `home`, `away` or `random`.

## Weekly workflow (each Tuesday to Thursday, before the first kickoff)

1. **Refresh data and get the board at consensus lines:**
   ```bash
   python -m nfl_pickem predict --season 2026 --week 16 --refresh
   ```
   This writes `artifacts/live/board_2026_w16.md` (picks plus every game ranked), with matching `.csv` and `meta_*.json` files.
2. **Enter the CBS contest lines.** Copy `data/manual/cbs_lines_TEMPLATE.csv` to `data/manual/cbs_2026_w16.csv` and add one row per game:
   `season,week,home_team,away_team,home_spread,away_spread,captured_at_utc,contest_id,source`.
   Spreads are favourite-negative, for example `LAC,SF,10.5,-10.5`. The file is checked: spreads must have opposite signs, every row needs a timestamp, and every game must match. A timestamped copy goes to `data/manual/snapshots/`.
   ```bash
   python -m nfl_pickem predict --season 2026 --week 16 --lines data/manual/cbs_2026_w16.csv
   ```
   Cover probabilities and line-dependent features are **recomputed at the CBS line**; the old score is not simply relabelled.
3. **After the week:**
   ```bash
   python -m nfl_pickem ingest --seasons 2026 --refresh --current 2026
   python -m nfl_pickem settle --season 2026 --week 16     # grades at the line used, updates artifacts/live/live_tracker.csv
   ```
   This live tracker is the only clean prospective test of the engine.
4. **Off-season:** rebuild with `build`, then re-run `optimize --final`. The previous champion is archived under `artifacts/models/champion/history/`. Do not swap champions mid-season to improve old reports.

Games that have already kicked off are excluded from the board automatically. The lock is the week's first kickoff, or "now" if you run the command after that.

## What the engine uses (all as of the lock)

| Original factor | Implementation | Status |
|---|---|---|
| Off/def matchup | opponent-adjusted net EPA/play, success rate, ratings edge vs spread | ✔ pbp |
| Home/away ATS | home team's home split vs away team's road split, shrunk (k=20) | ✔ |
| QB performance | expected starter's decayed EPA/dropback (shrunk), CPOE | ✔ |
| QB availability | expected starter vs team's regular QB: EPA delta; depth chart QB1 (2025+) | ✔ (no timestamped injury times) |
| Team ATS after W/L | cover rate after the previous SU result and after margin buckets (blowout or narrow) | ✔ |
| QB after W/L | expected QB's cover rate after his own previous start's result | ✔ |
| Recent form | last-5 ATS margin, last-5 net EPA, decayed ATS margin | ✔ |
| Other injuries | previous week's report: status × position weights | ✔ honest; current week = sensitivity only |
| Rush / pass matchups | rush EPA off vs def; pass EPA plus sack rates | ✔ |
| QB weather | QB EPA indoors or in cold vs his own baseline (shrunk) | ✔ (climatology, not forecasts) |
| Season ATS | season cover rate and margin, decayed cover rate | ✔ |
| Indoor/outdoor | team cover rate under this roof type vs overall | ✔ |
| Climate | visitor home-climate vs venue climatology delta, dome team into cold | ✔ (prior-season climatology) |
| Coaching / matchups | head coach career ATS, team-vs-opponent recent ATS | ✔ |
| Divisional | divisional cover rate in divisional games | ✔ |
| Game-time weather | **forecasts unavailable**; cold-climatology × underdog proxy | ⚠ proxy |
| Special teams | decayed special-teams EPA per game | ✔ |
| Playoff implications | win% difference late in the season (weak proxy) | ⚠ proxy |
| Rest/travel | rest difference, travel distance, time-zone shift | ✔ |

## Honesty rules built into the code

- Features use only games that ended before the lock (see `tests/test_asof.py`, which scrambles future scores and checks that features don't change).
- Scalers, calibration and model fits use only earlier data. The nested optimisation chooses each season's champion from earlier seasons only.
- Historical grading uses the nflverse `spread_line`, a closing-type line. CBS lines were not archived, so historical records are a **closing-line benchmark**.
- In-sample fits are written to separate `insample` runs and labelled as such everywhere.

## Layout

```
configs/            original, reduced, late-info sensitivity, search space
data/raw/           immutable downloads (gitignored), recorded in artifacts/manifests/data_manifest.jsonl
data/processed/     games, team/QB game stats, features (gitignored; rebuilt by `build`)
data/manual/        CBS line files, snapshots, prior chat claims for verification
src/nfl_pickem/     ingest/, features/, models/, backtest/, optimize.py, predict.py, report.py, cli.py
artifacts/runs/     every backtest/optimisation run: run.json (git commit, config hash, data hash, seed), picks, trials
artifacts/models/   frozen champion + history
artifacts/reports/  data audit, final report
artifacts/live/     weekly boards, picks, settlements, live tracker
```
