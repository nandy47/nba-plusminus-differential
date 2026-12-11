# NBA plus-minus differential

**[Open the interactive page →](https://nandy47.github.io/nba-plusminus-differential/)** · or open [`index.html`](index.html) locally in any browser

Who outplays their own team? This project compares every NBA player's plus-minus with his team's, ranks the league's top 20, and shows the top 3 on every team. A minutes filter removes low-minute players, and four versions of the metric go from the simple definition to a lineup regression model.

Data: official [NBA.com/Stats](https://www.nba.com/stats) for the 2026-27 regular season, through games of Dec 10, 2026.

---

## The four metrics

| Metric | Formula | Corrects for |
|---|---|---|
| **Raw differential** | Player +/- − Team +/- (season totals) | Nothing: this is the original definition |
| **Per 48** | Player +/- per 48 min − Team +/- per 48 min | Different minutes and games played |
| **Schedule-adjusted per 48** | (Σ over games: +/- − home edge + opponent rating × min/48) per 48 − team SRS | Opponent strength and home court |
| **Lineup-adjusted impact** | Ridge regression coefficient fitted on all 5-man lineups | Teammate quality |

**Why the raw version misleads.** A player's +/- is part of his team's +/-, so *Player − Team* is simply minus the team's margin in all the minutes he **wasn't** playing, including games he missed. On a −283 team, nearly every rotation player looks strongly positive, so the raw leaderboard tilts toward the worst teams. Per-48 compares rates instead, so a player who is exactly average for his team scores about 0 on any team.

**Schedule adjustment.** Team strength is a Simple Rating System (SRS) solved by fixed-point iteration over team game logs: a team's rating is its average margin minus the home edge, plus the average rating of the opponents it faced, on a per-48 scale and centred on 0. Each player game is then credited with the opponent's rating and debited the home edge (the season's mean home margin), scaled to the minutes he played.

**Lineup model (a lightweight version of RAPM).** Each 5-man lineup is one observation:

```
margin_per_48(lineup) ≈ β₁ + β₂ + β₃ + β₄ + β₅        weighted by lineup minutes
minimise  Σ w (y − Σβ)²  +  λ Σ β²
```

The target is schedule-adjusted using the team's SRS. Because starters almost always play together, their columns are nearly collinear. Ridge regularisation (λ chosen by 5-fold cross-validation) keeps the coefficients stable and pulls small samples toward 0. A β of +2 means a lineup with him scores about 2 more points per 48 minutes than the same unit with an average player. It is an absolute measure of the player, not relative to his team.

**Minutes filter.** Share of team minutes = player minutes ÷ total minutes of all his team's games. The default is 40% (about 19 minutes a night over every team game), with presets at 0, 25 and 55%. Because missed games count against the share, injured stars drop out at 40%. Lower the slider to see them.

**Traded players** are counted separately for each team, so each stint is compared with the right team's numbers.

---

## Reproduce it

Requires Python 3.10+.

```bash
git clone https://github.com/nandy47/nba-plusminus-differential.git
cd nba-plusminus-differential
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python refresh.py                    # downloads stats (63 requests, 1-2 min) and rebuilds index.html
open index.html                      # macOS; on Windows: start index.html; Linux: xdg-open index.html
```

`refresh.py` options:

| Command | What it does |
|---|---|
| `python refresh.py` | Download the latest stats and rebuild `index.html` and the CSVs |
| `python refresh.py --push` | Same, then commit and push so GitHub Pages updates (skips if nothing changed) |
| `python refresh.py --skip-fetch` | Rebuild from data already downloaded (e.g. after editing the template) |
| `python refresh.py --season 2025-26` | Any other season |

The two steps can also be run separately: `python scripts/fetch_data.py` then `python scripts/build.py`.

### What each file does

```
refresh.py                    one command: fetch + build (+ optional git push)
scripts/fetch_data.py         downloads raw JSON from stats.nba.com into data/raw/<season>/
scripts/build.py              SRS ratings, schedule adjustment, ridge regression → CSVs + index.html
templates/index.template.html page layout and interactivity; build.py injects the data
index.html                    the finished page: self-contained, works offline and on GitHub Pages
data/processed/*.csv          every player-team stint with all four metrics, plus team ratings
```

Endpoints used: `leaguedashteamstats`, `leaguedashplayerstats` (per team), `leaguedashlineups` (5-man, per team), `teamgamelogs`, `playergamelogs`.

### Troubleshooting

- **Requests hang or time out.** stats.nba.com sometimes blocks cloud servers and VPNs, and throttles fast clients. Run the fetch from a home connection. If it is still throttled, raise `PAUSE_SECONDS` in `fetch_data.py`.
- **Numbers differ slightly from the published page.** NBA.com updates stats after every game night, and also corrects them retroactively.
- **No team logos.** Logos load from NBA.com's CDN (`cdn.nba.com/logos/nba/<TEAM_ID>/...`), so they need an internet connection. If they fail to load, the page hides them.

---

## Publish on GitHub Pages

Repository **Settings → Pages → Build and deployment → Source: Deploy from a branch → Branch: `main` / `(root)` → Save**. After about a minute the page is live at `https://<your-username>.github.io/nba-plusminus-differential/`.

## Limitations

- Season sample is ~25 games; +/- is noisy. In the lineup model, treat gaps under about one point as noise.
- Opponents are adjusted at the level of whole games, not lineup against lineup. The next step is full RAPM on play-by-play stints, which handles teammates and opponents together. Adding box-score priors would bring it closer to the approach of metrics like EPM, LEBRON or DARKO.
- No garbage-time filtering.

## Credits

Stats © NBA Media Ventures, via NBA.com/Stats. Team logos are trademarks of the NBA and its teams, loaded from the NBA's CDN and not stored in this repository. This is an unofficial personal analytics project.
