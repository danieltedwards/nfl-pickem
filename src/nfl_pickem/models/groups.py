"""Mapping of the original 20-factor specification (handoff §3) to engineered features.

`{k}` is replaced by a decay speed (f/m/s). Sign +1 means "higher value favours the HOME
side covering" per the original model's intuition.
"""
from __future__ import annotations

GROUPS: dict[str, list[str]] = {
    "off_def_matchup": ["x_net_epa_{k}", "x_sr_{k}", "x_srs_edge_{k}"],
    "home_away_ats": ["x_loc_cr", "x_loc_cm"],
    "qb_perf": ["x_qb_epa", "x_qb_cpoe"],
    "qb_avail": ["x_qb_avail"],
    "team_ats_after_result": ["x_after_res_cr", "x_after_bucket_cr"],
    "qb_after_result": ["x_qb_after_res_cr"],
    "recent_form": ["x_l5_cm", "x_l5_net_epa", "x_form_cm_{k}"],
    "other_injuries": ["x_inj_prev"],
    "rush_matchup": ["x_rush_{k}"],
    "pass_matchup": ["x_pass_{k}", "x_sack_{k}"],
    "qb_weather": ["x_qb_weather"],
    "season_ats": ["x_season_cr", "x_season_cm", "x_cover_rate_{k}"],
    "indoor_outdoor": ["x_roof_cr"],
    "climate": ["x_climate", "x_dome_to_cold"],
    "coaching_matchups": ["x_coach_cr", "x_h2h_cm"],
    "divisional": ["x_div_cr"],
    "weather": ["x_cold_dog"],
    "special_teams": ["x_st_{k}"],
    "playoff": ["x_playoff"],
    "rest_travel": ["x_rest", "x_travel", "x_tz"],
}
# Groups beyond the original 20 (search only; weight 0 in the original benchmark).
EXTRA_GROUPS: dict[str, list[str]] = {
    "turnover_regression": ["x_to_{k}"],
    "market_favorite": ["x_spread"],
}
LATE_INFO = {"other_injuries": ["x_inj_late"]}  # sensitivity only (current-week report)

ORIGINAL_WEIGHTS = {
    "off_def_matchup": 10, "home_away_ats": 8, "qb_perf": 8, "qb_avail": 7, "team_ats_after_result": 6,
    "qb_after_result": 6, "recent_form": 6, "other_injuries": 6, "rush_matchup": 5, "pass_matchup": 5,
    "qb_weather": 5, "season_ats": 4, "indoor_outdoor": 4, "climate": 4, "coaching_matchups": 3,
    "divisional": 3, "weather": 3, "special_teams": 3, "playoff": 2, "rest_travel": 2,
}
# The reduced-feature model reported in the chat (location ATS, ATS after W/L, recent form,
# overall ATS, margin proxies) -- reconstructed, since its exact scoring was never recorded.
REDUCED_WEIGHTS = {"home_away_ats": 8, "team_ats_after_result": 6, "recent_form": 6, "season_ats": 4,
                   "off_def_matchup": 10}
ALL_GROUPS = {**GROUPS, **EXTRA_GROUPS}


def group_features(group: str, speed: str = "m", late: bool = False) -> list[str]:
    feats = (LATE_INFO.get(group) if late and group in LATE_INFO else ALL_GROUPS[group])
    return [f.replace("{k}", speed) for f in feats]


def all_feature_columns() -> list[str]:
    cols = set()
    for g in ALL_GROUPS:
        for k in ("f", "m", "s"):
            cols.update(group_features(g, k))
    cols.update(LATE_INFO["other_injuries"])
    return sorted(cols)
