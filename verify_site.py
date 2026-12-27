"""Validate the files Pages is about to publish. No network or database access."""
from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from artists import SGQT_MEMBER_IDS
from calendar_feeds import ALARMS, GROUPS


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "img", "link"}:
            path = dict(attrs).get("href" if tag == "link" else "src", "")
            if path.startswith("./"):
                self.paths.add(path[2:])


def require(valid, message):
    if not valid:
        raise ValueError(message)


def check_public(value):
    if isinstance(value, list):
        for item in value:
            check_public(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            require(key.lower() not in {"cookie", "weibo_cookie", "rsshub_urls", "password",
                    "access_token", "authorization", "withyuan_plans_v1", "browser_profile"},
                    f"Unexpected private field: {key}")
            check_public(item)


def check_data(full, current, history):
    require(current.get("history_batch") and current["history_batch"] == history.get("history_batch"),
            "History belongs to a different deployment")
    for key in ("generated_at", "sync", "artists", "changes"):
        require(current.get(key) == full[key], f"Snapshot metadata mismatch: {key}")
    ids = {a["id"] for a in full["artists"]}
    require("sgqt" in ids and not SGQT_MEMBER_IDS.intersection(ids), "Check the group roster")
    for section in ("events", "feeds"):
        rows = current[section] + history[section]
        keys = [row["uid"] for row in rows]
        require(current[section] and len(keys) == len(full[section]) == len(set(keys)),
                f"Empty or duplicate records: {section}")
        source = {row["uid"]: row for row in full[section]}
        for row in rows:
            expected = source.get(row["uid"], {})
            require(row == {k: v for k, v in expected.items()
                           if k not in {"artists_json", "images_json", "created_at"}},
                    f"Snapshot content mismatch: {section}")
            if not row.get("is_manual"):
                require(row.get("artist_id") not in SGQT_MEMBER_IDS and
                        not SGQT_MEMBER_IDS.intersection(row.get("artists") or []),
                        f"Found a retired personal source: {section}")
    for row in full["sync"]["sources"].values():
        require(row.keys() <= {"ok", "count", "status"}, "Unexpected sync diagnostics")
    return ids


def verify(root):
    assets = Assets()
    assets.feed((root / "index.html").read_text(encoding="utf-8"))
    require({"app.js", "glass.js", "sky.svg", "history.js", "preferences.js"} <= assets.paths,
            "Missing frontend entry point")
    for path in assets.paths | {"stage.svg", "libraries.txt"}:
        require((root / path).stat().st_size > 0, f"Empty asset: {path}")
    snapshots = {}
    for name in ("site-data", "current", "history", "previous-events"):
        data = json.loads((root / "data" / (name + ".json")).read_bytes())
        check_public(data)
        snapshots[name] = data
    full = snapshots["site-data"]
    ids = check_data(full, snapshots["current"], snapshots["history"])
    require(full["sync"]["sources_ok"] and full["sync"]["fetched_total"], "Empty sync")
    calendars = 0
    for scope in {"all", *GROUPS, *ids}:
        for kind in ("", "-tickets"):
            for delay in ALARMS:
                name = scope + kind + (f"-{delay}" if delay else "") + ".ics"
                calendar = (root / "calendars" / name).read_text(encoding="utf-8").replace("\n ", "")
                uids = re.findall(r"^UID:(.+)$", calendar, re.MULTILINE)
                require(calendar.startswith("BEGIN:VCALENDAR\n") and calendar.endswith("END:VCALENDAR\n")
                        and len(uids) == len(set(uids)) == calendar.count("BEGIN:VEVENT")
                        == calendar.count("END:VEVENT"), f"Invalid calendar: {name}")
                calendars += 1
    print(f"Verified {len(assets.paths)} assets, {len(ids)} artists, {calendars} calendars and both data files.")


if __name__ == "__main__":
    verify(Path(sys.argv[1] if len(sys.argv) > 1 else "docs"))
