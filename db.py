"""SQLite persistence, schema migration, multi-artist deduplication, and snapshot hydration for WithYUAN."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

from artists import get_artist_map, tracked_item
from public_channels import source_verification
from event_identity import mark_occurrences

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "withyuan.db"
LOCAL_SNAPSHOT_PATH = DATA_DIR / "local-snapshot.json"

CATEGORIES = [
    "开票",
    "周边预售",
    "路演",
    "演出",
    "活动",
    "影视",
    "综艺",
    "音乐",
    "直播",
    "路透",
    "物料",
    "商务",
]

DEFAULT_SETTINGS = {
    "refresh_interval_minutes": 15,
    "sources": {
        "weibo_sina": True,
        "maoyan": True,
        "netease": True,
        "news_rss": True,
        "xhs_browser": True,
    },
    "xhs_selected_artists": ["0713", "sgqt", "zhangyuan", "suxing", "luhu"],
    "xhs_max_pages": 12,
    "xhs_cookie": "",
    "weibo_cookie": "",
    "rsshub_urls": [],
}

SEED_EVENTS = [
    {
        "uid": "seed-2026-12-25-foshan-ticket",
        "title": "「白日梦」佛山跨年特别场 · 再次开票",
        "category": "开票",
        "event_date": "2026-12-25",
        "event_time": "13:18",
        "end_date": "",
        "city": "佛山",
        "venue": "大麦 / 猫眼 / 携程 / 飞猪",
        "price_info": "380 / 480 / 580 / 780 / 980 / 1280 元",
        "ticket_url": "https://www.damai.cn/",
        "action_url": "https://www.damai.cn/",
        "sale_status": "再次开票",
        "source_platform": "票务",
        "source_name": "官方票务",
        "source_url": "https://www.sina.cn/news/detail/5379227332906460.html",
        "description": "张远2026「远行」巡回演唱会特别版佛山跨年场门票于12月25日13:18在大麦、猫眼等官方渠道再次开售，每笔订单限购4张。",
        "cover_url": "",
        "media_type": "图文",
        "group_name": "0713",
        "artist_id": "zhangyuan",
        "artist_name": "张远",
        "artists_json": '["zhangyuan"]',
        "priority": 2,
        "is_featured": 0,
        "is_manual": 0,
    },
    {
        "uid": "seed-2026-12-31-foshan-concert",
        "title": "「白日梦」张远2026「远行」巡回演唱会 · 佛山跨年特别场",
        "category": "演出",
        "event_date": "2026-12-31",
        "event_time": "19:30",
        "end_date": "2027-01-01",
        "city": "佛山",
        "venue": "佛山市南海体育中心体育场",
        "price_info": "380 / 480 / 580 / 780 / 980 / 1280 元",
        "ticket_url": "https://www.damai.cn/",
        "action_url": "https://www.damai.cn/",
        "sale_status": "售票中",
        "source_platform": "微博",
        "source_name": "张远工作室",
        "source_url": "https://www.sina.cn/media/6297785592",
        "description": "「远行」巡演跨年特别版，户外体育场星空公路舞台，演出时长约270分钟，跨越零点迎接2027。场馆地址：佛山市南海区狮山镇博爱中路62号。",
        "cover_url": "",
        "media_type": "演出",
        "group_name": "0713",
        "artist_id": "zhangyuan",
        "artist_name": "张远",
        "artists_json": '["zhangyuan"]',
        "priority": 1,
        "is_featured": 1,
        "is_manual": 0,
    },
    {
        "uid": "seed-2027-01-06-shengshengbuxi",
        "title": "《声生不息》长沙录制",
        "category": "综艺",
        "event_date": "2027-01-06",
        "event_time": "",
        "end_date": "",
        "city": "长沙",
        "venue": "湖南广电",
        "price_info": "",
        "ticket_url": "",
        "action_url": "",
        "sale_status": "",
        "source_platform": "微博",
        "source_name": "全网行程汇总",
        "source_url": "https://www.sina.cn/news/detail/5377951551193131.html",
        "description": "张远2027年1月6日《声生不息》长沙站节目参与录制（具体安排以官方最终公布为准）。",
        "cover_url": "",
        "media_type": "图文",
        "group_name": "0713",
        "artist_id": "zhangyuan",
        "artist_name": "张远",
        "artists_json": '["zhangyuan"]',
        "priority": 0,
        "is_featured": 0,
        "is_manual": 0,
    },
    {
        "uid": "seed-2027-02-27-hefei-concert",
        "title": "2027 张远「远行」巡回演唱会 · 合肥站",
        "category": "演出",
        "event_date": "2027-02-27",
        "event_time": "19:30",
        "end_date": "",
        "city": "合肥",
        "venue": "合肥少荃体育中心",
        "price_info": "待官宣",
        "ticket_url": "",
        "action_url": "",
        "sale_status": "已审批",
        "source_platform": "票务",
        "source_name": "安徽省文旅厅审批",
        "source_url": "https://www.sina.cn/news/detail/5378952903789176.html",
        "description": "张远「远行」巡回演唱会合肥站已通过安徽省文化和旅游厅审批，定档2027年2月27日（周六）于合肥少荃体育中心举办。",
        "cover_url": "",
        "media_type": "演出",
        "group_name": "0713",
        "artist_id": "zhangyuan",
        "artist_name": "张远",
        "artists_json": '["zhangyuan"]',
        "priority": 1,
        "is_featured": 0,
        "is_manual": 0,
    },
]

SEED_FEEDS = [
    {
        "uid": "feed-seed-2026-12-22-hefei",
        "platform": "票务",
        "category": "演出",
        "author": "演出审批速递",
        "title": "张远「远行」巡回演唱会合肥站审批通过",
        "content": "2027张远「远行」巡回演唱会合肥站已通过安徽省文化和旅游厅审批，预计2027年2月27日（周六）在合肥少荃体育中心开唱。",
        "url": "https://www.sina.cn/news/detail/5378952903789176.html",
        "published_at": "2026-12-22 15:49",
        "tags": "演唱会,合肥站",
        "cover_url": "",
        "images_json": "[]",
        "media_type": "图文",
        "likes": "",
        "group_name": "0713",
        "artist_id": "zhangyuan",
        "artist_name": "张远",
        "artists_json": '["zhangyuan"]',
        "account_role": "票务",
        "priority": 1,
    },
    {
        "uid": "feed-seed-2026-12-22-foshan-open",
        "platform": "票务",
        "category": "开票",
        "author": "佛山跨年开票动态",
        "title": "「白日梦」佛山跨年场 12月25日13:18 再次开票",
        "content": "张远2026「远行」巡回演唱会特别版佛山跨年场定于12月31日19:30在佛山南海体育中心体育场举行，12月25日13:18在大麦、猫眼等平台开启新一轮售票。",
        "url": "https://www.sina.cn/news/detail/5379227332906460.html",
        "published_at": "2026-12-22 12:00",
        "tags": "开票,佛山跨年",
        "cover_url": "",
        "images_json": "[]",
        "media_type": "图文",
        "likes": "",
        "group_name": "0713",
        "artist_id": "zhangyuan",
        "artist_name": "张远",
        "artists_json": '["zhangyuan"]',
        "account_role": "票务",
        "priority": 2,
    },
]

_GROUP_BY_ARTIST_CACHE: dict[str, str] = {}


def _artist_group_lookup() -> dict[str, str]:
    global _GROUP_BY_ARTIST_CACHE
    if _GROUP_BY_ARTIST_CACHE:
        return _GROUP_BY_ARTIST_CACHE
    try:
        import artists as artists_mod

        _GROUP_BY_ARTIST_CACHE = {a["id"]: a["group"] for a in artists_mod.load_artists()}
    except Exception:
        _GROUP_BY_ARTIST_CACHE = {"zhangyuan": "0713"}
    return _GROUP_BY_ARTIST_CACHE


def _parse_artists_list(val: object, fallback_id: str = "zhangyuan") -> list[str]:
    if isinstance(val, list):
        items = [str(x).strip() for x in val if str(x).strip()]
    elif isinstance(val, str) and val.strip():
        try:
            parsed = json.loads(val)
            items = [str(x).strip() for x in parsed if str(x).strip()] if isinstance(parsed, list) else []
        except Exception:
            items = []
    else:
        items = []
    if not items and fallback_id:
        items = [fallback_id]
    # Deduplicate preserving order
    seen: set[str] = set()
    out: list[str] = []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _infer_group_from_artists(artist_ids: list[str], fallback: str = "0713") -> str:
    lookup = _artist_group_lookup()
    groups = {lookup[aid] for aid in artist_ids if aid in lookup}
    if len(groups) > 1:
        return "跨团"
    if len(groups) == 1:
        return next(iter(groups))
    return fallback or "0713"


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except Exception:
        pass
    return conn


def _ensure_column(cur: sqlite3.Cursor, table: str, col: str, ddl: str) -> None:
    cols = {r["name"] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()}
    if col not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def init_db() -> None:
    conn = get_conn()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT UNIQUE NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT '活动',
            event_date TEXT NOT NULL,
            event_time TEXT DEFAULT '',
            end_date TEXT DEFAULT '',
            city TEXT DEFAULT '',
            venue TEXT DEFAULT '',
            price_info TEXT DEFAULT '',
            ticket_url TEXT DEFAULT '',
            action_url TEXT DEFAULT '',
            sale_status TEXT DEFAULT '',
            source_platform TEXT DEFAULT '微博',
            source_name TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            description TEXT DEFAULT '',
            cover_url TEXT DEFAULT '',
            media_type TEXT DEFAULT '图文',
            group_name TEXT DEFAULT '0713',
            artist_id TEXT DEFAULT 'zhangyuan',
            artist_name TEXT DEFAULT '张远',
            artists_json TEXT DEFAULT '["zhangyuan"]',
            priority INTEGER DEFAULT 0,
            is_featured INTEGER DEFAULT 0,
            is_manual INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS feeds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT UNIQUE NOT NULL,
            platform TEXT NOT NULL,
            category TEXT DEFAULT '物料',
            author TEXT DEFAULT '',
            title TEXT DEFAULT '',
            content TEXT NOT NULL,
            url TEXT DEFAULT '',
            published_at TEXT NOT NULL,
            tags TEXT DEFAULT '',
            cover_url TEXT DEFAULT '',
            images_json TEXT DEFAULT '[]',
            video_url TEXT DEFAULT '',
            media_type TEXT DEFAULT '图文',
            likes TEXT DEFAULT '',
            group_name TEXT DEFAULT '0713',
            artist_id TEXT DEFAULT 'zhangyuan',
            artist_name TEXT DEFAULT '张远',
            artists_json TEXT DEFAULT '["zhangyuan"]',
            account_role TEXT DEFAULT '',
            priority INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )

    # Seamless migration for v1/v2 databases
    _ensure_column(cur, "events", "cover_url", "TEXT DEFAULT ''")
    _ensure_column(cur, "events", "media_type", "TEXT DEFAULT '图文'")
    _ensure_column(cur, "events", "group_name", "TEXT DEFAULT '0713'")
    _ensure_column(cur, "events", "artist_id", "TEXT DEFAULT 'zhangyuan'")
    _ensure_column(cur, "events", "artist_name", "TEXT DEFAULT '张远'")
    _ensure_column(cur, "events", "artists_json", """TEXT DEFAULT '["zhangyuan"]'""")
    _ensure_column(cur, "events", "priority", "INTEGER DEFAULT 0")
    _ensure_column(cur, "events", "action_url", "TEXT DEFAULT ''")
    _ensure_column(cur, "events", "sale_status", "TEXT DEFAULT ''")

    _ensure_column(cur, "feeds", "category", "TEXT DEFAULT '物料'")
    _ensure_column(cur, "feeds", "cover_url", "TEXT DEFAULT ''")
    _ensure_column(cur, "feeds", "images_json", "TEXT DEFAULT '[]'")
    _ensure_column(cur, "feeds", "video_url", "TEXT DEFAULT ''")
    _ensure_column(cur, "feeds", "media_type", "TEXT DEFAULT '图文'")
    _ensure_column(cur, "feeds", "likes", "TEXT DEFAULT ''")
    _ensure_column(cur, "feeds", "group_name", "TEXT DEFAULT '0713'")
    _ensure_column(cur, "feeds", "artist_id", "TEXT DEFAULT 'zhangyuan'")
    _ensure_column(cur, "feeds", "artist_name", "TEXT DEFAULT '张远'")
    _ensure_column(cur, "feeds", "artists_json", """TEXT DEFAULT '["zhangyuan"]'""")
    _ensure_column(cur, "feeds", "account_role", "TEXT DEFAULT ''")
    _ensure_column(cur, "feeds", "priority", "INTEGER DEFAULT 0")

    # Normalize legacy categories and null/empty artist fields
    cur.execute("UPDATE events SET category = '周边预售' WHERE category = '周边'")
    cur.execute("UPDATE feeds SET category = '周边预售' WHERE category = '周边'")
    cur.execute("UPDATE events SET group_name = '0713' WHERE group_name IS NULL OR group_name = ''")
    cur.execute("UPDATE events SET artist_id = 'zhangyuan' WHERE artist_id IS NULL OR artist_id = ''")
    cur.execute("UPDATE events SET artist_name = '张远' WHERE artist_name IS NULL OR artist_name = ''")
    cur.execute("""UPDATE events SET artists_json = '["zhangyuan"]' WHERE artists_json IS NULL OR artists_json = '' OR artists_json = '[]'""")
    cur.execute("UPDATE feeds SET group_name = '0713' WHERE group_name IS NULL OR group_name = ''")
    cur.execute("UPDATE feeds SET artist_id = 'zhangyuan' WHERE artist_id IS NULL OR artist_id = ''")
    cur.execute("UPDATE feeds SET artist_name = '张远' WHERE artist_name IS NULL OR artist_name = ''")
    cur.execute("""UPDATE feeds SET artists_json = '["zhangyuan"]' WHERE artists_json IS NULL OR artists_json = '' OR artists_json = '[]'""")
    cur.execute("UPDATE events SET action_url = ticket_url WHERE (action_url IS NULL OR action_url = '') AND ticket_url != ''")
    cur.execute("UPDATE events SET priority = 2 WHERE priority = 0 AND category IN ('开票', '周边预售')")
    cur.execute("UPDATE events SET priority = 1 WHERE priority = 0 AND category IN ('路演', '演出', '活动')")

    # Same-day deduplication uses the stored date. Keep the original UID for saved items.
    year_end = cur.execute(
        """SELECT * FROM events WHERE is_manual = 0 AND uid LIKE 'ev-%'
           AND event_date LIKE '%-12-31' AND (description LIKE '%跨年%' OR title LIKE '%跨年%')"""
    ).fetchall()
    for row in year_end:
        date = _decode_event_row(row)["event_date"]
        if date != row["event_date"]:
            cur.execute("UPDATE events SET event_date = ? WHERE id = ?", (date, row["id"]))

    cur.execute("SELECT value FROM meta WHERE key = 'settings'")
    if cur.fetchone() is None:
        cur.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            ("settings", json.dumps(DEFAULT_SETTINGS, ensure_ascii=False)),
        )

    deleted_uids = _get_deleted_uids_cur(cur)

    for ev in SEED_EVENTS:
        if ev["uid"] in deleted_uids:
            continue
        cur.execute(
            """
            INSERT OR IGNORE INTO events (
                uid, title, category, event_date, event_time, end_date,
                city, venue, price_info, ticket_url, action_url, sale_status,
                source_platform, source_name, source_url, description, cover_url,
                media_type, group_name, artist_id, artist_name, artists_json,
                priority, is_featured, is_manual
            ) VALUES (
                :uid, :title, :category, :event_date, :event_time, :end_date,
                :city, :venue, :price_info, :ticket_url, :action_url, :sale_status,
                :source_platform, :source_name, :source_url, :description, :cover_url,
                :media_type, :group_name, :artist_id, :artist_name, :artists_json,
                :priority, :is_featured, :is_manual
            )
            """,
            ev,
        )
    for fd in SEED_FEEDS:
        cur.execute(
            """
            INSERT OR IGNORE INTO feeds (
                uid, platform, category, author, title, content, url,
                published_at, tags, cover_url, images_json, media_type, likes,
                group_name, artist_id, artist_name, artists_json, account_role, priority
            ) VALUES (
                :uid, :platform, :category, :author, :title, :content, :url,
                :published_at, :tags, :cover_url, :images_json, :media_type, :likes,
                :group_name, :artist_id, :artist_name, :artists_json, :account_role, :priority
            )
            """,
            fd,
        )

    conn.commit()
    conn.close()


def make_uid(prefix: str, *parts: str) -> str:
    raw = "|".join(str(p).strip() for p in parts)
    return f"{prefix}-{hashlib.sha1(raw.encode('utf-8')).hexdigest()[:16]}"


def _get_deleted_uids_cur(cur: sqlite3.Cursor) -> set[str]:
    row = cur.execute("SELECT value FROM meta WHERE key = 'deleted_uids'").fetchone()
    if not row:
        return set()
    try:
        vals = json.loads(row["value"])
        return {str(u) for u in vals if str(u)} if isinstance(vals, list) else set()
    except Exception:
        return set()


def get_deleted_uids() -> set[str]:
    conn = get_conn()
    uids = _get_deleted_uids_cur(conn.cursor())
    conn.close()
    return uids


def _save_deleted_uids_cur(cur: sqlite3.Cursor, uids: set[str]) -> None:
    cur.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES ('deleted_uids', ?)",
        (json.dumps(sorted(uids), ensure_ascii=False),),
    )


def get_settings() -> dict:
    conn = get_conn()
    row = conn.execute("SELECT value FROM meta WHERE key = 'settings'").fetchone()
    conn.close()
    if not row:
        return dict(DEFAULT_SETTINGS)
    try:
        stored = json.loads(row["value"])
        merged = dict(DEFAULT_SETTINGS)
        merged.update(stored)
        sources = dict(DEFAULT_SETTINGS["sources"])
        for k, v in (stored.get("sources") or {}).items():
            if k in sources:
                sources[k] = bool(v)
        merged["sources"] = sources
        if not merged.get("xhs_selected_artists"):
            merged["xhs_selected_artists"] = list(DEFAULT_SETTINGS["xhs_selected_artists"])
        merged["xhs_max_pages"] = max(2, min(12, int(merged.get("xhs_max_pages", 12))))
        return merged
    except Exception:
        return dict(DEFAULT_SETTINGS)


def save_settings(new_settings: dict) -> dict:
    current = get_settings()
    if "refresh_interval_minutes" in new_settings:
        val = int(new_settings["refresh_interval_minutes"])
        current["refresh_interval_minutes"] = max(5, min(180, val))
    if "sources" in new_settings and isinstance(new_settings["sources"], dict):
        for k, v in new_settings["sources"].items():
            if k in current["sources"]:
                current["sources"][k] = bool(v)
    if "xhs_selected_artists" in new_settings and isinstance(new_settings["xhs_selected_artists"], list):
        ids = [str(x).strip() for x in new_settings["xhs_selected_artists"] if str(x).strip()]
        if ids:
            current["xhs_selected_artists"] = list(dict.fromkeys(ids))
    if "xhs_max_pages" in new_settings:
        current["xhs_max_pages"] = max(2, min(12, int(new_settings["xhs_max_pages"])))
    if "xhs_cookie" in new_settings:
        current["xhs_cookie"] = str(new_settings["xhs_cookie"]).strip()
    if "weibo_cookie" in new_settings:
        current["weibo_cookie"] = str(new_settings["weibo_cookie"]).strip()
    if "rsshub_urls" in new_settings and isinstance(new_settings["rsshub_urls"], list):
        current["rsshub_urls"] = [
            str(u).strip() for u in new_settings["rsshub_urls"] if str(u).strip()
        ]

    conn = get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES ('settings', ?)",
        (json.dumps(current, ensure_ascii=False),),
    )
    conn.commit()
    conn.close()
    return current


def set_last_sync(status: dict) -> None:
    conn = get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES ('last_sync', ?)",
        (json.dumps(status, ensure_ascii=False),),
    )
    conn.commit()
    conn.close()


def get_last_sync() -> dict:
    conn = get_conn()
    row = conn.execute("SELECT value FROM meta WHERE key = 'last_sync'").fetchone()
    conn.close()
    if not row:
        return {"synced_at": "", "new_feeds": 0, "new_events": 0, "sources": {}}
    try:
        return json.loads(row["value"])
    except Exception:
        return {"synced_at": "", "new_feeds": 0, "new_events": 0, "sources": {}}


def _matches_group_or_artist(item: dict, group: str, artist_id: str) -> bool:
    arts = item.get("artists") or []
    if artist_id and artist_id != "全部":
        if item.get("artist_id") != artist_id and artist_id not in arts:
            return False
    if group and group != "全部":
        if item.get("group_name") == group:
            return True
        if item.get("group_name") == "跨团":
            lookup = _artist_group_lookup()
            return any(lookup.get(a) == group for a in arts)
        return False
    return True


def _decode_event_row(r: sqlite3.Row) -> dict:
    # Keep corrections non-destructive for both existing SQLite files and hydrated Pages data.
    from parser import repair_event_details

    item = dict(r)
    item["artists"] = _parse_artists_list(item.get("artists_json"), item.get("artist_id") or "zhangyuan")
    item["priority"] = int(item.get("priority") or 0)
    repair_event_details(item)
    return item


def _decode_feed_row(r: sqlite3.Row) -> dict:
    item = dict(r)
    try:
        item["images"] = json.loads(item.get("images_json") or "[]")
    except Exception:
        item["images"] = []
    item["artists"] = _parse_artists_list(item.get("artists_json"), item.get("artist_id") or "zhangyuan")
    item["priority"] = int(item.get("priority") or 0)
    return item


def list_events(category: str = "", query: str = "", group: str = "", artist_id: str = "",
                *, archived: bool = False) -> list[dict]:
    conn = get_conn()
    sql = "SELECT * FROM events WHERE 1=1"
    params: list = []
    if category and category != "全部":
        sql += " AND category = ?"
        params.append(category)
    if query:
        sql += " AND (title LIKE ? OR venue LIKE ? OR city LIKE ? OR description LIKE ? OR artist_name LIKE ?)"
        q = f"%{query}%"
        params.extend([q, q, q, q, q])
    rows = conn.execute(sql, params).fetchall()
    conn.close()

    registry = get_artist_map()
    decoded = []
    for row in rows:
        item = _decode_event_row(row)
        visible = tracked_item(item, registry)
        if archived and visible is None:
            decoded.append(item)
        elif not archived and visible is not None:
            visible["verification"], visible["verification_reason"] = source_verification(visible, registry)
            decoded.append(visible)
    if not archived:
        mark_occurrences(decoded)
    if (group and group != "全部") or (artist_id and artist_id != "全部"):
        decoded = [e for e in decoded if _matches_group_or_artist(e, group, artist_id)]
    # Recovered opening times and corrected dates can differ from the raw SQLite fields.
    decoded.sort(key=lambda e: (e["event_date"], -e["priority"], e["event_time"] or "", -e["id"]))
    return decoded


def get_event(event_id: int) -> dict | None:
    conn = get_conn()
    row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    conn.close()
    if not row:
        return None
    registry = get_artist_map()
    item = _decode_event_row(row)
    event = tracked_item(item, registry) or item
    event["verification"], event["verification_reason"] = source_verification(event, registry)
    mark_occurrences([event])
    return event


def _maoyan_detail(url: str) -> str:
    match = re.fullmatch(r"https://show\.maoyan\.com/qqw#/detail/(\d+)(?:\?.*)?", url or "")
    return match[1] if match else ""


def _enrich_existing_event(cur: sqlite3.Cursor, existing: sqlite3.Row, ev: dict, new_artists: list[str]) -> None:
    old_artists = _parse_artists_list(existing["artists_json"], existing["artist_id"])
    merged_artists = _parse_artists_list(old_artists + new_artists, existing["artist_id"])
    merged_group = _infer_group_from_artists(merged_artists, existing["group_name"])

    is_maoyan = ev.get("source_platform") == "猫眼"
    same_uid = existing["uid"] == ev["uid"]
    detail_id = _maoyan_detail(ev.get("ticket_url"))
    alias = bool(is_maoyan and detail_id and ev["uid"] == "maoyan-" + detail_id
                 and detail_id == _maoyan_detail(existing["ticket_url"]) and not _ticket_drop(dict(existing)))
    # A listing may only publish the starting night of a midnight concert.
    # Don't discard an issuer's end date, title or description on a routine poll.
    moved = alias and (ev["event_date"] != existing["event_date"]
                       or (ev.get("event_time") and ev["event_time"] != existing["event_time"]))
    is_listing = moved or (is_maoyan and same_uid and existing["source_platform"] == "猫眼"
                           and ev.get("ticket_url") and ev.get("uid", "").startswith("maoyan-"))
    same_post = ((same_uid or existing["source_url"] == ev.get("source_url"))
                 and existing["source_platform"] == ev.get("source_platform") == "微博"
                 and (ev.get("source_url") or "").startswith("https://www.sina.cn/news/detail/"))

    price_info = existing["price_info"]
    if (is_maoyan or not price_info or price_info == "待官宣") and ev.get("price_info"):
        price_info = ev["price_info"]

    ticket_url = existing["ticket_url"]
    if (is_maoyan or not ticket_url or ticket_url == "https://www.damai.cn/") and ev.get("ticket_url"):
        ticket_url = ev["ticket_url"]

    action_url = existing["action_url"]
    new_action = ev.get("action_url") or ev.get("ticket_url") or ""
    if new_action and (
        is_maoyan
        or not action_url
        or action_url == "https://www.damai.cn/"
        or "sina.cn" in action_url
    ):
        action_url = new_action

    cover_url = ev.get("cover_url", "") if (is_maoyan and ev.get("cover_url")) else (existing["cover_url"] or ev.get("cover_url", ""))
    sale_status = existing["sale_status"] or ev.get("sale_status", "")
    if is_maoyan and ev.get("sale_status") and ev["sale_status"] != "票务信息":
        sale_status = ev["sale_status"]
    venue = existing["venue"] if len(existing["venue"] or "") >= len(ev.get("venue") or "") else ev.get("venue", "")
    event_time = existing["event_time"] or ev.get("event_time", "")
    description = existing["description"]
    if is_listing:
        # The public performance ID is stable across schedule changes. Update the
        # complete date tuple together so a new time never lands on an old day.
        event_time = ev.get("event_time") or ""
        description = ev.get("description") or description
        venue = ev.get("venue") or existing["venue"]
    elif existing["source_platform"] == "猫眼":
        # A time from a related announcement may refer to a ticket sale, not the show.
        same_listing = is_maoyan and existing["uid"] == ev["uid"]
        same_dates = (
            existing["event_date"] == ev.get("event_date")
            and (existing["end_date"] or "") == (ev.get("end_date") or "")
        )
        if existing["end_date"] or (same_listing and not same_dates):
            event_time = existing["event_time"]
        if existing["end_date"] and same_listing and same_dates:
            event_time = ev.get("event_time", event_time)
            description = ev.get("description") or description
    if same_post:
        description = ev.get("description") or description
    if ev.get("sale_status") in ("已取消", "已改期", "已延期", "补票", "二次开票"):
        sale_status = ev["sale_status"]
        description = ev.get("description") or description
    priority = max(int(existing["priority"] or 0), int(ev.get("priority") or 0))

    cur.execute(
        """
        UPDATE events SET
            price_info = ?, ticket_url = ?, action_url = ?, cover_url = ?,
            sale_status = ?, venue = ?, event_time = ?, description = ?, priority = ?,
            group_name = ?, artists_json = ?, source_url = ?, event_date = ?, end_date = ?,
            city = ?, title = ?, category = ?
        WHERE id = ?
        """,
        (
            price_info,
            ticket_url,
            action_url,
            cover_url,
            sale_status,
            venue,
            event_time,
            description,
            priority,
            merged_group,
            json.dumps(merged_artists, ensure_ascii=False),
            ev.get("source_url") if (same_post or (is_listing and same_uid)) and ev.get("source_url") else existing["source_url"],
            ev["event_date"] if is_listing else existing["event_date"],
            (ev.get("end_date") or "") if is_listing else existing["end_date"],
            ev["city"] if is_listing and ev.get("city") else existing["city"],
            ev["title"] if is_listing else existing["title"],
            "演出" if is_listing else existing["category"],
            existing["id"],
        ),
    )


def _ticket_drop(event: dict) -> bool:
    return (event.get("category") == "开票" and event.get("source_platform") != "猫眼"
            and "｜时间：" not in (event.get("description") or ""))


def _distinct_sessions(existing: sqlite3.Row, ev: dict) -> bool:
    """A sale and a show can share the same city, day, artist and title."""
    if _ticket_drop(dict(existing)) != _ticket_drop(ev):
        return True
    if (existing["city"] and ev.get("city") and existing["city"] != ev["city"]
            and "线上" not in (existing["city"], ev["city"])
            and existing["uid"] != ev.get("uid")):
        return True
    if existing["event_time"] and ev.get("event_time") and existing["event_time"] != ev["event_time"]:
        return True
    return bool(existing["source_platform"] == ev.get("source_platform") == "猫眼" and
                existing["uid"] != ev.get("uid"))


def upsert_event(ev: dict) -> bool:
    with closing(get_conn()) as conn, conn:
        return _upsert_event(conn.cursor(), ev)


def _upsert_event(cur: sqlite3.Cursor, ev: dict, deleted: set[str] | None = None) -> bool:
    artist_id = str(ev.get("artist_id") or "zhangyuan").strip()
    artist_name = str(ev.get("artist_name") or "张远").strip()
    new_artists = _parse_artists_list(ev.get("artists") or ev.get("artists_json"), artist_id)
    group_name = str(ev.get("group_name") or _infer_group_from_artists(new_artists, "0713")).strip()

    is_manual = bool(int(ev.get("is_manual", 0)))
    if deleted is None:
        deleted = _get_deleted_uids_cur(cur)
    if not is_manual and ev["uid"] in deleted:
        return False

    existing = cur.execute("SELECT * FROM events WHERE uid = ?", (ev["uid"],)).fetchone()
    if not existing and not is_manual and ev.get("source_platform") == "猫眼":
        # A public listing may have enriched a studio announcement on an earlier
        # build. Track later moves by project ID while preserving the saved UID.
        detail_id = _maoyan_detail(ev.get("ticket_url"))
        if detail_id and ev["uid"] == "maoyan-" + detail_id:
            candidates = cur.execute(
                "SELECT * FROM events WHERE is_manual = 0 AND category = '演出' AND ticket_url LIKE ?",
                (f"https://show.maoyan.com/qqw#/detail/{detail_id}%",),
            )
            matched = [r for r in candidates if _maoyan_detail(r["ticket_url"]) == detail_id]
            if len(matched) == 1:
                existing = matched[0]
    if existing and not is_manual and ev["uid"].startswith("ev-") and _distinct_sessions(existing, ev):
        # Older extracted UIDs only include the artist, day and start of the title.
        # Preserve existing saved UIDs, disambiguating a second session on collision.
        uid = make_uid("ev", ev["uid"], ev.get("category") or "", ev.get("event_time") or "")
        if uid in deleted:
            return False
        ev = dict(ev, uid=uid)
        existing = cur.execute("SELECT * FROM events WHERE uid = ?", (uid,)).fetchone()
    if existing:
        _enrich_existing_event(cur, existing, ev, new_artists)
        return False

    new_city = (ev.get("city") or "").strip()
    new_cat = (ev.get("category") or "活动").strip()
    if not is_manual:
        same_day = cur.execute("SELECT * FROM events WHERE event_date = ? AND is_manual = 0", (ev["event_date"],)).fetchall()
        norm_new = _normalize(ev["title"])
        show_cats = {"演出", "开票"}

        for row in same_day:
            old_artists = _parse_artists_list(row["artists_json"], row["artist_id"])
            overlap = bool(set(new_artists) & set(old_artists))
            if not overlap or _distinct_sessions(row, ev):
                continue
            norm_old = _normalize(row["title"])
            title_match = bool(norm_new and norm_old and (norm_new in norm_old or norm_old in norm_new))
            city_show_match = bool(
                new_city
                and new_city != "线上"
                and new_city == (row["city"] or "").strip()
                and "猫眼" in (row["source_platform"], ev.get("source_platform"))
                and new_cat in show_cats
                and (row["category"] or "") in show_cats
            )
            same_post = (ev.get("source_platform") == row["source_platform"] == "微博"
                         and (ev.get("source_url") or "").startswith("https://www.sina.cn/news/detail/")
                         and ev["source_url"] == row["source_url"] and ev.get("source_name") == row["source_name"])
            if same_post or title_match or city_show_match:
                _enrich_existing_event(cur, row, ev, new_artists)
                return False

    action_url = str(ev.get("action_url") or ev.get("ticket_url") or "").strip()
    cur.execute(
        """
        INSERT INTO events (
            uid, title, category, event_date, event_time, end_date,
            city, venue, price_info, ticket_url, action_url, sale_status,
            source_platform, source_name, source_url, description, cover_url,
            media_type, group_name, artist_id, artist_name, artists_json,
            priority, is_featured, is_manual
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ev["uid"],
            ev["title"],
            "周边预售" if new_cat == "周边" else new_cat,
            ev["event_date"],
            ev.get("event_time", ""),
            ev.get("end_date", ""),
            new_city,
            ev.get("venue", ""),
            ev.get("price_info", ""),
            ev.get("ticket_url", ""),
            action_url,
            ev.get("sale_status", ""),
            ev.get("source_platform", "微博"),
            ev.get("source_name", ""),
            ev.get("source_url", ""),
            ev.get("description", ""),
            ev.get("cover_url", ""),
            ev.get("media_type", "图文"),
            group_name,
            artist_id,
            artist_name,
            json.dumps(new_artists, ensure_ascii=False),
            int(ev.get("priority", 0)),
            int(ev.get("is_featured", 0)),
            int(ev.get("is_manual", 0)),
        ),
    )
    return True


def delete_event(event_id: int) -> bool:
    conn = get_conn()
    cur = conn.cursor()
    row = cur.execute("SELECT uid FROM events WHERE id = ?", (event_id,)).fetchone()
    if not row:
        conn.close()
        return False
    uid = row["uid"]
    cur.execute("DELETE FROM events WHERE id = ?", (event_id,))
    deleted = _get_deleted_uids_cur(cur)
    deleted.add(uid)
    _save_deleted_uids_cur(cur, deleted)
    conn.commit()
    conn.close()
    return True


def list_feeds(
    platform: str = "",
    category: str = "",
    query: str = "",
    group: str = "",
    artist_id: str = "",
    limit: int = 350,
) -> list[dict]:
    conn = get_conn()
    sql = "SELECT * FROM feeds WHERE 1=1"
    params: list = []
    if platform and platform != "全部":
        sql += " AND platform = ?"
        params.append(platform)
    if category and category != "全部":
        sql += " AND category = ?"
        params.append(category)
    if query:
        sql += " AND (title LIKE ? OR content LIKE ? OR author LIKE ? OR tags LIKE ? OR artist_name LIKE ?)"
        q = f"%{query}%"
        params.extend([q, q, q, q, q])
    sql += " ORDER BY published_at DESC, priority DESC, id DESC"
    # An older SQLite file can contain many retired accounts. Count only visible posts.
    decoded = []
    try:
        registry = get_artist_map()
        for row in conn.execute(sql, params):
            if limit >= 0 and len(decoded) >= limit:
                break
            item = tracked_item(_decode_feed_row(row), registry)
            if item and _matches_group_or_artist(item, group, artist_id):
                decoded.append(item)
    finally:
        conn.close()
    return decoded


def upsert_feed(fd: dict) -> bool:
    with closing(get_conn()) as conn, conn:
        return _upsert_feed(conn.cursor(), fd)


def _upsert_feed(cur: sqlite3.Cursor, fd: dict) -> bool:
    artist_id = str(fd.get("artist_id") or "zhangyuan").strip()
    artist_name = str(fd.get("artist_name") or "张远").strip()
    new_artists = _parse_artists_list(fd.get("artists") or fd.get("artists_json"), artist_id)
    group_name = str(fd.get("group_name") or _infer_group_from_artists(new_artists, "0713")).strip()

    images_val = fd.get("images_json")
    if not images_val and isinstance(fd.get("images"), list):
        images_val = json.dumps(fd["images"], ensure_ascii=False)
    images_val = images_val or "[]"
    video_url = str(fd.get("video_url") or "")
    if (fd.get("category") == "音乐" or fd.get("media_type") == "音源" or
            not re.fullmatch(r"https://[^\s?#]+\.(?:mp4|webm)(?:\?[^\s]*)?", video_url, re.I)):
        video_url = ""

    existing = cur.execute("SELECT * FROM feeds WHERE uid = ?", (fd["uid"],)).fetchone()
    if (not existing and fd.get("platform") == "微博"
            and (fd.get("url") or "").startswith("https://www.sina.cn/news/detail/")):
        # Cleaning a device prefix changes the old content hash. The source
        # URL, author and time agree, so keep the user's existing read marker.
        existing = cur.execute(
            "SELECT * FROM feeds WHERE platform = '微博' AND author = ? AND url = ? AND published_at = ?",
            (fd.get("author"), fd["url"], fd.get("published_at")),
        ).fetchone()
    if existing:
        old_artists = _parse_artists_list(existing["artists_json"], existing["artist_id"])
        merged_artists = _parse_artists_list(old_artists + new_artists, existing["artist_id"])
        merged_group = _infer_group_from_artists(merged_artists, existing["group_name"])
        cover_url = existing["cover_url"] or fd.get("cover_url", "")
        imgs = existing["images_json"] if existing["images_json"] not in ("", "[]", None) else images_val
        likes = fd.get("likes", "") or existing["likes"]
        priority = max(int(existing["priority"] or 0), int(fd.get("priority") or 0))
        ticket = fd.get("platform") == "猫眼"
        detail = (fd.get("platform") == "微博" and
                  str(fd.get("url") or "").startswith("https://www.sina.cn/news/detail/"))
        # A stable ticket ID must reflect stock/time changes but must not look
        # like a new post on every poll. Fix the old next-post Sina URL in place.
        changed = ticket and fd.get("content") != existing["content"]
        cur.execute(
            """
            UPDATE feeds SET cover_url = ?, images_json = ?, likes = ?, priority = ?, group_name = ?, artists_json = ?,
                video_url = ?, url = ?, title = ?, content = ?, category = ?, tags = ?, published_at = ?
            WHERE id = ?
            """,
            (cover_url, imgs, str(likes), priority, merged_group, json.dumps(merged_artists, ensure_ascii=False),
             video_url or existing["video_url"],
             fd["url"] if (ticket or detail) and fd.get("url") else existing["url"],
             fd.get("title", "") if ticket or detail else existing["title"],
             fd["content"] if ticket or detail else existing["content"],
             fd.get("category", existing["category"]) if ticket or detail else existing["category"],
             fd.get("tags", existing["tags"]) if ticket else existing["tags"],
             fd.get("published_at", existing["published_at"]) if changed else existing["published_at"],
             existing["id"]),
        )
        return False

    prefix = _normalize(fd.get("content", ""))[:36]
    if prefix and fd.get("platform") not in ("猫眼", "微博", "网易云", "Apple Music"):
        recent = cur.execute(
            "SELECT content FROM feeds WHERE artist_id = ? AND platform = ? ORDER BY id DESC LIMIT 60",
            (artist_id, fd.get("platform", "全网")),
        ).fetchall()
        for r in recent:
            if _normalize(r["content"])[:36] == prefix:
                return False

    cat = str(fd.get("category", "物料")).strip()
    if cat == "周边":
        cat = "周边预售"

    cur.execute(
        """
        INSERT INTO feeds (
            uid, platform, category, author, title, content, url,
            published_at, tags, cover_url, images_json, media_type, likes, video_url,
            group_name, artist_id, artist_name, artists_json, account_role, priority
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            fd["uid"],
            fd.get("platform", "全网"),
            cat,
            fd.get("author", ""),
            fd.get("title", ""),
            fd["content"],
            fd.get("url", ""),
            fd.get("published_at") or "",
            fd.get("tags", ""),
            fd.get("cover_url", ""),
            images_val,
            fd.get("media_type", "图文"),
            str(fd.get("likes", "")),
            video_url,
            group_name,
            artist_id,
            artist_name,
            json.dumps(new_artists, ensure_ascii=False),
            fd.get("account_role", ""),
            int(fd.get("priority", 0)),
        ),
    )
    return True


def export_local_snapshot(path: Path | None = None) -> dict:
    """Export non-secret local-only state (manual events, XHS feeds, deleted UIDs)."""
    target = Path(path) if path else LOCAL_SNAPSHOT_PATH
    conn = get_conn()
    manual_rows = conn.execute(
        "SELECT * FROM events WHERE is_manual = 1 ORDER BY event_date ASC, id ASC"
    ).fetchall()
    xhs_rows = conn.execute(
        "SELECT * FROM feeds WHERE platform = '小红书' OR uid LIKE 'xhsb-%' ORDER BY published_at DESC LIMIT 120"
    ).fetchall()
    deleted_uids = sorted(_get_deleted_uids_cur(conn.cursor()))
    conn.close()

    manual_events = []
    for r in manual_rows:
        item = _decode_event_row(r)
        item.pop("id", None)
        manual_events.append(item)

    xhs_feeds = []
    for r in xhs_rows:
        item = _decode_feed_row(r)
        item.pop("id", None)
        xhs_feeds.append(item)

    payload = {
        "manual_events": manual_events,
        "xhs_feeds": xhs_feeds,
        "deleted_uids": deleted_uids,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".snap-", suffix=".json", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, str(target))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return {
        "manual_events": len(manual_events),
        "xhs_feeds": len(xhs_feeds),
        "deleted_uids": len(deleted_uids),
    }


def import_local_snapshot(path: Path | None = None) -> dict:
    """Merge non-secret local snapshot into current DB, honoring deletions."""
    target = Path(path) if path else LOCAL_SNAPSHOT_PATH
    if not target.is_file():
        return {"manual_events": 0, "xhs_feeds": 0, "deleted_uids": 0}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return {"manual_events": 0, "xhs_feeds": 0, "deleted_uids": 0}

    file_deleted = {str(u) for u in (data.get("deleted_uids") or []) if str(u)}
    conn = get_conn()
    cur = conn.cursor()
    merged_del = _get_deleted_uids_cur(cur) | file_deleted
    if file_deleted:
        _save_deleted_uids_cur(cur, merged_del)
    for uid in merged_del:
        cur.execute("DELETE FROM events WHERE uid = ?", (uid,))
    conn.commit()
    conn.close()

    ev_added = 0
    for ev in data.get("manual_events") or []:
        if not ev.get("uid") or ev["uid"] in merged_del:
            continue
        ev = dict(ev)
        ev["is_manual"] = 1
        if upsert_event(ev):
            ev_added += 1

    fd_added = 0
    for fd in data.get("xhs_feeds") or []:
        if not fd.get("uid") or not fd.get("content"):
            continue
        if upsert_feed(fd):
            fd_added += 1

    return {"manual_events": ev_added, "xhs_feeds": fd_added, "deleted_uids": len(merged_del)}


def select_balanced_feeds(feeds: list[dict], limit: int = 360, min_per_artist: int = 10) -> list[dict]:
    """Keep up to `limit` feeds while guaranteeing every artist with items retains recent coverage."""
    if len(feeds) <= limit:
        return feeds

    by_artist: dict[str, list[dict]] = {}
    for fd in feeds:
        aid = fd.get("artist_id") or "zhangyuan"
        by_artist.setdefault(aid, []).append(fd)

    selected: list[dict] = []
    selected_uids: set[str] = set()

    for aid, items in by_artist.items():
        ranked = sorted(
            items,
            key=lambda f: (int(f.get("priority") or 0) >= 1, f.get("published_at") or ""),
            reverse=True,
        )
        # Preserve a recent discography entry even for frequently posting artists.
        releases = [fd for fd in items if fd.get("account_role") == "音乐"]
        if releases:
            latest = max(releases, key=lambda f: f.get("published_at") or "")
            ranked.remove(latest)
            ranked.insert(0, latest)
        for fd in ranked[:min_per_artist]:
            if fd["uid"] not in selected_uids:
                selected.append(fd)
                selected_uids.add(fd["uid"])

    for fd in feeds:
        if len(selected) >= limit:
            break
        if fd["uid"] not in selected_uids:
            selected.append(fd)
            selected_uids.add(fd["uid"])

    selected.sort(key=lambda f: (f.get("published_at") or "", int(f.get("priority") or 0)), reverse=True)
    return selected[:limit]


def hydrate_from_site_data(payload: dict) -> dict:
    """Hydrate rolling cloud history from an existing site-data.json payload."""
    from parser import repair_event_details

    if not isinstance(payload, dict):
        return {"events": 0, "feeds": 0}
    events = []
    for ev in payload.get("events") or []:
        if not isinstance(ev, dict) or not ev.get("uid") or not ev.get("event_date") or not ev.get("title"):
            continue
        try:
            datetime.strptime(ev["event_date"], "%Y-%m-%d")
        except (ValueError, TypeError):
            continue
        ev = dict(ev)
        repair_event_details(ev)
        events.append(ev)
    feeds = [f for f in payload.get("feeds") or [] if isinstance(f, dict) and f.get("uid") and f.get("content")]
    return upsert_batch(events, feeds)


def upsert_batch(events: list[dict], feeds: list[dict]) -> dict:
    """A sync writes all its rows in one local transaction, after network I/O."""
    with closing(get_conn()) as conn, conn:
        cur = conn.cursor()
        deleted = _get_deleted_uids_cur(cur)
        return {
            "events": sum(_upsert_event(cur, ev, deleted) for ev in events if ev["uid"] not in deleted),
            "feeds": sum(_upsert_feed(cur, fd) for fd in feeds),
        }


def _normalize(text: str) -> str:
    return re.sub(r"[\s#【】\[\]「」《》·\-—_,.，。!！?？:：'\"()（）]", "", text or "").lower()
