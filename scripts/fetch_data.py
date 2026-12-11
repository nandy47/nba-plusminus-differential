"""Download the raw NBA.com stats needed for the plus-minus differential page.

Usage:
    python scripts/fetch_data.py                 # current season, default 2026-27
    python scripts/fetch_data.py --season 2025-26

Writes JSON responses, unchanged, to data/raw/<season>/:
    teams.json                 league team totals (MIN, PLUS_MINUS, W, L)
    players_<TEAM_ID>.json     player totals for each team (traded players split by team)
    lineups_<TEAM_ID>.json     5-man lineup totals for each team
    team_gamelogs.json         one row per team per game (opponent, home/away, margin)
    player_gamelogs.json       one row per player per game (minutes, +/-)

stats.nba.com rejects requests without browser-like headers and is rate limited,
so the script sends those headers, waits between calls and retries on failure.
"""

import argparse
import json
import time
from pathlib import Path

import requests

BASE = "https://stats.nba.com/stats/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Origin": "https://www.nba.com",
    "Referer": "https://www.nba.com/",
    "Connection": "keep-alive",
}

# Parameters the league "dash" endpoints insist on, even when empty.
DASH_PARAMS = {
    "SeasonType": "Regular Season",
    "LeagueID": "00",
    "PerMode": "Totals",
    "MeasureType": "Base",
    "LastNGames": 0,
    "Month": 0,
    "OpponentTeamID": 0,
    "PaceAdjust": "N",
    "Period": 0,
    "PlusMinus": "N",
    "Rank": "N",
    "TeamID": 0,
    "DateFrom": "",
    "DateTo": "",
    "GameScope": "",
    "GameSegment": "",
    "Location": "",
    "Outcome": "",
    "PORound": 0,
    "SeasonSegment": "",
    "ShotClockRange": "",
    "VsConference": "",
    "VsDivision": "",
    "Conference": "",
    "Division": "",
    "DraftPick": "",
    "DraftYear": "",
    "GameSubtype": "",
    "ISTRound": "",
    "College": "",
    "Country": "",
    "Height": "",
    "PlayerExperience": "",
    "PlayerPosition": "",
    "StarterBench": "",
    "TwoWay": 0,
    "Weight": "",
}

PAUSE_SECONDS = 0.8


def get(session, endpoint, params, retries=4):
    """GET one endpoint, retrying with backoff; returns parsed JSON."""
    for attempt in range(1, retries + 1):
        try:
            r = session.get(BASE + endpoint, params=params, headers=HEADERS, timeout=40)
            r.raise_for_status()
            time.sleep(PAUSE_SECONDS)
            return r.json()
        except (requests.RequestException, ValueError) as err:
            if attempt == retries:
                raise SystemExit(f"Failed {endpoint} {params.get('TeamID', '')}: {err}")
            wait = 3 * attempt
            print(f"  retry {attempt} for {endpoint} in {wait}s ({err})")
            time.sleep(wait)


def save(obj, path):
    path.write_text(json.dumps(obj))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", default="2026-27", help="NBA season, e.g. 2026-27")
    args = ap.parse_args()

    out = Path(__file__).resolve().parent.parent / "data" / "raw" / args.season
    out.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    dash = {**DASH_PARAMS, "Season": args.season}

    print("Team totals")
    teams = get(s, "leaguedashteamstats", dash)
    save(teams, out / "teams.json")
    team_ids = [row[0] for row in teams["resultSets"][0]["rowSet"]]

    print("Game logs")
    logs = {"Season": args.season, "SeasonType": "Regular Season", "LeagueID": "00",
            "MeasureType": "Base", "PerMode": "Totals"}
    save(get(s, "teamgamelogs", logs), out / "team_gamelogs.json")
    save(get(s, "playergamelogs", logs), out / "player_gamelogs.json")

    lineup_params = {k: v for k, v in dash.items()
                     if k not in ("DraftPick", "DraftYear", "College", "Country", "Height",
                                  "PlayerExperience", "PlayerPosition", "StarterBench",
                                  "TwoWay", "Weight", "GameScope")}
    lineup_params["GroupQuantity"] = 5

    for i, tid in enumerate(team_ids, 1):
        print(f"Team {i}/{len(team_ids)} ({tid}): players and lineups")
        save(get(s, "leaguedashplayerstats", {**dash, "TeamID": tid}), out / f"players_{tid}.json")
        save(get(s, "leaguedashlineups", {**lineup_params, "TeamID": tid}), out / f"lineups_{tid}.json")

    print(f"Done. Raw files in {out}")


if __name__ == "__main__":
    main()
