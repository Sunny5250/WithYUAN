"""Hydrating static exporter for WithYUAN GitHub Pages (docs/).

Zero-bot-commit persistence flow:
1. Hydrate SQLite from the live deployed site-data.json (fallback to checked-in docs/data/site-data.json)
   so rolling 180-day cloud history survives stateless GitHub Actions runs.
2. Merge non-secret data/local-snapshot.json (local XHS feeds + manual events + deletion tombstones).
3. Run live cloud-safe sync (or optional local XHS sync when --xhs is passed).
4. Export size-bounded, artist-balanced docs/data/site-data.json with zero secrets/cookies.
"""

from __future__ import annotations

import json
import os
import shutil
import ssl
import sys
import urllib.request
import zlib
from datetime import datetime, timedelta
from pathlib import Path

import artists as artists_mod
import db
from calendar_feeds import write_subscriptions
from event_updates import update_history
from fetchers import run_sync

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DOCS_DIR = BASE_DIR / "docs"
DOCS_DATA_DIR = DOCS_DIR / "data"

DEFAULT_PAGES_DATA_URL = "https://sunny5250.github.io/WithYUAN/data/site-data.json"
MAX_EXPORT_EVENTS = 400
MAX_EXPORT_FEEDS = 360
MIN_FEEDS_PER_ARTIST = 10


def _fetch_remote_site_data(*, fallback: bool = True) -> dict | None:
    url = os.environ.get("PAGES_DATA_URL", DEFAULT_PAGES_DATA_URL).strip()
    if url:
        try:
            ctx = ssl.create_default_context()
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "WithYUAN-Hydrator/1.0", "Cache-Control": "no-cache"},
            )
            with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if isinstance(data, dict) and ("events" in data or "feeds" in data):
                    return data
        except Exception:
            pass

    if not fallback:
        return None
    local_prev = DOCS_DATA_DIR / "site-data.json"
    if local_prev.is_file():
        try:
            data = json.loads(local_prev.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return None


def site_is_current(now: datetime) -> bool:
    # Never let a checkout's local snapshot suppress a cloud sync. CI uses Asia/Shanghai.
    data = _fetch_remote_site_data(fallback=False)
    if not data or not all(isinstance(data.get(k), list) for k in ("artists", "feeds", "events")):
        return False
    status = data.get("sync")
    if not isinstance(status, dict) or not status.get("sources_ok") or not status.get("fetched_total"):
        return False
    try:
        last = datetime.strptime(status.get("synced_at", ""), "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return False
    print(f"Last successful sync: {last:%Y-%m-%d %H:%M} (Asia/Shanghai)")
    return timedelta(0) <= now - last < timedelta(minutes=25)


def _select_bounded_events(events: list[dict]) -> list[dict]:
    cutoff = (datetime.now() - timedelta(days=180)).strftime("%Y-%m-%d")
    today = datetime.now().strftime("%Y-%m-%d")
    upcoming = [e for e in events if (e.get("event_date") or "") >= today]
    recent_past = [e for e in events if cutoff <= (e.get("event_date") or "") < today]
    recent_past.sort(key=lambda e: e.get("event_date", ""), reverse=True)
    combined = upcoming + recent_past[: max(0, MAX_EXPORT_EVENTS - len(upcoming))]
    combined.sort(key=lambda e: (e.get("event_date", ""), -int(e.get("priority") or 0), e.get("event_time", "")))
    return combined[:MAX_EXPORT_EVENTS]


def _select_balanced_feeds(feeds: list[dict]) -> list[dict]:
    return db.select_balanced_feeds(feeds, limit=MAX_EXPORT_FEEDS, min_per_artist=MIN_FEEDS_PER_ARTIST)


def write_browser_data(payload: dict) -> None:
    """A short first read, followed by the remainder of the same deployment."""
    def packed(data):
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()

    def clean(row):
        return {k: v for k, v in row.items() if k not in ("artists_json", "images_json", "created_at")}

    cutoff = (datetime.fromisoformat(payload["generated_at"]) - timedelta(days=14)).date().isoformat()
    current = dict(payload, events=[], feeds=[])
    history = dict(events=[], feeds=[])
    for ev in payload["events"]:
        active = (ev.get("end_date") or ev["event_date"]) >= cutoff or ev.get("is_manual")
        (current if active else history)["events"].append(clean(ev))
    # Keep a representative set from every artist on the first screen.
    latest = {row["uid"] for row in db.select_balanced_feeds(payload["feeds"], limit=96, min_per_artist=4)}
    for entry in payload["feeds"]:
        (current if entry["uid"] in latest else history)["feeds"].append(clean(entry))
    # A CDN can serve two different deployments while the new one propagates.
    batch = f"{zlib.crc32(packed(history)):08x}"
    for filename, data in (("current", current), ("history", history)):
        data["history_batch"] = batch
        (DOCS_DATA_DIR / f"{filename}.json").write_bytes(packed(data))


def _seed_new_artists(remote: dict) -> None:
    """Keep the first batch for newly added artists if a cloud source is unavailable."""
    previous = {a["id"] for a in remote.get("artists", []) if isinstance(a, dict) and a.get("id")}
    missing = {a["id"] for a in artists_mod.tracked_artists(artists_mod.load_artists())} - previous
    snapshot = DOCS_DATA_DIR / "site-data.json"
    if not previous or not missing or not snapshot.is_file():
        return
    data = json.loads(snapshot.read_text(encoding="utf-8"))
    db.hydrate_from_site_data({
        key: [item for item in data.get(key, [])
              if not item.get("is_manual") and item.get("artist_id") in missing]
        for key in ("events", "feeds")
    })


def export(
    do_sync: bool = False,
    include_xhs: bool = False,
    hydrate: bool = True,
    write_snapshot: bool = False,
) -> dict:
    db.init_db()

    # Apply optional CI environment secrets into SQLite (never exported to JSON)
    env_rss = os.environ.get("RSSHUB_URLS", "").strip()
    if env_rss:
        urls = [u.strip() for u in env_rss.splitlines() if u.strip()]
        db.save_settings({"rsshub_urls": urls})

    env_wb_cookie = os.environ.get("WEIBO_COOKIE", "").strip()
    if env_wb_cookie:
        db.save_settings({"weibo_cookie": env_wb_cookie})

    # Apply local snapshot tombstones BEFORE hydrating remote data so deleted events never return
    remote = None
    if hydrate:
        db.import_local_snapshot()
        remote = _fetch_remote_site_data()
        if remote:
            db.hydrate_from_site_data(remote)
            _seed_new_artists(remote)
        # Re-apply local snapshot so local edits/XHS items always win
        db.import_local_snapshot()

    sync_status = db.get_last_sync()
    if do_sync:
        result = run_sync(include_xhs=include_xhs)
        # Sources can return an empty list even when upstream blocked every request.
        # Repeated items count as a successful check, even if nothing new was added.
        if not result["sources_ok"] or not result["fetched_total"]:
            db.set_last_sync(sync_status)  # run_sync recorded the unsuccessful attempt
            raise RuntimeError(
                f'No usable sync data (sources {result["sources_ok"]}/{result["sources_total"]}, '
                f'fetched {result["fetched_total"]}). Keeping the previous export.'
            )
        sync_status = result

    if write_snapshot:
        db.export_local_snapshot()

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DATA_DIR.mkdir(parents=True, exist_ok=True)

    for item in STATIC_DIR.iterdir():
        if item.is_file():
            shutil.copy2(item, DOCS_DIR / item.name)

    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")

    events = _select_bounded_events(db.list_events())
    feeds = _select_balanced_feeds(db.list_feeds(limit=1200))
    artists_list = artists_mod.public_artists_payload()

    # Strip any internal error detail containing sensitive strings from sync report
    clean_sync = {
        "synced_at": sync_status.get("synced_at", ""),
        "duration_sec": sync_status.get("duration_sec", 0),
        "fetched_total": sync_status.get("fetched_total", 0),
        "new_feeds": sync_status.get("new_feeds", 0),
        "new_events": sync_status.get("new_events", 0),
        "sources_ok": sync_status.get("sources_ok", 0),
        "sources_total": sync_status.get("sources_total", 0),
        "sources": {
            k: {
                "ok": bool(v.get("ok")),
                "count": int(v.get("count", 0)),
                **({"status": v["status"]} if v.get("status") in ("fallback", "cached", "unavailable") else {}),
            }
            for k, v in (sync_status.get("sources") or {}).items()
            if isinstance(v, dict)
        },
    }

    payload = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "sync": clean_sync,
        "artists": artists_list,
        "events": events,
        "feeds": feeds,
    }
    payload["changes"] = update_history(remote, events, payload["generated_at"])
    calendar_count = write_subscriptions(DOCS_DIR / "calendars", payload, remote)
    write_browser_data(payload)
    out_path = DOCS_DATA_DIR / "site-data.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {
        "sync": {k: v for k, v in clean_sync.items() if k != "sources"},
        "artists": len(artists_list),
        "calendars": calendar_count,
        "events": len(events),
        "feeds": len(feeds),
        "size_kb": round(out_path.stat().st_size / 1024, 1),
        "docs_dir": str(DOCS_DIR),
    }


if __name__ == "__main__":
    if "--is-current" in sys.argv:
        sys.exit(0 if site_is_current(datetime.now()) else 1)
    summary = export(
        do_sync="--sync" in sys.argv,
        include_xhs="--xhs" in sys.argv,
        hydrate="--no-hydrate" not in sys.argv,
        write_snapshot="--snapshot" in sys.argv,
    )
    print(json.dumps(summary, ensure_ascii=False))
