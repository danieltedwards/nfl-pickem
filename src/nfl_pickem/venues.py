"""Static venue metadata: approximate team home-city coordinates and time zones.

Hand-entered public geography (city-level precision is sufficient for travel distance and
time-zone features). Historical relocations are keyed by (team, first_season).
International / neutral venues are keyed by nflverse stadium_id prefix.
"""
from __future__ import annotations

import math

# team -> list of (first_season, lat, lon, tz)
TEAM_HOME = {
    "ARI": [(1988, 33.528, -112.263, "America/Phoenix")],
    "ATL": [(1966, 33.755, -84.401, "America/New_York")],
    "BAL": [(1996, 39.278, -76.623, "America/New_York")],
    "BUF": [(1960, 42.774, -78.787, "America/New_York")],
    "CAR": [(1995, 35.226, -80.853, "America/New_York")],
    "CHI": [(1920, 41.862, -87.617, "America/Chicago")],
    "CIN": [(1968, 39.095, -84.516, "America/New_York")],
    "CLE": [(1999, 41.506, -81.700, "America/New_York")],
    "DAL": [(1960, 32.748, -97.093, "America/Chicago")],
    "DEN": [(1960, 39.744, -105.020, "America/Denver")],
    "DET": [(1934, 42.340, -83.046, "America/New_York")],
    "GB": [(1921, 44.501, -88.062, "America/Chicago")],
    "HOU": [(2002, 29.685, -95.411, "America/Chicago")],
    "IND": [(1984, 39.760, -86.164, "America/New_York")],
    "JAX": [(1995, 30.324, -81.637, "America/New_York")],
    "KC": [(1963, 39.049, -94.484, "America/Chicago")],
    "LV": [(1995, 37.752, -122.201, "America/Los_Angeles"), (2020, 36.091, -115.184, "America/Los_Angeles")],
    "LAC": [(1961, 32.783, -117.120, "America/Los_Angeles"), (2017, 33.953, -118.339, "America/Los_Angeles")],
    "LA": [(1995, 38.633, -90.189, "America/Chicago"), (2016, 33.953, -118.339, "America/Los_Angeles")],
    "MIA": [(1966, 25.958, -80.239, "America/New_York")],
    "MIN": [(1961, 44.974, -93.258, "America/Chicago")],
    "NE": [(1971, 42.091, -71.264, "America/New_York")],
    "NO": [(1967, 29.951, -90.081, "America/Chicago")],
    "NYG": [(1976, 40.814, -74.074, "America/New_York")],
    "NYJ": [(1984, 40.814, -74.074, "America/New_York")],
    "PHI": [(1933, 39.901, -75.168, "America/New_York")],
    "PIT": [(1933, 40.447, -80.016, "America/New_York")],
    "SF": [(1946, 37.403, -121.970, "America/Los_Angeles")],
    "SEA": [(1976, 47.595, -122.332, "America/Los_Angeles")],
    "TB": [(1976, 27.976, -82.503, "America/New_York")],
    "TEN": [(1997, 36.166, -86.771, "America/Chicago")],
    "WAS": [(1937, 38.908, -76.864, "America/New_York")],
}

# nflverse stadium_id prefix -> (lat, lon, tz) for international / neutral venues
NEUTRAL_SITES = {
    "LON": (51.556, -0.280, "Europe/London"),
    "MEX": (19.303, -99.150, "America/Mexico_City"),
    "GER": (48.219, 11.625, "Europe/Berlin"),
    "FRA": (50.069, 8.646, "Europe/Berlin"),
    "SAO": (-23.545, -46.474, "America/Sao_Paulo"),
    "MAD": (40.453, -3.688, "Europe/Madrid"),
    "DUB": (53.335, -6.228, "Europe/Dublin"),
    "MEL": (-37.820, 144.983, "Australia/Melbourne"),
    "TOR": (43.641, -79.389, "America/Toronto"),
    "BER": (52.515, 13.239, "Europe/Berlin"),
    "RIO": (-22.912, -43.230, "America/Sao_Paulo"),
    "PAR": (48.924, 2.360, "Europe/Paris"),
    "MUN": (48.219, 11.625, "Europe/Berlin"),
}


def team_home(team: str, season: int):
    rows = TEAM_HOME.get(team)
    if not rows:
        return None
    best = rows[0]
    for r in rows:
        if season >= r[0]:
            best = r
    return best[1], best[2], best[3]


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
