"""Refresh everything in one command: download the latest stats, rebuild the page.

Usage (from the repo folder):
    python refresh.py                 # fetch + build for 2026-27
    python refresh.py --push          # ...then commit and push to GitHub
    python refresh.py --season 2025-26
    python refresh.py --skip-fetch    # rebuild from data already downloaded
"""

import argparse
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"


def run(cmd, check=True):
    print("$", " ".join(cmd))
    return subprocess.run(cmd, cwd=ROOT, check=check)


def main():
    ap = argparse.ArgumentParser(description="Fetch NBA.com stats and rebuild index.html")
    ap.add_argument("--season", default="2026-27", help="NBA season, e.g. 2026-27")
    ap.add_argument("--skip-fetch", action="store_true", help="rebuild without downloading")
    ap.add_argument("--push", action="store_true", help="git commit and push the refreshed files")
    args = ap.parse_args()

    try:
        import numpy, requests  # noqa: F401
    except ImportError:
        sys.exit("Missing packages. Run: pip install -r requirements.txt")

    py = sys.executable
    try:
        if not args.skip_fetch:
            print("\n== 1/2 Downloading stats from NBA.com ==")
            run([py, str(SCRIPTS / "fetch_data.py"), "--season", args.season])
        print("\n== 2/2 Computing metrics and building index.html ==")
        run([py, str(SCRIPTS / "build.py"), "--season", args.season])
    except subprocess.CalledProcessError:
        sys.exit("\nRefresh failed; index.html was not changed. See the error above.")

    if args.push:
        print("\n== Publishing to GitHub ==")
        run(["git", "add", "index.html", "data/processed"])
        # Nothing to commit (stats unchanged since last refresh) is not an error.
        if run(["git", "diff", "--cached", "--quiet"], check=False).returncode == 0:
            print("No changes since the last refresh; nothing to push.")
            return
        run(["git", "commit", "-m", f"Refresh stats ({args.season}, {date.today():%b %d, %Y})"])
        run(["git", "push"])
        print("Pushed. GitHub Pages updates in about a minute.")
    else:
        print(f"\nDone. Open {ROOT / 'index.html'} to view, or run with --push to publish.")


if __name__ == "__main__":
    main()
