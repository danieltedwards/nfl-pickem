"""V2 command line:  python -m nfl_pickem.v2 {build|run|report|predict|settle}"""
import argparse

from nfl_pickem.v2 import build, finalize, live, run


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m nfl_pickem.v2")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="refresh nflverse data and rebuild V2 features")
    b.add_argument("--seasons", default="2012:2026"); b.add_argument("--refresh-current", type=int, default=None)
    r = sub.add_parser("run", help="walk-forward all 10 engines + ensemble (~4 min)")
    r.add_argument("--early-line", action="store_true")
    sub.add_parser("report", help="audits + comparative report")
    p = sub.add_parser("predict", help="write the weekly board and freeze picks")
    p.add_argument("--season", type=int, required=True); p.add_argument("--week", type=int, required=True)
    p.add_argument("--refreeze", action="store_true")
    s = sub.add_parser("settle", help="grade frozen V1+V2 picks, update the prospective tracker")
    s.add_argument("--season", type=int, required=True); s.add_argument("--week", type=int, required=True)
    a = ap.parse_args()
    if a.cmd == "build":
        lo, hi = map(int, a.seasons.split(":"))
        build.build(list(range(lo, hi + 1)), a.refresh_current)
    elif a.cmd == "run":
        run.run_all(a.early_line)
    elif a.cmd == "report":
        print(finalize.run())
    elif a.cmd == "predict":
        print(live.predict(a.season, a.week, freeze=not a.refreeze))
    elif a.cmd == "settle":
        print(live.settle(a.season, a.week))


if __name__ == "__main__":
    main()
