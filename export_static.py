"""Export WithYUAN static site & JSON data into docs/ for GitHub Pages."""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

import db
from fetchers import run_sync

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DOCS_DIR = BASE_DIR / "docs"
DOCS_DATA_DIR = DOCS_DIR / "data"


def export(do_sync: bool = False) -> dict:
    db.init_db()

    # Allow GitHub Actions to pass optional RSSHub URLs via env var
    env_rss = os.environ.get("RSSHUB_URLS", "").strip()
    if env_rss:
        urls = [u.strip() for u in env_rss.splitlines() if u.strip()]
        db.save_settings({"rsshub_urls": urls})

    if do_sync:
        # In CI / headless export without Playwright login, skip xhs_browser cleanly
        run_sync()

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DATA_DIR.mkdir(parents=True, exist_ok=True)

    # Copy all static frontend files
    for item in STATIC_DIR.iterdir():
        if item.is_file():
            shutil.copy2(item, DOCS_DIR / item.name)

    # Disable Jekyll processing on GitHub Pages
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")

    payload = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "sync": db.get_last_sync(),
        "events": db.list_events(),
        "feeds": db.list_feeds(limit=150),
    }
    (DOCS_DATA_DIR / "site-data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "events": len(payload["events"]),
        "feeds": len(payload["feeds"]),
        "docs_dir": str(DOCS_DIR),
    }


if __name__ == "__main__":
    summary = export(do_sync="--sync" in sys.argv)
    print(json.dumps(summary, ensure_ascii=False))
