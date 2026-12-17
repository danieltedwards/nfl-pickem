# GRIDIRON OS

**Live site (GitHub Pages, free): https://danieltedwards.github.io/nfl-pickem/**

GRIDIRON OS is a web dashboard over the nfl-pickem engines. It covers V1 frozen, V2's ten engines, the retrospective 50–20 configuration and any custom configurations you build. Every number on every page comes from the stored engine outputs or from a job you run. The only hand-entered values are your contest lines, your selections and your settings.

![Command Center](screenshots/command.png)

## Pages

| Page | What it does |
|---|---|
| **Command Center** (`/`) | Current week, active engine, its picks at your contest lines, consensus across engines, separated records, data freshness, recent jobs. |
| **Weekly Prediction Board** (`/board`) | Every game for any model and week (2014 onward). It shows the projected margin, expected cover margin, P(win), P(push) and P(loss), with grading at the line used. You can enter CBS/contest home spreads; each one genuinely reprices every model, and the line history is append-only. |
| **Matchup Analyzer** (`/matchup`) | One game, explained in full: <br>• all twelve-plus models at the line in use, plus a line sweep <br>• key features with percentiles and in-engine status <br>• Monte Carlo playoff odds and leverage, and divisional context <br>• QB verification (depth chart, schedule listing, last starter, injury report) and injury reports <br>• game-time weather forecast, and push and conditional-vs-unconditional explainers <br>• a sensitivity job: QB change, temperature, or removing an injured player, then refit and re-predict. |
| **Pick'em Builder** (`/pickem`) | Choose any number of picks, from 1 to every game: <br>• lock, reject (the next-best game replaces it automatically) or force either side <br>• minimum edge <br>• exact distribution of wins, and P(perfect week) <br>• save independent boards with append-only snapshots. |
| **Parlay Builder** (`/parlay`) | Separate from Pick'em. Joint probability (independence assumption, stated on the page), push rule (reduce or lose), American and decimal odds, fair price and EV at your odds. It also shows the historical hit rate of the same rule. |
| **Prediction Engine Builder** (`/engines`) | All models with their parameters, feature groups and calibration link; sets the explicit active engine. You can also build a custom configuration: family (weighted, ridge, elastic-net, GBDT, RF, Elo, Bayes), parameters, feature-group weights, lookback seasons and margin/success targets. Each custom configuration runs as a real walk-forward backtest job. |
| **Backtesting Lab** (`/lab`) | Runs and views the statistical studies: <br>• selection counts from 1 to all games, and per-rank performance <br>• whether the market model's ranks 1–2 record of 178–122–8 holds up on independent data <br>• splits, abstaining confidence thresholds, specialist engines selected on independent seasons, and the playoff/divisional features test. <br>Jobs show progress, can be cancelled, and their results persist. |
| **Performance Tracker** (`/tracker`) | Historical (2016–2024), validation (2025 and 2026 Weeks 1–14) and prospective records, kept separate. Prospective means official pre-lock versions from 2026 Week 15 onward. Also cumulative charts and per-week detail. |
| **Data Center** (`/data`) | Source provenance: file, source URL, fetch time and SHA-256 for each input, plus staleness warnings. Also immutable prediction versions (verify checksums, designate the official version before the lock), the data refresh / predict / weather jobs, and the QB accuracy audit. |
| **Settings** (`/settings`) | Active engine, default pick count, contest name and weeks, display time zone, parlay push rule. |

JSON API: `/api/models`, `/api/board?model=&season=&week=`, `/api/records?model=&n=`, `/api/jobs/{id}`, `/healthz`.

## Screenshots

* [Weekly Prediction Board](screenshots/board.png)
* [Matchup Analyzer](screenshots/matchup.png)
* [Pick'em Builder](screenshots/pickem.png)
* [Parlay Builder](screenshots/parlay.png)
* [Prediction Engine Builder](screenshots/engines.png)
* [Backtesting Lab](screenshots/lab.png)
* [Study: does 178-122-8 survive?](screenshots/study_rank12.png)
* [Sensitivity job result](screenshots/job_sensitivity.png)
* [Performance Tracker](screenshots/tracker.png)
* [Data Center](screenshots/data.png)
* [Settings](screenshots/settings.png)
* [Mobile layout](screenshots/mobile_command.png)

## Audit items addressed

1. **Contest spreads.** Entering a line reprices every model with its own calibration link: Platt slope b_S for V2 engines 1–9, logit stacking for the ensemble, normal for V1. Pick grading uses the line actually used. Repricing at the stored line reproduces the stored probabilities exactly (tested).
2. **Immutable versions.** `predict` writes a new timestamped, read-only directory with `SHA256SUMS` every time, and nothing is overwritten. The official version for a week is the latest one generated before the lock, unless you designate another pre-lock version before the lock. The legacy Week 15 freeze was migrated as a version.
3. **Active engine.** An explicit setting, shown on every page. The default is the V2 ensemble, the pre-declared champion.
4. **Records.** Historical, validation and prospective records are computed and displayed separately. The retrospective 50–20 configuration is labelled IN-SAMPLE everywhere.
5. **Weather.** Open-Meteo game-time forecasts are fetched by a job and stored append-only. They are shown and can drive a sensitivity scenario, but they are *not* an engine feature (see Limitations).
6. **Playoffs and divisions.** Each team's playoff odds come from 2,000 Monte Carlo simulations of the rest of the season, using Elo ratings as of the lock and the 6- or 7-team seeding format of that season. The game's leverage is P(playoffs | win) − P(playoffs | loss); elimination status and divisional rematch context are also computed. These were tested as engine features and *not* adopted (see the study).
7. **QB and injury verification.** The engine's expected QB is cross-checked against the depth chart, the schedule listing, the last starter and the injury report, and conflicts are flagged. Historical accuracy of the pre-lock expected QB: 86.6% of 6,206 team-games.
8. **Sensitivity.** Line sweep (instant). QB, temperature and injury scenarios rebuild features with the production builder and refit each V2 engine at the lock; the baseline reproduces the stored predictions.
9. **Push and conditional probability.** Every probability shown is unconditional: P(win), P(push) and P(loss) add to 1. P(cover | no push) is shown separately, with an explainer.
10. **Provenance.** Every page footer shows data freshness. The Data Center lists every input's source, fetch time and checksum.

## Architecture

GRIDIRON OS runs in two forms from the same engine code. The **free static site** is the default; the server version is optional.

### Static site (GitHub Pages + GitHub Actions) — free

```
GitHub Actions (scheduled + on demand)                   GitHub Pages (static files)
  refresh.yml   nflverse → features → 10 engines →          index.html, app.js, core.js
                version → grade → weather → QB scenarios    data/meta.json, games.json,
  custom-backtest.yml / study.yml / sensitivity.yml /       pred/<model>.json, studies/, week/
  designate.yml   → commit results → pages.yml ──export──▶
Browser: selection, records, contest-line re-pricing, win distributions, parlays (core.js)
         settings, contest spreads, saved boards → localStorage (export/import in Settings)
```

* **Computed in the browser** (`src/nfl_pickem/web/static/core.js`): pick selection with locks, rejections and forced sides; records; repricing at contest spreads with each model's own link; exact win distributions; parlay math. `tests/test_web.py` runs this JavaScript under Node and checks it against the Python engine: identical records, selections and perfect weeks; probabilities within 10⁻¹¹.
* **Computed in GitHub Actions**: anything that needs fitting. The refresh runs on a schedule: Tue 14:11, Thu 19:11, Sat 17:11 and Sun 15:11 UTC. Custom backtests, studies, sensitivity scenarios and designating the official version run on demand; their links are on the relevant pages.
* **Committed to git** (auditable history): prediction versions, the tracker, the data manifest, weather forecasts, studies, custom models and sensitivity results. The large, regenerable engine state (the raw nflverse cache, processed features and walk-forward outputs) lives in an Actions cache restored by every workflow. If that cache expires (it is unused for 7 days), the next refresh rebuilds it from nflverse.
* **Built by** `python -m nfl_pickem.web export --out site`, in about 7 s and 5 MB.

### Server version (optional: FastAPI + SQLite + job worker)

```
browser ──HTTP──> FastAPI (uvicorn, 1 process)
                    ├─ Jinja2 server-rendered pages, vanilla JS, inline SVG charts (no CDN, no build step)
                    ├─ services.py  → registry (12+ models' stored predictions, repricing), selection, records
                    ├─ store.py     → SQLite: settings, boards + snapshots, contest-line history, jobs
                    └─ Worker thread → one child process per job (spawn): refresh, predict, custom backtest,
                                       study, sensitivity, weather. Progress -> SQLite; cancellable.
files (NFL_PICKEM_ROOT): data/raw (nflverse cache), data/processed, artifacts/ (predictions, versions, studies)
```

There is one container and no external database or queue. A job runs in its own process, so a crash or the memory spike of a full refresh cannot take the web server down. Jobs still running at startup are marked interrupted.

## Run locally

```bash
pip install -r requirements.lock.txt -r requirements-app.txt
PYTHONPATH=src uvicorn nfl_pickem.app.main:app --port 8000      # http://127.0.0.1:8000
PYTHONPATH=src python -m pytest -q                               # engine + app tests
```

The repository ships the processed features, stored predictions and study results, so every page works immediately. Depth charts and injury reports come from the raw nflverse cache (`data/raw`, not committed, ~380 MB); run **Data Center → Refresh data** once to download them.

Environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `NFL_PICKEM_ROOT` | repo root | Where `data/`, `artifacts/` and `configs/` are read and written. |
| `GRIDIRON_HOME` | `$ROOT/artifacts/app/state` | SQLite state directory. |
| `GRIDIRON_PASSWORD` / `GRIDIRON_USER` | unset / `gridiron` | Enables HTTP Basic auth (all paths except `/healthz`). **Set this on any public deployment.** |
| `GRIDIRON_NO_WORKER` | unset | `1` disables the job worker (tests). |
| `GRIDIRON_NOW` | unset | Freeze "now" (ISO time), for testing lock logic. |

## Deploy

### GitHub Pages (free; this is the live site)

One-time setup, in the GitHub web UI (repository settings cannot be changed from Claude's session):
1. **Make the repository public.** Settings → General → Danger Zone → Change visibility → Public. On a free account, Pages requires a public repository.
2. **Turn on Pages.** Settings → Pages → Build and deployment → Source: **GitHub Actions**.
3. **Run the first refresh.** Actions tab → enable workflows if asked → **Refresh data and predictions** → Run workflow. The first run downloads about 380 MB of nflverse data and takes about 15 minutes, then publishes the site.

After that:
* every push to `main` republishes the site;
* the refresh runs four times a week;
* custom backtests, studies and scenarios are "Run workflow" buttons linked from the app.

**Cost:** free. Public repositories get unlimited GitHub Actions minutes.

**Note:** with a public repository, the code, predictions and results are public, and so is the site.

### Server version (optional)

The container is defined by `Dockerfile` and `deploy/entrypoint.sh`. On boot, the entrypoint seeds the persistent disk from the image without overwriting anything already there. Prediction versions, refreshed data, saved boards and job results therefore survive redeploys, and new files shipped in the image are added.

**Render (recommended, ~$25/month for 2 GB + $1.25 for a 5 GB disk):**
1. render.com → **New → Blueprint** → connect GitHub and select `danieltedwards/nfl-pickem` (private repos work once the Render GitHub app has access) → branch `main` (or `claude/gridiron-os`).
2. Render reads `render.yaml`: a Docker web service, a 5 GB disk at `/var/gridiron`, and the health check `/healthz`. Enter a `GRIDIRON_PASSWORD` when prompted.
3. After the first deploy, open the URL, sign in (user `gridiron`), go to **Data Center** and run **Refresh data** once. The first refresh takes ~6–10 min.

Measured in this container: the idle web process uses ~200 MB. A full refresh adds a child process that peaks at 561 MB while rebuilding features (198 s) and 360 MB while running the ten engines (203 s). The `starter` plan (512 MB) is therefore too small for refreshes; it can serve pages and run studies. `standard` (2 GB) leaves ample headroom, and a 1 GB machine elsewhere should suffice.

**Fly.io (cheaper when idle, since it scales to zero):** `fly launch --no-deploy --copy-config`, then `fly volumes create gridiron_data --size 5`, `fly secrets set GRIDIRON_PASSWORD=…`, `fly deploy`. Config: `fly.toml`.

**Any VM:** `docker build -t gridiron . && docker run -d -p 8000:8000 -v gridiron:/var/gridiron -e GRIDIRON_PASSWORD=… gridiron`.

Weekly use (server version): before the first kickoff, Data Center → **Refresh data** (this rebuilds features, reruns the engines and saves a new immutable version), then enter your contest lines on the Board. After the games, refresh again and the tracker grades the official version.

## Limitations (read before using the picks)

* **No engine has demonstrated probabilistic skill.**
  * The best engines' top-five picks went about 54% against the spread in 2016–2026, which is roughly 0.1 significance once ten engines are allowed for. Their Brier scores are barely below a coin's 0.25, and the ensemble's development Brier is not below 0.25 at all.
  * The 46/70 goal (66%) is far above anything validated.
* **The 178–122–8 record is not confirmed.** The market engine's ranks 1–2 went 34–22 on validation data, but 29–26–1 on the untouched 2014–2015 seasons and 163–139–6 with an alternative hyper-parameter. The p-value corrected for multiple comparisons is 0.069. Treat it as unproven.
* **Retrospective configurations.** retro_50_20 was chosen *after* seeing 2026 Weeks 1–14. It is shown for transparency only and is labelled in-sample.
* **Playoff and divisional features did not improve out-of-sample accuracy** (Δ Brier +0.00005, t = 0.54). They are shown as context only.
* **Weather forecasts are not an engine input.** No archive of historical game-time forecasts exists to train on, so the engines use climatology. Forecasts feed only sensitivity scenarios.
* **Tie-breakers are approximate.** The playoff simulation resolves ties randomly rather than applying full NFL tie-break rules.
* **QB uncertainty.** Before the lock, the expected QB is wrong about 13% of the time, and injury statuses (Friday reports) often arrive after early-week predictions. Re-run a prediction late in the week; older versions are kept.
* **Different refit schedules.** The tree baselines (gradient boosting, random forest) refit at a different cadence from the linear engines, so their sensitivity refits are approximate.
* **Prospective record.** It starts with 2026 Week 15 and is empty until those games are graded.
* **Static site.**
  * Saved boards, contest spreads and settings live in your browser; use Settings → Export to move them between devices.
  * Fitting jobs run in GitHub Actions and take minutes rather than seconds.
  * Predictions only change when a refresh runs (four scheduled runs a week, or on demand), so late news between runs is not reflected.
* **Single process (server version).** One web process and one job at a time; this is designed for a single user or a small group.
* **Weather source.** Weather needs outbound access to `api.open-meteo.com`, a free API that asks for non-commercial use; other data comes from nflverse GitHub releases. The free tier is rate-limited per IP address; from a shared-IP sandbox the 2026 Week 15 fetch returned "daily API request limit exceeded" (HTTP 429), so no live forecasts have been stored yet. Each attempt, failed or not, is saved append-only and shown in the Matchup Analyzer.
