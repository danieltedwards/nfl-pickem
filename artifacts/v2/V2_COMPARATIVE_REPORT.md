# NFL Pick'em Engine V2.0 — comparative report

Generated 2026-12-17 14:19 UTC. Protocol: `docs/V2_EVALUATION_PLAN.md` (incl. amendments). Every number below comes from walk-forward predictions made with data available before each weekly lock; hyper-parameters, calibration and ensemble weights for season S were chosen from seasons before S.

## Bottom line

* Best development-period Brier: **9 Market-adjusted margin** (0.24862; coin = 0.25000). Ensemble: 0.25018.
* Ensemble top-5 record — development 2016–2024: **325-291-14** (52.8%); validation 2025: **36-34-0**; validation 2026: **36-32-2**.
* Live-rule check: ensemble development Brier is NOT below 0.25.
* No engine reaches the 46/70 target on average. Engine-seasons that reached 46+ in Weeks 1–14 are listed below. With 11 seasons × 10 engines = 110 engine-seasons, a few 46+ seasons are expected by chance (P(≥46/70) = 0.0058 each).

## Engine comparison

| engine | period | top5 | top5_acc | wilson95 | perfect_wks | wins_per_70 | season_acc_sd | all_games_acc | brier | logloss | mae_proj_spread | mae_market | p_vs_coin |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 Original weighted (V1 weights) | dev 2016-2024 | 281-336-13 | 0.4554 | 0.417-0.495 | 3 | 31.2222 | 0.0628 | 0.4889 | 0.2500 | 0.6932 | 9.8062 | 9.7963 | 0.9880 |
| 2 Optimised weighted (V2) | dev 2016-2024 | 321-297-12 | 0.5194 | 0.480-0.559 | 3 | 35.6667 | 0.0589 | 0.5080 | 0.2500 | 0.6931 | 9.7971 | 9.7963 | 0.1770 |
| 3 Elo | dev 2016-2024 | 327-292-11 | 0.5283 | 0.489-0.567 | 6 | 36.3333 | 0.0434 | 0.4907 | 0.2505 | 0.6942 | 10.2158 | 9.7963 | 0.0860 |
| 4 Opponent-adjusted EPA | dev 2016-2024 | 332-291-7 | 0.5329 | 0.494-0.572 | 5 | 36.8889 | 0.0397 | 0.4989 | 0.2500 | 0.6931 | 10.2544 | 9.7963 | 0.0540 |
| 5 Regularised regression | dev 2016-2024 | 336-277-17 | 0.5481 | 0.509-0.587 | 4 | 37.3333 | 0.0365 | 0.5297 | 0.2486 | 0.6904 | 9.8185 | 9.7963 | 0.0100 |
| 6 Gradient-boosted trees | dev 2016-2024 | 331-281-18 | 0.5408 | 0.501-0.580 | 6 | 36.7778 | 0.0363 | 0.5028 | 0.2501 | 0.6934 | 9.9828 | 9.7963 | 0.0240 |
| 7 Random forest | dev 2016-2024 | 332-282-16 | 0.5407 | 0.501-0.580 | 7 | 36.8889 | 0.0455 | 0.5172 | 0.2500 | 0.6931 | 9.9042 | 9.7963 | 0.0240 |
| 8 Bayesian hierarchical | dev 2016-2024 | 312-304-14 | 0.5065 | 0.467-0.546 | 3 | 34.6667 | 0.0559 | 0.5106 | 0.2503 | 0.6938 | 10.7705 | 9.7963 | 0.3890 |
| 9 Market-adjusted margin | dev 2016-2024 | 336-279-15 | 0.5463 | 0.507-0.585 | 7 | 37.3333 | 0.0402 | 0.5323 | 0.2486 | 0.6904 | 9.7721 | 9.7963 | 0.0120 |
| 10 Ensemble | dev 2016-2024 | 325-291-14 | 0.5276 | 0.488-0.567 | 4 | 36.1111 | 0.0410 | 0.5323 | 0.2502 | 0.6936 | 9.8061 | 9.7963 | 0.0920 |
| 1 Original weighted (V1 weights) | valid 2025 | 31-39-0 | 0.4429 | 0.332-0.559 | 1 | 31.0000 |  | 0.4982 | 0.2500 | 0.6931 | 9.7258 | 9.7224 | 0.8590 |
| 2 Optimised weighted (V2) | valid 2025 | 33-37-0 | 0.4714 | 0.359-0.587 | 0 | 33.0000 |  | 0.4539 | 0.2503 | 0.6938 | 9.7380 | 9.7224 | 0.7250 |
| 3 Elo | valid 2025 | 33-36-1 | 0.4783 | 0.365-0.594 | 0 | 33.0000 |  | 0.4908 | 0.2513 | 0.6957 | 10.2907 | 9.7224 | 0.6850 |
| 4 Opponent-adjusted EPA | valid 2025 | 39-31-0 | 0.5571 | 0.441-0.668 | 0 | 39.0000 |  | 0.4760 | 0.2508 | 0.6948 | 10.2699 | 9.7224 | 0.2010 |
| 5 Regularised regression | valid 2025 | 38-32-0 | 0.5429 | 0.427-0.654 | 1 | 38.0000 |  | 0.4649 | 0.2504 | 0.6940 | 9.8153 | 9.7224 | 0.2750 |
| 6 Gradient-boosted trees | valid 2025 | 36-34-0 | 0.5143 | 0.400-0.628 | 0 | 36.0000 |  | 0.5018 | 0.2504 | 0.6939 | 9.8394 | 9.7224 | 0.4520 |
| 7 Random forest | valid 2025 | 39-30-1 | 0.5652 | 0.448-0.676 | 1 | 39.0000 |  | 0.5314 | 0.2500 | 0.6932 | 9.7877 | 9.7224 | 0.1680 |
| 8 Bayesian hierarchical | valid 2025 | 34-36-0 | 0.4857 | 0.372-0.600 | 1 | 34.0000 |  | 0.4945 | 0.2502 | 0.6935 | 10.6625 | 9.7224 | 0.6400 |
| 9 Market-adjusted margin | valid 2025 | 37-33-0 | 0.5286 | 0.413-0.641 | 1 | 37.0000 |  | 0.5018 | 0.2504 | 0.6940 | 9.7447 | 9.7224 | 0.3600 |
| 10 Ensemble | valid 2025 | 36-34-0 | 0.5143 | 0.400-0.628 | 0 | 36.0000 |  | 0.4797 | 0.2508 | 0.6947 | 9.7851 | 9.7224 | 0.4520 |
| 1 Original weighted (V1 weights) | valid 2026 | 37-30-3 | 0.5522 | 0.434-0.665 | 1 | 37.0000 |  | 0.5174 | 0.2500 | 0.6931 | 9.4134 | 9.4159 | 0.2320 |
| 2 Optimised weighted (V2) | valid 2026 | 27-40-3 | 0.4030 | 0.294-0.523 | 0 | 27.0000 |  | 0.4428 | 0.2500 | 0.6932 | 9.4173 | 9.4159 | 0.9570 |
| 3 Elo | valid 2026 | 31-37-2 | 0.4559 | 0.343-0.573 | 0 | 31.0000 |  | 0.5522 | 0.2500 | 0.6932 | 9.6417 | 9.4159 | 0.8020 |
| 4 Opponent-adjusted EPA | valid 2026 | 31-38-1 | 0.4493 | 0.338-0.566 | 0 | 31.0000 |  | 0.4577 | 0.2510 | 0.6952 | 9.8917 | 9.4159 | 0.8320 |
| 5 Regularised regression | valid 2026 | 34-34-2 | 0.5000 | 0.384-0.616 | 1 | 34.0000 |  | 0.5075 | 0.2510 | 0.6951 | 9.5786 | 9.4159 | 0.5480 |
| 6 Gradient-boosted trees | valid 2026 | 30-37-3 | 0.4478 | 0.335-0.566 | 0 | 30.0000 |  | 0.4478 | 0.2517 | 0.6965 | 9.7282 | 9.4159 | 0.8360 |
| 7 Random forest | valid 2026 | 29-41-0 | 0.4143 | 0.306-0.531 | 0 | 29.0000 |  | 0.4378 | 0.2511 | 0.6953 | 9.6437 | 9.4159 | 0.9400 |
| 8 Bayesian hierarchical | valid 2026 | 35-33-2 | 0.5147 | 0.398-0.629 | 1 | 35.0000 |  | 0.4478 | 0.2503 | 0.6936 | 10.4364 | 9.4159 | 0.4520 |
| 9 Market-adjusted margin | valid 2026 | 36-31-3 | 0.5373 | 0.419-0.651 | 1 | 36.0000 |  | 0.4876 | 0.2502 | 0.6935 | 9.4468 | 9.4159 | 0.3130 |
| 10 Ensemble | valid 2026 | 36-32-2 | 0.5294 | 0.412-0.643 | 2 | 36.0000 |  | 0.4925 | 0.2511 | 0.6953 | 9.5346 | 9.4159 | 0.3580 |
| 1 Original weighted (V1 weights) | all 2016-2026 | 349-405-16 | 0.4629 | 0.428-0.499 | 5 | 31.7273 | 0.0636 | 0.4919 | 0.2500 | 0.6932 | 9.7631 | 9.7550 | 0.9810 |
| 2 Optimised weighted (V2) | all 2016-2026 | 381-374-15 | 0.5046 | 0.469-0.540 | 3 | 34.6364 | 0.0642 | 0.4980 | 0.2500 | 0.6932 | 9.7572 | 9.7550 | 0.4140 |
| 3 Elo | all 2016-2026 | 391-365-14 | 0.5172 | 0.482-0.553 | 6 | 35.5455 | 0.0463 | 0.4951 | 0.2505 | 0.6943 | 10.1704 | 9.7550 | 0.1820 |
| 4 Opponent-adjusted EPA | all 2016-2026 | 402-360-8 | 0.5276 | 0.492-0.563 | 5 | 36.5455 | 0.0445 | 0.4937 | 0.2502 | 0.6935 | 10.2229 | 9.7550 | 0.0690 |
| 5 Regularised regression | all 2016-2026 | 408-343-19 | 0.5433 | 0.508-0.579 | 6 | 37.0909 | 0.0357 | 0.5218 | 0.2490 | 0.6911 | 9.7964 | 9.7550 | 0.0100 |
| 6 Gradient-boosted trees | all 2016-2026 | 397-352-21 | 0.5300 | 0.494-0.566 | 6 | 36.0909 | 0.0432 | 0.4987 | 0.2503 | 0.6937 | 9.9466 | 9.7550 | 0.0540 |
| 7 Random forest | all 2016-2026 | 400-353-17 | 0.5312 | 0.495-0.567 | 8 | 36.3636 | 0.0568 | 0.5128 | 0.2501 | 0.6933 | 9.8699 | 9.7550 | 0.0470 |
| 8 Bayesian hierarchical | all 2016-2026 | 381-373-16 | 0.5053 | 0.470-0.541 | 5 | 34.6364 | 0.0505 | 0.5045 | 0.2503 | 0.6937 | 10.7303 | 9.7550 | 0.3990 |
| 9 Market-adjusted margin | all 2016-2026 | 409-343-18 | 0.5439 | 0.508-0.579 | 9 | 37.1818 | 0.0364 | 0.5261 | 0.2489 | 0.6910 | 9.7401 | 9.7550 | 0.0090 |
| 10 Ensemble | all 2016-2026 | 397-357-16 | 0.5265 | 0.491-0.562 | 6 | 36.0909 | 0.0369 | 0.5243 | 0.2503 | 0.6939 | 9.7795 | 9.7550 | 0.0780 |

`wins_per_70` = average wins per 70 picks. `perfect_wks` = 5–0 weeks. MAE columns compare each engine's projected spread with the market's (lower is better; the market is the benchmark to beat).

## Top-5 record by season (Weeks 1–14; perfect weeks in brackets)

| engine | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 Original weighted (V1 weights) | 35-33-2 (0) | 31-37-2 (1) | 28-39-3 (0) | 34-35-1 (0) | 28-42-0 (0) | 39-30-1 (2) | 25-44-1 (0) | 32-36-2 (0) | 29-40-1 (0) | 31-39-0 (1) | 37-30-3 (1) |
| 2 Optimised weighted (V2) | 35-34-1 (0) | 34-34-2 (2) | 39-29-2 (1) | 32-37-1 (0) | 33-37-0 (0) | 39-30-1 (0) | 43-25-2 (0) | 34-33-3 (0) | 32-38-0 (0) | 33-37-0 (0) | 27-40-3 (0) |
| 3 Elo | 37-32-1 (1) | 33-34-3 (0) | 35-33-2 (1) | 42-27-1 (1) | 36-34-0 (0) | 34-36-0 (0) | 39-29-2 (0) | 38-31-1 (3) | 33-36-1 (0) | 33-36-1 (0) | 31-37-2 (0) |
| 4 Opponent-adjusted EPA | 36-34-0 (1) | 34-33-3 (0) | 40-29-1 (1) | 36-34-0 (0) | 39-31-0 (0) | 38-32-0 (1) | 42-28-0 (1) | 33-35-2 (1) | 34-35-1 (0) | 39-31-0 (0) | 31-38-1 (0) |
| 5 Regularised regression | 40-28-2 (1) | 38-31-1 (0) | 39-27-4 (1) | 35-32-3 (0) | 36-34-0 (0) | 37-32-1 (0) | 39-29-2 (1) | 33-35-2 (0) | 39-29-2 (1) | 38-32-0 (1) | 34-34-2 (1) |
| 6 Gradient-boosted trees | 37-31-2 (1) | 40-29-1 (0) | 38-29-3 (1) | 34-35-1 (1) | 33-37-0 (1) | 39-30-1 (0) | 37-32-1 (0) | 36-29-5 (2) | 37-29-4 (0) | 36-34-0 (0) | 30-37-3 (0) |
| 7 Random forest | 32-37-1 (0) | 40-26-4 (2) | 38-30-2 (0) | 34-36-0 (0) | 40-30-0 (1) | 38-31-1 (0) | 40-29-1 (1) | 35-31-4 (1) | 35-32-3 (2) | 39-30-1 (1) | 29-41-0 (0) |
| 8 Bayesian hierarchical | 29-38-3 (0) | 34-35-1 (2) | 34-34-2 (0) | 36-32-2 (0) | 38-32-0 (0) | 29-40-1 (0) | 40-29-1 (0) | 32-34-4 (0) | 40-30-0 (1) | 34-36-0 (1) | 35-33-2 (1) |
| 9 Market-adjusted margin | 41-27-2 (4) | 39-31-0 (1) | 37-29-4 (0) | 33-34-3 (0) | 37-33-0 (0) | 40-29-1 (0) | 39-30-1 (1) | 32-35-3 (0) | 38-31-1 (1) | 37-33-0 (1) | 36-31-3 (1) |
| 10 Ensemble | 33-37-0 (1) | 37-33-0 (1) | 39-27-4 (0) | 34-33-3 (0) | 37-33-0 (0) | 36-33-1 (0) | 41-28-1 (1) | 33-34-3 (0) | 35-33-2 (1) | 36-34-0 (0) | 36-32-2 (2) |

### Engine-seasons reaching 46+ wins or ≥2 perfect weeks

| engine | season | record | perfect | 46+ | period |
|---|---|---|---|---|---|
| 1 Original weighted (V1 weights) | 2021 | 39-30-1 | 2 | False | development |
| 2 Optimised weighted (V2) | 2017 | 34-34-2 | 2 | False | development |
| 3 Elo | 2023 | 38-31-1 | 3 | False | development |
| 6 Gradient-boosted trees | 2023 | 36-29-5 | 2 | False | development |
| 7 Random forest | 2017 | 40-26-4 | 2 | False | development |
| 7 Random forest | 2024 | 35-32-3 | 2 | False | development |
| 8 Bayesian hierarchical | 2017 | 34-35-1 | 2 | False | development |
| 9 Market-adjusted margin | 2016 | 41-27-2 | 4 | False | development |
| 10 Ensemble | 2026 | 36-32-2 | 2 | False | validation |

## Top-5 picks by week of season, 2016–2026

| engine | W1-4 | W12-14 | W5-8 | W9-11 |
|---|---|---|---|---|
| 1 Original weighted (V1 weights) | 101-115-4 (47%) | 71-92-2 (44%) | 104-111-5 (48%) | 73-87-5 (46%) |
| 10 Ensemble | 120-95-5 (56%) | 85-78-2 (52%) | 104-115-1 (47%) | 88-69-8 (56%) |
| 2 Optimised weighted (V2) | 118-96-6 (55%) | 83-82-0 (50%) | 94-121-5 (44%) | 86-75-4 (53%) |
| 3 Elo | 123-91-6 (57%) | 76-88-1 (46%) | 107-111-2 (49%) | 85-75-5 (53%) |
| 4 Opponent-adjusted EPA | 120-95-5 (56%) | 81-83-1 (49%) | 107-113-0 (49%) | 94-69-2 (58%) |
| 5 Regularised regression | 125-91-4 (58%) | 81-82-2 (50%) | 114-104-2 (52%) | 88-66-11 (57%) |
| 6 Gradient-boosted trees | 124-88-8 (58%) | 83-78-4 (52%) | 105-110-5 (49%) | 85-76-4 (53%) |
| 7 Random forest | 124-93-3 (57%) | 82-79-4 (51%) | 110-105-5 (51%) | 84-76-5 (52%) |
| 8 Bayesian hierarchical | 119-98-3 (55%) | 76-87-2 (47%) | 112-102-6 (52%) | 74-86-5 (46%) |
| 9 Market-adjusted margin | 120-95-5 (56%) | 87-77-1 (53%) | 113-103-4 (52%) | 89-68-8 (57%) |

## Top-5 picks by spread size (picked side), 2016–2026

| engine | 0-3 | 10+ | 3.5-6.5 | 7-9.5 |
|---|---|---|---|---|
| 1 Original weighted (V1 weights) | 64-91-7 (41%) | 83-85-2 (49%) | 112-125-3 (47%) | 90-104-4 (46%) |
| 10 Ensemble | 139-135-9 (51%) | 48-50-2 (49%) | 147-112-2 (57%) | 63-60-3 (51%) |
| 2 Optimised weighted (V2) | 143-127-10 (53%) | 56-51-1 (52%) | 131-138-1 (49%) | 51-58-3 (47%) |
| 3 Elo | 147-132-7 (53%) | 61-50-1 (55%) | 127-117-4 (52%) | 56-66-2 (46%) |
| 4 Opponent-adjusted EPA | 148-112-7 (57%) | 59-67-0 (47%) | 131-120-1 (52%) | 64-61-0 (51%) |
| 5 Regularised regression | 149-130-11 (53%) | 49-46-2 (52%) | 150-105-2 (59%) | 60-62-4 (49%) |
| 6 Gradient-boosted trees | 153-136-16 (53%) | 43-44-0 (49%) | 152-115-2 (57%) | 49-57-3 (46%) |
| 7 Random forest | 160-131-12 (55%) | 69-63-1 (52%) | 122-99-2 (55%) | 49-60-2 (45%) |
| 8 Bayesian hierarchical | 33-36-5 (48%) | 112-104-3 (52%) | 109-111-3 (50%) | 127-122-5 (51%) |
| 9 Market-adjusted margin | 141-127-8 (53%) | 49-42-2 (54%) | 157-115-3 (58%) | 62-59-5 (51%) |

## Top-5 picks by home/away, 2016–2026

| engine | away | home | neutral |
|---|---|---|---|
| 1 Original weighted (V1 weights) | 169-196-6 (46%) | 176-201-10 (47%) | 4-8-0 (33%) |
| 10 Ensemble | 194-171-5 (53%) | 194-175-11 (53%) | 9-11-0 (45%) |
| 2 Optimised weighted (V2) | 171-166-8 (51%) | 198-197-6 (50%) | 12-11-1 (52%) |
| 3 Elo | 167-133-5 (56%) | 222-218-9 (50%) | 2-14-0 (12%) |
| 4 Opponent-adjusted EPA | 158-142-1 (53%) | 238-208-6 (53%) | 6-10-1 (38%) |
| 5 Regularised regression | 206-168-6 (55%) | 193-166-13 (54%) | 9-9-0 (50%) |
| 6 Gradient-boosted trees | 203-167-9 (55%) | 189-176-12 (52%) | 5-9-0 (36%) |
| 7 Random forest | 184-164-8 (53%) | 212-173-9 (55%) | 4-16-0 (20%) |
| 8 Bayesian hierarchical | 226-226-10 (50%) | 148-139-6 (52%) | 7-8-0 (47%) |
| 9 Market-adjusted margin | 204-166-6 (55%) | 197-173-12 (53%) | 8-4-0 (67%) |

## Top-5 picks by favourite/underdog, 2016–2026

| engine | favourite | pick'em | underdog |
|---|---|---|---|
| 1 Original weighted (V1 weights) | 315-364-14 (46%) | 0-1-0 (0%) | 34-40-2 (46%) |
| 10 Ensemble | 205-185-9 (53%) | 0-1-0 (0%) | 192-171-7 (53%) |
| 2 Optimised weighted (V2) | 126-128-5 (50%) |  | 255-246-10 (51%) |
| 3 Elo | 96-89-6 (52%) | 1-0-0 (100%) | 294-276-8 (52%) |
| 4 Opponent-adjusted EPA | 84-67-4 (56%) | 1-0-0 (100%) | 317-293-4 (52%) |
| 5 Regularised regression | 200-180-10 (53%) | 0-1-0 (0%) | 208-162-9 (56%) |
| 6 Gradient-boosted trees | 173-170-6 (50%) |  | 224-182-15 (55%) |
| 7 Random forest | 122-107-4 (53%) |  | 278-246-13 (53%) |
| 8 Bayesian hierarchical | 5-8-0 (38%) |  | 376-365-16 (51%) |
| 9 Market-adjusted margin | 234-207-12 (53%) | 0-1-0 (0%) | 175-135-6 (56%) |

## Top-5 picks by roof, 2016–2026

| engine | indoor | outdoor | retractable |
|---|---|---|---|
| 1 Original weighted (V1 weights) | 54-65-2 (45%) | 245-283-13 (46%) | 50-57-1 (47%) |
| 10 Ensemble | 79-63-2 (56%) | 245-235-14 (51%) | 73-59-0 (55%) |
| 2 Optimised weighted (V2) | 69-66-2 (51%) | 254-255-12 (50%) | 58-53-1 (52%) |
| 3 Elo | 49-42-0 (54%) | 271-261-12 (51%) | 71-62-2 (53%) |
| 4 Opponent-adjusted EPA | 58-54-1 (52%) | 273-252-5 (52%) | 71-54-2 (57%) |
| 5 Regularised regression | 82-60-2 (58%) | 250-233-17 (52%) | 76-50-0 (60%) |
| 6 Gradient-boosted trees | 69-61-4 (53%) | 270-237-15 (53%) | 58-54-2 (52%) |
| 7 Random forest | 61-57-2 (52%) | 279-241-14 (54%) | 60-55-1 (52%) |
| 8 Bayesian hierarchical | 62-49-4 (56%) | 258-271-12 (49%) | 61-53-0 (54%) |
| 9 Market-adjusted margin | 75-64-2 (54%) | 258-225-16 (53%) | 76-54-0 (58%) |

## Top-5 picks by observed kickoff temperature (descriptive only), 2016–2026

| engine | 33-40F | 41-50F | <=32F | >50F | indoor/roof | outdoor, unrecorded |
|---|---|---|---|---|---|---|
| 1 Original weighted (V1 weights) | 17-25-0 (40%) | 28-28-2 (50%) | 5-4-0 (56%) | 166-184-8 (47%) | 104-122-3 (46%) | 29-42-3 (41%) |
| 10 Ensemble | 18-18-1 (50%) | 32-32-3 (50%) | 4-5-0 (44%) | 151-152-10 (50%) | 152-122-2 (55%) | 40-28-0 (59%) |
| 2 Optimised weighted (V2) | 19-14-0 (58%) | 24-29-1 (45%) | 6-11-0 (35%) | 166-167-10 (50%) | 127-119-3 (52%) | 39-34-1 (53%) |
| 3 Elo | 21-14-1 (60%) | 26-30-1 (46%) | 6-5-0 (55%) | 182-173-8 (51%) | 120-104-2 (54%) | 36-39-2 (48%) |
| 4 Opponent-adjusted EPA | 19-23-0 (45%) | 24-28-0 (46%) | 3-6-0 (33%) | 192-161-5 (54%) | 129-108-3 (54%) | 35-34-0 (51%) |
| 5 Regularised regression | 13-17-1 (43%) | 32-37-4 (46%) | 5-3-0 (62%) | 162-146-12 (53%) | 158-110-2 (59%) | 38-30-0 (56%) |
| 6 Gradient-boosted trees | 12-16-0 (43%) | 33-30-5 (52%) | 5-2-0 (71%) | 181-155-7 (54%) | 127-115-6 (52%) | 39-34-3 (53%) |
| 7 Random forest | 20-15-1 (57%) | 28-30-2 (48%) | 8-3-0 (73%) | 192-153-10 (56%) | 121-112-3 (52%) | 31-40-1 (44%) |
| 8 Bayesian hierarchical | 19-28-1 (40%) | 18-32-2 (36%) | 6-3-0 (67%) | 184-172-7 (52%) | 123-102-4 (55%) | 31-36-2 (46%) |
| 9 Market-adjusted margin | 15-18-1 (45%) | 35-34-3 (51%) | 6-4-0 (60%) | 164-141-11 (54%) | 151-118-2 (56%) | 38-28-1 (58%) |

## Top-5 picks by observed wind (descriptive only), 2016–2026

| engine | 10-19 mph | <10 mph | >=20 mph | indoor/roof | outdoor, unrecorded |
|---|---|---|---|---|---|
| 1 Original weighted (V1 weights) | 67-80-2 (46%) | 141-155-8 (48%) | 8-6-0 (57%) | 104-122-3 (46%) | 29-42-3 (41%) |
| 10 Ensemble | 76-69-3 (52%) | 126-132-11 (49%) | 3-6-0 (33%) | 152-122-2 (55%) | 40-28-0 (59%) |
| 2 Optimised weighted (V2) | 76-78-1 (49%) | 132-139-10 (49%) | 7-4-0 (64%) | 127-119-3 (52%) | 39-34-1 (53%) |
| 3 Elo | 70-72-2 (49%) | 158-145-8 (52%) | 7-5-0 (58%) | 120-104-2 (54%) | 36-39-2 (48%) |
| 4 Opponent-adjusted EPA | 74-65-1 (53%) | 160-149-4 (52%) | 4-4-0 (50%) | 129-108-3 (54%) | 35-34-0 (51%) |
| 5 Regularised regression | 70-73-4 (49%) | 135-124-13 (52%) | 7-6-0 (54%) | 158-110-2 (59%) | 38-30-0 (56%) |
| 6 Gradient-boosted trees | 83-71-3 (54%) | 143-128-9 (53%) | 5-4-0 (56%) | 127-115-6 (52%) | 39-34-3 (53%) |
| 7 Random forest | 83-68-3 (55%) | 157-130-10 (55%) | 8-3-0 (73%) | 121-112-3 (52%) | 31-40-1 (44%) |
| 8 Bayesian hierarchical | 81-75-1 (52%) | 141-151-9 (48%) | 5-9-0 (36%) | 123-102-4 (55%) | 31-36-2 (46%) |
| 9 Market-adjusted margin | 75-67-3 (53%) | 139-125-12 (53%) | 6-5-0 (55%) | 151-118-2 (56%) | 38-28-1 (58%) |

## Top-5 picks by pick rank, 2016–2026

| engine | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| 1 Original weighted (V1 weights) | 69-83-2 (45%) | 79-71-4 (53%) | 69-81-4 (46%) | 73-78-3 (48%) | 59-92-3 (39%) |
| 10 Ensemble | 87-66-1 (57%) | 83-64-7 (56%) | 78-74-2 (51%) | 78-74-2 (51%) | 71-79-4 (47%) |
| 2 Optimised weighted (V2) | 70-84-0 (45%) | 74-76-4 (49%) | 81-73-0 (53%) | 81-67-6 (55%) | 75-74-5 (50%) |
| 3 Elo | 77-77-0 (50%) | 84-67-3 (56%) | 84-68-2 (55%) | 74-75-5 (50%) | 72-78-4 (48%) |
| 4 Opponent-adjusted EPA | 79-74-1 (52%) | 76-76-2 (50%) | 85-69-0 (55%) | 75-75-4 (50%) | 87-66-1 (57%) |
| 5 Regularised regression | 86-67-1 (56%) | 80-68-6 (54%) | 84-67-3 (56%) | 77-70-7 (52%) | 81-71-2 (53%) |
| 6 Gradient-boosted trees | 83-69-2 (55%) | 85-64-5 (57%) | 76-75-3 (50%) | 69-79-6 (47%) | 84-65-5 (56%) |
| 7 Random forest | 77-75-2 (51%) | 74-78-2 (49%) | 85-67-2 (56%) | 84-65-5 (56%) | 80-68-6 (54%) |
| 8 Bayesian hierarchical | 72-81-1 (47%) | 80-72-2 (53%) | 76-76-2 (50%) | 79-69-6 (53%) | 74-75-5 (50%) |
| 9 Market-adjusted margin | 86-65-3 (57%) | 92-57-5 (62%) | 74-77-3 (49%) | 74-77-3 (49%) | 83-67-4 (55%) |

## Calibration (ensemble, all games 2016–2026)

| bin | games | mean_pred | observed |
|---|---|---|---|
| (0.499, 0.51] | 492 | 0.505 | 0.504 |
| (0.51, 0.52] | 507 | 0.515 | 0.535 |
| (0.52, 0.53] | 385 | 0.525 | 0.525 |
| (0.53, 0.55] | 624 | 0.539 | 0.522 |
| (0.55, 0.6] | 625 | 0.569 | 0.541 |
| (0.6, 1.0] | 142 | 0.633 | 0.493 |

## Does the uncertainty estimate mean anything? (ensemble, all games, by engine-disagreement tercile)

| disagreement | games | acc | mean_sd |
|---|---|---|---|
| high | 925 | 0.518 | 13.762 |
| low | 925 | 0.514 | 13.420 |
| mid | 925 | 0.542 | 13.519 |

## Ablation (market-ridge, development seasons 2019–2024; negative delta = removing the group improved Brier)

Rule: remove if removal improves Brier in ≥4 of 6 seasons and on average. No effect is statistically significant (|t| < 2), so these decisions are weak.

| group | ridge_delta_mean | t_stat | seasons_improved_by_removal | remove |
|---|---|---|---|---|
| off_def_matchup | -0.000025 | -0.714 | 4 | True |
| home_away_ats | +0.000249 | 1.279 | 1 | False |
| qb_perf | +0.000142 | 1.977 | 1 | False |
| qb_avail | +0.000125 | 1.970 | 1 | False |
| team_ats_after_result | +0.000033 | 0.655 | 3 | False |
| qb_after_result | +0.000002 | 0.073 | 2 | False |
| recent_form | -0.000037 | -1.906 | 4 | True |
| other_injuries | +0.000026 | 0.387 | 2 | False |
| rush_matchup | +0.000033 | 0.596 | 3 | False |
| pass_matchup | -0.000081 | -0.757 | 4 | True |
| qb_weather | +0.000359 | 0.901 | 1 | False |
| season_ats | +0.000146 | 1.165 | 2 | False |
| indoor_outdoor | -0.000049 | -0.724 | 4 | True |
| climate | -0.000128 | -0.651 | 3 | False |
| coaching_matchups | +0.000038 | 0.398 | 3 | False |
| divisional | -0.000059 | -1.358 | 5 | True |
| weather | -0.000012 | -0.299 | 3 | False |
| special_teams | +0.000559 | 1.328 | 2 | False |
| playoff | -0.000024 | -1.697 | 5 | True |
| rest_travel | +0.000041 | 0.720 | 3 | False |
| turnover_regression | +0.000119 | 0.747 | 2 | False |
| sos_epa_sr | -0.000022 | -0.701 | 4 | True |
| dropback_rush | +0.000016 | 0.334 | 1 | False |
| pressure | -0.000036 | -1.742 | 5 | True |
| explosive | +0.000013 | 0.140 | 3 | False |
| red_zone_third | -0.000015 | -0.124 | 3 | False |
| raw_epa_no_garbage_filter | -0.000014 | -1.369 | 4 | True |
| pyth_luck | -0.000024 | -0.662 | 4 | True |
| injury_snaps | -0.000052 | -1.161 | 4 | True |
| qb_situational | -0.000127 | -1.052 | 4 | True |
| elo | -0.000013 | -0.924 | 3 | False |

## Early-line experiment 2016–2020 (feature AND grading line = earlier-week snapshot; CLV vs close)

Hyper-parameters fixed in advance (mid-grid), not tuned on these results. CLV = points the market moved toward the pick between the early snapshot and the close.

| engine | top5_at_early_line | acc | brier_all_games | mean_CLV_points | share_CLV_positive | share_CLV_negative |
|---|---|---|---|---|---|---|
| 1 Original weighted | 161-181-8 | 0.471 | 0.250 | -0.103 | 0.343 | 0.394 |
| 3 Elo | 180-159-11 | 0.531 | 0.251 | 0.091 | 0.357 | 0.391 |
| 5 Regularised regression | 190-153-7 | 0.554 | 0.249 | 0.099 | 0.406 | 0.351 |
| 9 Market-adjusted margin | 181-158-11 | 0.534 | 0.249 | -0.077 | 0.349 | 0.391 |

## Nested hyper-parameter selection (how often each config was chosen, seasons 2015–2026)

| engine | selected |
|---|---|
| 01_original_weighted | v1_weights×12 |
| 02_optimised_weighted | top2pct_mean×12 |
| 03_elo | elo_k16_h55_r0.25×5, elo_k16_h40_r0.33×4, elo_k24_h40_r0.25×2, elo_k32_h48_r0.4×1 |
| 04_opp_adjusted_epa | speedm_alpha1×7, speeds_alpha1×5 |
| 05_regularised_regression | a0.05_l10.2×8, a0.05_l10.7×3, a0.5_l10.7×1 |
| 06_gradient_boosting | d2_lr05_i200×11, d3_lr03_i300×1 |
| 07_random_forest | leaf80×11, leaf30×1 |
| 08_bayesian_hierarchical | decay0.97×12 |
| 09_market_adjusted_margin | alpha300_shrink0.5×12 |

## Ensemble membership and weights by season

| season | eligible | w[01_original_weighted] | w[02_optimised_weighted] | w[03_elo] | w[04_opp_adjusted_epa] | w[05_regularised_regression] | w[06_gradient_boosting] | w[07_random_forest] | w[08_bayesian_hierarchical] | w[09_market_adjusted_margin] |
|---|---|---|---|---|---|---|---|---|---|---|
| 2016 | 02_optimised_weighted,03_elo,05_regularised_regression,06_gradient_boosting,08_bayesian_hierarchical,09_market_adjusted_margin | 0.000 | 1.503 | 0.727 | 0.000 | 1.098 | 0.245 | 0.000 | 2.074 | 0.040 |
| 2017 | 05_regularised_regression,09_market_adjusted_margin | 0.000 | 0.000 | 0.000 | 0.000 | 0.612 | 0.000 | 0.000 | 0.000 | 0.582 |
| 2018 | 05_regularised_regression,09_market_adjusted_margin | 0.000 | 0.000 | 0.000 | 0.000 | 0.511 | 0.000 | 0.000 | 0.000 | 1.021 |
| 2019 | 02_optimised_weighted,05_regularised_regression,09_market_adjusted_margin | 0.000 | 0.320 | 0.000 | 0.000 | 0.606 | 0.000 | 0.000 | 0.000 | 0.756 |
| 2020 | 02_optimised_weighted,05_regularised_regression,09_market_adjusted_margin | 0.000 | 0.000 | 0.000 | 0.000 | 0.521 | 0.000 | 0.000 | 0.000 | 0.978 |
| 2021 | 02_optimised_weighted,05_regularised_regression,09_market_adjusted_margin | 0.000 | 0.000 | 0.000 | 0.000 | 0.514 | 0.000 | 0.000 | 0.000 | 0.784 |
| 2022 | 02_optimised_weighted,05_regularised_regression,06_gradient_boosting,09_market_adjusted_margin | 0.000 | 0.976 | 0.000 | 0.000 | 0.315 | 0.000 | 0.000 | 0.000 | 1.159 |
| 2023 | 02_optimised_weighted,04_opp_adjusted_epa,05_regularised_regression,09_market_adjusted_margin | 0.000 | 1.140 | 0.000 | 0.089 | 0.615 | 0.000 | 0.000 | 0.000 | 0.751 |
| 2024 | 02_optimised_weighted,05_regularised_regression,06_gradient_boosting,09_market_adjusted_margin | 0.000 | 0.422 | 0.000 | 0.000 | 0.844 | 0.000 | 0.000 | 0.000 | 0.377 |
| 2025 | 02_optimised_weighted,05_regularised_regression,09_market_adjusted_margin | 0.000 | 0.000 | 0.000 | 0.000 | 0.909 | 0.000 | 0.000 | 0.000 | 0.373 |
| 2026 | 05_regularised_regression,09_market_adjusted_margin | 0.000 | 0.000 | 0.000 | 0.000 | 0.837 | 0.000 | 0.000 | 0.000 | 0.360 |

## Audits

* Spread sign: 5502 games with moneylines; moneyline favourite disagreed with the spread favourite in **22** (examples: [{'game_id': '2006_04_SD_BAL', 'spread_line': 1.0, 'home_moneyline': -103.0, 'away_moneyline': -107.0}, {'game_id': '2006_10_SD_CIN', 'spread_line': -1.0, 'home_moneyline': -108.0, 'away_moneyline': -102.0}, {'game_id': '2007_08_PHI_MIN', 'spread_line': 1.0, 'home_moneyline': -102.0, 'away_moneyline': -108.0}, {'game_id': '2007_13_NYG_CHI', 'spread_line': -1.0, 'home_moneyline': -107.0, 'away_moneyline': -103.0}, {'game_id': '2008_06_GB_SEA', 'spread_line': 1.0, 'home_moneyline': -103.0, 'away_moneyline': -107.0}]). Cover margin recomputed from the raw file for 7484 games: **0** mismatches.
* Schedules 2012–2026: teams with a game twice in one week: 0; duplicate game ids: 0; non-contiguous week numbering: 0 seasons; games per team range 16–17.
* Timestamps: rows with lock after kickoff: **0**; non-monotonic locks: 0; same-week games in progress at lock: 0.
* Rankings: 7700 picks across 10 engines re-derived from full boards: **0** failures.
* Grading: every pick re-graded from raw nflverse scores with separate arithmetic: **0** mismatches.
* Leakage: `tests/test_asof.py` and `tests/test_v2.py` scramble future scores and stats and confirm features are unchanged.
