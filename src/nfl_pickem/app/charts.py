"""Small server-side SVG charts (no external JS libraries, render offline)."""
from __future__ import annotations

import html

import numpy as np

ACC, ACC2, GRID, TXT = "#4ade80", "#60a5fa", "#263041", "#94a3b8"


def _svg(w, h, body):
    return f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" preserveAspectRatio="xMidYMid meet">{body}</svg>'


def dist_bar(dist: list[float], w=420, h=150) -> str:
    if not dist:
        return ""
    n = len(dist)
    bw = (w - 40) / n
    mx = max(dist) or 1
    out = []
    for i, p in enumerate(dist):
        bh = (h - 40) * p / mx
        x = 30 + i * bw
        out.append(f'<rect x="{x + 2:.1f}" y="{h - 22 - bh:.1f}" width="{bw - 4:.1f}" height="{bh:.1f}" rx="2" fill="{ACC if i == n - 1 else ACC2}"><title>{i} wins: {100 * p:.1f}%</title></rect>')
        out.append(f'<text x="{x + bw / 2:.1f}" y="{h - 8}" fill="{TXT}" font-size="10" text-anchor="middle">{i}</text>')
        out.append(f'<text x="{x + bw / 2:.1f}" y="{h - 26 - bh:.1f}" fill="{TXT}" font-size="9" text-anchor="middle">{100 * p:.0f}%</text>')
    return _svg(w, h, "".join(out))


def line_sweep(sweep: list[dict], market_home_spread: float, w=520, h=200) -> str:
    """P(home covers) and P(away covers) as the HOME spread moves."""
    if not sweep:
        return ""
    xs = np.array([s["home_spread"] for s in sweep])
    x0, x1 = xs.min(), xs.max()
    X = lambda v: 40 + (w - 60) * (v - x0) / max(x1 - x0, 1e-9)  # noqa: E731
    Y = lambda p: 10 + (h - 40) * (1 - p)  # noqa: E731
    out = [f'<line x1="40" x2="{w - 20}" y1="{Y(0.5):.1f}" y2="{Y(0.5):.1f}" stroke="{GRID}" stroke-dasharray="4 4"/>']
    for k, col in (("p_home", ACC), ("p_away", ACC2)):
        pts = " ".join(f"{X(s['home_spread']):.1f},{Y(s[k]):.1f}" for s in sweep)
        out.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2"/>')
    pts = " ".join(f"{X(s['home_spread']):.1f},{Y(s['p_push']):.1f}" for s in sweep)
    out.append(f'<polyline points="{pts}" fill="none" stroke="#f59e0b" stroke-width="1.5"/>')
    if market_home_spread is not None and x0 <= market_home_spread <= x1:
        out.append(f'<line x1="{X(market_home_spread):.1f}" x2="{X(market_home_spread):.1f}" y1="10" y2="{h - 30}" stroke="#e2e8f0" stroke-dasharray="2 3"/>')
    for v in np.arange(np.ceil(x0), x1 + 0.01, max(1, round((x1 - x0) / 8))):
        out.append(f'<text x="{X(v):.1f}" y="{h - 12}" fill="{TXT}" font-size="10" text-anchor="middle">{v:+g}</text>')
    for p in (0.25, 0.5, 0.75):
        out.append(f'<text x="34" y="{Y(p) + 3:.1f}" fill="{TXT}" font-size="10" text-anchor="end">{int(p * 100)}%</text>')
    return _svg(w, h, "".join(out))


def cumulative(series, w=760, h=220) -> str:
    """Cumulative wins minus losses, week by week."""
    if series is None or len(series) == 0:
        return ""
    y = series.net.to_numpy(float)
    lo, hi = min(y.min(), 0), max(y.max(), 0)
    X = lambda i: 40 + (w - 60) * i / max(len(y) - 1, 1)  # noqa: E731
    Y = lambda v: 10 + (h - 40) * (hi - v) / max(hi - lo, 1)  # noqa: E731
    out = [f'<line x1="40" x2="{w - 20}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke="{GRID}"/>']
    pts = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(y))
    out.append(f'<polyline points="{pts}" fill="none" stroke="{ACC}" stroke-width="1.8"/>')
    seasons = series.season.to_numpy()
    for i in range(len(seasons)):
        if i == 0 or seasons[i] != seasons[i - 1]:
            out.append(f'<line x1="{X(i):.1f}" x2="{X(i):.1f}" y1="10" y2="{h - 30}" stroke="{GRID}" stroke-dasharray="2 4"/>')
            out.append(f'<text x="{X(i) + 2:.1f}" y="{h - 12}" fill="{TXT}" font-size="10">{html.escape(str(seasons[i]))}</text>')
    for v in (lo, 0, hi):
        out.append(f'<text x="34" y="{Y(v) + 3:.1f}" fill="{TXT}" font-size="10" text-anchor="end">{v:+.0f}</text>')
    return _svg(w, h, "".join(out))
