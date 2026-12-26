"""Public discography metadata only. No streams, audio previews or lyrics."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from db import make_uid

CATALOG = Path(__file__).resolve().parent / "data" / "netease-catalog.json"
CST = timezone(timedelta(hours=8))


def _matches(artist: dict, name: str) -> bool:
    names = {artist["name"], *(artist.get("aliases") or [])}
    if artist["id"] == "wangyiheng":
        names.add("王一珩OneSD")
    return name in names


def _https(url: str) -> str:
    url = re.sub(r"^http://", "https://", url or "")
    return url if url.startswith("https://") else ""


def netease_works(artist: dict, data: dict) -> list[dict]:
    """Accept only the configured artist and credited releases."""
    target = str(artist["netease_artist_id"])
    owner = data.get("artist") or {}
    if (data.get("code") not in (None, 200) or not isinstance(data.get("hotAlbums"), list)
            or str(owner.get("id")) != target or not _matches(artist, owner.get("name"))):
        raise ValueError("Unrecognized NetEase artist catalog")
    works = []
    for album in data["hotAlbums"]:
        if album.get("artists") and not any(str(a.get("id")) == target for a in album["artists"]):
            continue
        aid = str(album.get("id") or "")
        name = str(album.get("name") or "").strip()
        if not aid.isdigit() or not name or not album.get("publishTime"):
            continue
        date = datetime.fromtimestamp(int(album["publishTime"]) / 1000, CST).date()
        works.append({
            "title": name, "published_at": date.isoformat(), "platform": "网易云",
            "url": f"https://music.163.com/#/album?id={aid}",
            "cover_url": _https(album.get("picUrl")),
            "kind": "专辑" if album.get("type") in ("Album", "专辑") else "单曲",
            "uid": make_uid("ncm", target, aid),
        })
    return works


def cached_works(roster: list[dict]) -> dict[str, list[dict]]:
    try:
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))["artists"]
    except (OSError, ValueError, KeyError):
        return {}
    out = {}
    for ent in roster:
        key = ent.get("netease_artist_id")
        if key and key in catalog:
            try:
                out[ent["id"]] = netease_works(ent, catalog[key])
            except (TypeError, ValueError, KeyError):
                continue
    return out


def apple_works(batch: list[dict], http_get) -> dict[str, list[dict]]:
    """Use Apple's ID-based public album lookup when the primary catalog fails."""
    roster = {str(a["apple_music_id"]): a for a in batch if str(a.get("apple_music_id", "")).isdigit()}
    if not roster:
        return {}
    url = ("https://itunes.apple.com/lookup?id=" + ",".join(roster)
           + "&country=cn&entity=album&limit=16&sort=recent&lang=zh_cn")
    rows = json.loads(http_get(url, timeout=8))["results"]
    result = {}
    owner = None
    # The response contains an artist header followed by their albums. Never
    # attribute another artist's records when a header is missing or mismatched.
    for row in rows:
        if row.get("wrapperType") == "artist":
            owner = roster.get(str(row.get("artistId")))
            if owner and _matches(owner, row.get("artistName")):
                result[owner["id"]] = []
            else:
                owner = None
            continue
        if not owner or row.get("wrapperType") != "collection":
            continue
        title = str(row.get("collectionName") or "").strip()
        collection = str(row.get("collectionId") or "")
        date = str(row.get("releaseDate") or "")[:10]
        if not title or not collection.isdigit() or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            continue
        # Some records credit the ensemble rather than the soloist's numeric ID.
        credits = re.split(r"[,、&，]\s*", row.get("artistName") or "")
        if (str(row.get("artistId")) != str(owner["apple_music_id"]) and
                not any(_matches(owner, name.strip()) for name in credits)):
            continue
        result[owner["id"]].append({
            "title": title.removesuffix(" - Single").removesuffix(" - EP"),
            "kind": "单曲" if title.endswith(" - Single") else "专辑",
            "platform": "Apple Music", "published_at": date,
            "uid": make_uid("apple", owner["id"], collection),
            "cover_url": _https(row.get("artworkUrl100")),
            "url": f"https://music.apple.com/cn/album/{collection}",
        })
    return result


def release_feeds(artist: dict, works: list[dict], recent_days: int = 120) -> list[dict]:
    today = datetime.now(CST).date()
    items = []
    for work in sorted(works, key=lambda w: w["published_at"], reverse=True):
        title, kind, site = work["title"], work["kind"], work["platform"]
        date = work["published_at"]
        days = (today - datetime.fromisoformat(date).date()).days
        if not 0 <= days <= recent_days:
            continue
        cover = work["cover_url"]
        items.append({
            "uid": work["uid"], "category": "音乐", "platform": site,
            "author": f'{artist["name"]} · {site}',
            "title": f'{artist["name"]} · 《{title}》',
            "content": f'{artist["name"]} · 《{title}》 · {kind} · {date}',
            "url": work["url"], "published_at": date + " 00:00", "tags": f"音乐,{kind}",
            "cover_url": cover, "images_json": json.dumps([cover] if cover else [], ensure_ascii=False),
            "media_type": "音源", "likes": "", "group_name": artist["group"],
            "artist_id": artist["id"], "artist_name": artist["name"], "artists": [artist["id"]],
            "account_role": "音乐", "priority": int(days <= 14),
        })
    return items[:5]
