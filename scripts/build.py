"""Compute the plus-minus metrics and build index.html.

Usage:
    python scripts/build.py                  # uses data/raw/2026-27
    python scripts/build.py --season 2025-26

Reads the raw files written by fetch_data.py and produces:
    data/processed/<season>_players.csv   every player-team stint with all four metrics
    data/processed/<season>_teams.csv     team totals and schedule-adjusted ratings (SRS)
    index.html                            the interactive page (data embedded, no server needed)

Metrics (all per player-team stint, so traded players are split by team):
    raw     Player +/-  -  Team +/-                                  (season totals)
    p48     Player +/- per 48  -  Team +/- per 48
    sadj    Schedule-adjusted player +/- per 48  -  team SRS          (opponent + home court)
    impact  Ridge-regression coefficient from 5-man lineups          (teammates)
raw and p48 are computed in the page itself from the totals; build.py adds
adj_pm (schedule-adjusted +/- total) and impact.
"""

import argparse
import csv
import json
from datetime import date, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
LAMBDAS = [250, 500, 1000, 2000, 4000, 8000, 16000]   # ridge penalties tried, in lineup-minutes
FOLDS = 5
SRS_ITERATIONS = 200
MIN_MINUTES = 50          # player-team stints below this are dropped from the page


def table(path):
    """Return the first result set of an NBA.com response as a list of dicts."""
    rs = json.loads(path.read_text())["resultSets"][0]
    return [dict(zip(rs["headers"], row)) for row in rs["rowSet"]]


def team_ratings(team_games):
    """Simple Rating System per 48 minutes, plus the home-court edge in points per game.

    rating_t = average over t's games of (margin - home edge + opponent rating), scaled
    to 48 minutes, solved by fixed-point iteration and centred on zero.
    """
    by_game = {}
    for g in team_games:
        by_game.setdefault(g["GAME_ID"], []).append(g)
    for pair in by_game.values():
        if len(pair) == 2:
            pair[0]["opp"], pair[1]["opp"] = pair[1]["TEAM_ID"], pair[0]["TEAM_ID"]
    games = [g for g in team_games if "opp" in g]
    for g in games:
        g["home"] = " vs. " in g["MATCHUP"]
    hca = float(np.mean([g["PLUS_MINUS"] for g in games if g["home"]]))

    teams = sorted({g["TEAM_ID"] for g in games})
    raw_pm = {t: sum(g["PLUS_MINUS"] for g in games if g["TEAM_ID"] == t) for t in teams}
    raw_min = {t: sum(g["MIN"] for g in games if g["TEAM_ID"] == t) for t in teams}
    rating = {t: raw_pm[t] / raw_min[t] * 48 for t in teams}
    for _ in range(SRS_ITERATIONS):
        new = {}
        for t in teams:
            s = m = 0.0
            for g in games:
                if g["TEAM_ID"] != t:
                    continue
                edge = (hca if g["home"] else -hca) * g["MIN"] / 48
                s += g["PLUS_MINUS"] - edge + rating[g["opp"]] * g["MIN"] / 48
                m += g["MIN"]
            new[t] = s / m * 48
        mean = sum(new.values()) / len(new)
        rating = {t: v - mean for t, v in new.items()}
    # Per-minute amount by which a team's raw margin understates its schedule-adjusted one.
    team_adj_per_min = {t: (rating[t] - raw_pm[t] / raw_min[t] * 48) / 48 for t in teams}
    return rating, hca, games, team_adj_per_min


def schedule_adjusted_player_pm(player_games, team_games, rating, hca):
    """Sum over games of: +/- - home edge + opponent rating, each scaled to minutes played."""
    ctx = {(g["GAME_ID"], g["TEAM_ID"]): g for g in team_games}
    adj = {}
    for r in player_games:
        g = ctx.get((r["GAME_ID"], r["TEAM_ID"]))
        if g is None:
            continue
        mins, pm = r["MIN"] or 0.0, r["PLUS_MINUS"] or 0.0
        edge = (hca if g["home"] else -hca) * mins / 48
        key = (r["PLAYER_ID"], r["TEAM_ID"])
        adj[key] = adj.get(key, 0.0) + pm - edge + rating[g["opp"]] * mins / 48
    return adj


def ridge(rows, n, lam):
    """Minute-weighted ridge: minimise sum w (y - sum beta_lineup)^2 + lam * |beta|^2."""
    A = np.zeros((n, n))
    b = np.zeros(n)
    for idx, w, y in rows:
        A[np.ix_(idx, idx)] += w
        b[idx] += w * y
    A[np.diag_indices(n)] += lam
    return np.linalg.solve(A, b)


def lineup_impacts(lineups, team_adj_per_min):
    """Fit player coefficients on 5-man lineups; lambda picked by k-fold cross-validation."""
    ids = sorted({pid for lu in lineups for pid in lu["ids"]})
    col = {pid: i for i, pid in enumerate(ids)}
    rows = []
    for lu in lineups:
        if lu["MIN"] <= 0:
            continue
        y = (lu["PLUS_MINUS"] + lu["MIN"] * team_adj_per_min[lu["TEAM_ID"]]) / lu["MIN"] * 48
        rows.append((np.array([col[p] for p in lu["ids"]]), lu["MIN"], y))

    cv = {}
    for lam in LAMBDAS:
        err = wsum = 0.0
        for f in range(FOLDS):
            train = [r for i, r in enumerate(rows) if i % FOLDS != f]
            test = [r for i, r in enumerate(rows) if i % FOLDS == f]
            beta = ridge(train, len(ids), lam)
            for idx, w, y in test:
                err += w * (y - beta[idx].sum()) ** 2
                wsum += w
        cv[lam] = err / wsum
        print(f"  lambda {lam:>6}: CV weighted MSE {cv[lam]:.1f}")
    best = min(cv, key=cv.get)
    beta = ridge(rows, len(ids), best)
    return {pid: float(beta[col[pid]]) for pid in ids}, best, len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", default="2026-27")
    args = ap.parse_args()
    raw = ROOT / "data" / "raw" / args.season
    if not (raw / "teams.json").exists():
        raise SystemExit(f"No raw data in {raw}. Run: python scripts/fetch_data.py --season {args.season}")

    team_rows = table(raw / "teams.json")
    team_games = table(raw / "team_gamelogs.json")
    player_games = table(raw / "player_gamelogs.json")
    abbr = {g["TEAM_ID"]: g["TEAM_ABBREVIATION"] for g in team_games}

    print("Schedule-adjusted team ratings")
    rating, hca, team_games, team_adj_per_min = team_ratings(team_games)
    adj_pm = schedule_adjusted_player_pm(player_games, team_games, rating, hca)

    print("Lineup ridge regression")
    lineups = []
    for t in team_rows:
        for lu in table(raw / f"lineups_{t['TEAM_ID']}.json"):
            lu["ids"] = [int(x) for x in lu["GROUP_ID"].strip("-").split("-")]
            lineups.append(lu)
    impact, best_lambda, n_lineups = lineup_impacts(lineups, team_adj_per_min)

    teams, players = [], []
    for t in team_rows:
        tid = t["TEAM_ID"]
        teams.append({"id": tid, "ab": abbr[tid], "name": t["TEAM_NAME"], "gp": t["GP"],
                      "w": t["W"], "l": t["L"], "min": round(t["MIN"], 1),
                      "pm": t["PLUS_MINUS"], "srs": round(rating[tid], 2)})
        for p in table(raw / f"players_{tid}.json"):
            if (p["MIN"] or 0) < MIN_MINUTES:
                continue
            a = adj_pm.get((p["PLAYER_ID"], tid))
            players.append({"n": p["PLAYER_NAME"], "id": p["PLAYER_ID"], "tid": tid,
                            "gp": p["GP"], "min": round(p["MIN"], 1), "pm": p["PLUS_MINUS"],
                            "adj_pm": None if a is None else round(a, 1),
                            "impact": None if p["PLAYER_ID"] not in impact
                            else round(impact[p["PLAYER_ID"]], 2)})

    # CSVs with every metric spelled out, for analysis outside the page.
    out = ROOT / "data" / "processed"
    out.mkdir(parents=True, exist_ok=True)
    tmap = {t["id"]: t for t in teams}
    with open(out / f"{args.season}_players.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["player", "team", "gp", "min", "share_of_team_min", "player_pm", "team_pm",
                    "diff_raw", "diff_per48", "diff_sched_adj_per48", "lineup_impact"])
        for p in players:
            t = tmap[p["tid"]]
            sadj = None if p["adj_pm"] is None else p["adj_pm"] / p["min"] * 48 - t["srs"]
            w.writerow([p["n"], t["ab"], p["gp"], p["min"], round(p["min"] / t["min"], 3),
                        p["pm"], t["pm"], p["pm"] - t["pm"],
                        round(p["pm"] / p["min"] * 48 - t["pm"] / t["min"] * 48, 2),
                        None if sadj is None else round(sadj, 2), p["impact"]])
    with open(out / f"{args.season}_teams.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["team", "name", "gp", "w", "l", "min", "pm", "srs_per48"])
        for t in teams:
            w.writerow([t["ab"], t["name"], t["gp"], t["w"], t["l"], t["min"], t["pm"], t["srs"]])

    last = max(datetime.fromisoformat(g["GAME_DATE"][:10]).date() for g in team_games)
    pulled = date.fromtimestamp((raw / "teams.json").stat().st_mtime)
    fmt = lambda d: d.strftime("%b %d, %Y").replace(" 0", " ")
    payload = {"season": args.season, "through": fmt(last), "pulled": fmt(pulled),
               "hca": round(hca, 2), "lambda": best_lambda, "n_lineups": n_lineups,
               "teams": teams, "players": players}

    template = (ROOT / "templates" / "index.template.html").read_text(encoding="utf-8")
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = template.replace("/*__DATA__*/null", data)
    (ROOT / "index.html").write_text(html, encoding="utf-8")
    print(f"Wrote index.html ({len(players)} player-team stints, {len(teams)} teams, "
          f"home edge {hca:.2f}, lambda {best_lambda})")


if __name__ == "__main__":
    main()
