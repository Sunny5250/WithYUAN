"""SQLite persistence, schema migration, deduplication, and verified seed data for WithYUAN."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "withyuan.db"

CATEGORIES = ["演出", "开票", "综艺", "音乐", "直播", "路透", "物料", "周边", "商务"]

DEFAULT_SETTINGS = {
    "refresh_interval_minutes": 15,
    "sources": {
        "weibo_studio": True,
        "weibo_daidai": True,
        "weibo_fans": True,
        "xhs_browser": True,
    },
    "xhs_keywords": [
        "张远 行程",
        "张远 演唱会",
        "张远 路透",
        "张远 物料",
        "张远 呆呆鸟 周边",
    ],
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
        "source_platform": "票务",
        "source_name": "官方票务",
        "source_url": "https://www.sina.cn/news/detail/5379227332906460.html",
        "description": "张远2026「远行」巡回演唱会特别版佛山跨年场门票于12月25日13:18在大麦、猫眼等官方渠道再次开售，每笔订单限购4张。",
        "cover_url": "",
        "media_type": "图文",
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
        "source_platform": "微博",
        "source_name": "张远工作室",
        "source_url": "https://www.sina.cn/media/6297785592",
        "description": "「远行」巡演跨年特别版，户外体育场星空公路舞台，演出时长约270分钟，跨越零点迎接2027。场馆地址：佛山市南海区狮山镇博爱中路62号。",
        "cover_url": "",
        "media_type": "演出",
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
        "source_platform": "微博",
        "source_name": "全网行程汇总",
        "source_url": "https://www.sina.cn/news/detail/5377951551193131.html",
        "description": "张远2027年1月6日《声生不息》长沙站节目参与录制（具体安排以官方最终公布为准）。",
        "cover_url": "",
        "media_type": "图文",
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
        "source_platform": "票务",
        "source_name": "安徽省文旅厅审批",
        "source_url": "https://www.sina.cn/news/detail/5378952903789176.html",
        "description": "张远「远行」巡回演唱会合肥站已通过安徽省文化和旅游厅审批，定档2027年2月27日（周六）于合肥少荃体育中心举办。",
        "cover_url": "",
        "media_type": "演出",
        "is_featured": 0,
        "is_manual": 0,
    },
    {
        "uid": "seed-2026-12-20-100places",
        "title": "《此生要去的100个地方》正片播出",
        "category": "综艺",
        "event_date": "2026-12-20",
        "event_time": "21:00",
        "end_date": "",
        "city": "线上",
        "venue": "CCTV-3 / 央视频 / 爱奇艺 / bilibili",
        "price_info": "",
        "ticket_url": "",
        "source_platform": "微博",
        "source_name": "张远工作室",
        "source_url": "https://www.sina.cn/media/6297785592",
        "description": "用脚步丈量每一寸土地，在远行中看见世界。央视三套、央视文艺、央视频、爱奇艺、bilibili同步播出。",
        "cover_url": "",
        "media_type": "视频",
        "is_featured": 0,
        "is_manual": 0,
    },
    {
        "uid": "seed-2026-12-18-daidai-ip",
        "title": "呆呆鸟的朋友们 · 校园搭子主题物料",
        "category": "周边",
        "event_date": "2026-12-18",
        "event_time": "",
        "end_date": "",
        "city": "线上",
        "venue": "呆呆鸟的朋友们官方微博",
        "price_info": "",
        "ticket_url": "",
        "source_platform": "微博",
        "source_name": "呆呆鸟的朋友们",
        "source_url": "https://www.sina.cn/media/8212512536",
        "description": "张远个人IP形象「呆呆鸟的朋友们」BIRDSFRIENDS 主题系列更新。",
        "cover_url": "",
        "media_type": "图文",
        "is_featured": 0,
        "is_manual": 0,
    },
    {
        "uid": "seed-2026-12-17-100places-extra",
        "title": "《此生要去的100个地方》云南腾冲站番外篇",
        "category": "综艺",
        "event_date": "2026-12-17",
        "event_time": "19:30",
        "end_date": "",
        "city": "线上",
        "venue": "爱奇艺 / bilibili",
        "price_info": "",
        "ticket_url": "",
        "source_platform": "微博",
        "source_name": "张远工作室",
        "source_url": "https://www.sina.cn/media/6297785592",
        "description": "行过林海，听风把时间放慢。《此生要去的100个地方》云南腾冲站番外篇上线。",
        "cover_url": "",
        "media_type": "视频",
        "is_featured": 0,
        "is_manual": 0,
    },
    {
        "uid": "seed-2026-12-12-nanchang",
        "title": "完美世界 INNC 演唱会 · 南昌站",
        "category": "演出",
        "event_date": "2026-12-12",
        "event_time": "19:30",
        "end_date": "",
        "city": "南昌",
        "venue": "南昌国际体育中心体育场",
        "price_info": "",
        "ticket_url": "",
        "source_platform": "微博",
        "source_name": "张远工作室",
        "source_url": "https://www.sina.cn/media/6297785592",
        "description": "带着热爱奔赴英雄城，现场献唱《梦》《天色晚了》等曲目，工作室已释出完整直拍。",
        "cover_url": "",
        "media_type": "视频",
        "is_featured": 0,
        "is_manual": 0,
    },
    {
        "uid": "seed-2026-11-22-wanfeng",
        "title": "新单曲《晚风》上线",
        "category": "音乐",
        "event_date": "2026-11-22",
        "event_time": "10:00",
        "end_date": "",
        "city": "线上",
        "venue": "QQ音乐 / 酷狗 / 酷我 (TME)",
        "price_info": "",
        "ticket_url": "",
        "source_platform": "微博",
        "source_name": "张远工作室",
        "source_url": "https://www.sina.cn/media/6297785592",
        "description": "单曲《晚风》于TME平台正式上线。一字一句细细推敲，最深的情愫，藏于举重若轻的字句间。",
        "cover_url": "",
        "media_type": "音源",
        "is_featured": 0,
        "is_manual": 0,
    },
    {
        "uid": "seed-2026-11-20-wuyibushini",
        "title": "《无一不是你》上线 & 《打歌2026》第十期",
        "category": "音乐",
        "event_date": "2026-11-20",
        "event_time": "19:30",
        "end_date": "",
        "city": "线上",
        "venue": "江苏卫视 / ai荔枝 / 各大音乐平台",
        "price_info": "",
        "ticket_url": "",
        "source_platform": "微博",
        "source_name": "张远工作室",
        "source_url": "https://www.sina.cn/media/6297785592",
        "description": "电视剧《十万狂花入梦来》守护曲《无一不是你》上线；同日晚《打歌2026》舞台《天色晚了》获本期“最能打歌曲”。",
        "cover_url": "",
        "media_type": "视频",
        "is_featured": 0,
        "is_manual": 0,
    },
    {
        "uid": "seed-2026-11-16-sina-live",
        "title": "新浪扫楼直播 · 畅聊「白日梦」跨年演唱会",
        "category": "直播",
        "event_date": "2026-11-16",
        "event_time": "14:30",
        "end_date": "",
        "city": "北京",
        "venue": "微博直播 / 新浪总部",
        "price_info": "",
        "ticket_url": "",
        "source_platform": "微博",
        "source_name": "张远工作室",
        "source_url": "https://www.sina.cn/media/6297785592",
        "description": "微博演出大赏新浪扫楼直播，分享「白日梦」跨年演唱会筹备故事与年终总结。",
        "cover_url": "",
        "media_type": "视频",
        "is_featured": 0,
        "is_manual": 0,
    },
    {
        "uid": "seed-2026-11-11-mudanting",
        "title": "新单曲《牡丹亭》全网上线",
        "category": "音乐",
        "event_date": "2026-11-11",
        "event_time": "10:00",
        "end_date": "",
        "city": "线上",
        "venue": "全网音乐平台",
        "price_info": "",
        "ticket_url": "",
        "source_platform": "微博",
        "source_name": "张远工作室",
        "source_url": "https://www.sina.cn/media/6297785592",
        "description": "借一场惊梦回望，容纳世间百般遗憾；以一曲温柔回响，安放每一份难平心事。",
        "cover_url": "",
        "media_type": "音源",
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
    },
    {
        "uid": "feed-seed-2026-12-20-studio-100",
        "platform": "微博",
        "category": "综艺",
        "author": "张远工作室",
        "title": "《此生要去的100个地方》今晚21:00播出",
        "content": "用脚步丈量每一寸土地，在远行中看见世界，也遇见更松弛的自己。#此生要去的100个地方# 今晚21:00 央视三套、央视文艺、央视频、爱奇艺、bilibili同步播出。",
        "url": "https://www.sina.cn/media/6297785592",
        "published_at": "2026-12-20 16:03",
        "tags": "综艺,央视三套",
        "cover_url": "",
        "images_json": "[]",
        "media_type": "视频",
        "likes": "679",
    },
    {
        "uid": "feed-seed-2026-12-20-studio-stage",
        "platform": "微博",
        "category": "物料",
        "author": "张远工作室",
        "title": "舞台精修图 · 我们跨年见",
        "content": "舞台亮起，旋律漫开。所有热爱在此汇聚，把这一刻的回响珍藏，我们跨年见！摄影：3M 妆发：杨梓轩 造型：栗爷。",
        "url": "https://www.sina.cn/media/6297785592",
        "published_at": "2026-12-20 00:18",
        "tags": "物料,舞台精修",
        "cover_url": "",
        "images_json": "[]",
        "media_type": "图文",
        "likes": "573",
    },
    {
        "uid": "feed-seed-2026-12-18-daidai",
        "platform": "微博",
        "category": "周边",
        "author": "呆呆鸟的朋友们",
        "title": "人，你的上学搭子会是鸟吗？",
        "content": "人，你的上学搭子会是鸟吗？#呆呆鸟的朋友们##BIRDSFRIENDS# 全新呆呆鸟系列内容释出。",
        "url": "https://www.sina.cn/media/8212512536",
        "published_at": "2026-12-18 14:00",
        "tags": "呆呆鸟,周边",
        "cover_url": "",
        "images_json": "[]",
        "media_type": "图文",
        "likes": "1425",
    },
    {
        "uid": "feed-seed-2026-12-12-nanchang",
        "platform": "微博",
        "category": "物料",
        "author": "张远工作室",
        "title": "南昌站《梦》《天色晚了》直拍送达",
        "content": "赴豫章之约，听雨声与歌声一同漫过江岸。今日份《梦》《天色晚了》现场直拍已发布。",
        "url": "https://www.sina.cn/media/6297785592",
        "published_at": "2026-12-12 22:59",
        "tags": "直拍,演出物料",
        "cover_url": "",
        "images_json": "[]",
        "media_type": "视频",
        "likes": "740",
    },
    {
        "uid": "feed-seed-2026-10-23-quadha",
        "platform": "微博",
        "category": "商务",
        "author": "品牌联名速递",
        "title": "张远 × 夸迪限定注光远行礼盒与小卡周边",
        "content": "张远 × 夸迪限定「注光远行」礼盒及配套周边上线，含四款限定小卡。",
        "url": "https://www.sina.cn/media/2782055027",
        "published_at": "2026-10-23 12:00",
        "tags": "商务,限定礼盒",
        "cover_url": "",
        "images_json": "[]",
        "media_type": "图文",
        "likes": "",
    },
]


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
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
            category TEXT NOT NULL DEFAULT '动态',
            event_date TEXT NOT NULL,
            event_time TEXT DEFAULT '',
            end_date TEXT DEFAULT '',
            city TEXT DEFAULT '',
            venue TEXT DEFAULT '',
            price_info TEXT DEFAULT '',
            ticket_url TEXT DEFAULT '',
            source_platform TEXT DEFAULT '微博',
            source_name TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            description TEXT DEFAULT '',
            cover_url TEXT DEFAULT '',
            media_type TEXT DEFAULT '图文',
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
            media_type TEXT DEFAULT '图文',
            likes TEXT DEFAULT '',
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

    # Seamless migration for existing v1 databases
    _ensure_column(cur, "events", "cover_url", "TEXT DEFAULT ''")
    _ensure_column(cur, "events", "media_type", "TEXT DEFAULT '图文'")
    _ensure_column(cur, "feeds", "category", "TEXT DEFAULT '物料'")
    _ensure_column(cur, "feeds", "cover_url", "TEXT DEFAULT ''")
    _ensure_column(cur, "feeds", "images_json", "TEXT DEFAULT '[]'")
    _ensure_column(cur, "feeds", "media_type", "TEXT DEFAULT '图文'")
    _ensure_column(cur, "feeds", "likes", "TEXT DEFAULT ''")

    cur.execute("SELECT value FROM meta WHERE key = 'settings'")
    if cur.fetchone() is None:
        cur.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            ("settings", json.dumps(DEFAULT_SETTINGS, ensure_ascii=False)),
        )

    # Upsert verified seed events & feeds (idempotent via INSERT OR IGNORE)
    for ev in SEED_EVENTS:
        cur.execute(
            """
            INSERT OR IGNORE INTO events (
                uid, title, category, event_date, event_time, end_date,
                city, venue, price_info, ticket_url, source_platform,
                source_name, source_url, description, cover_url, media_type,
                is_featured, is_manual
            ) VALUES (
                :uid, :title, :category, :event_date, :event_time, :end_date,
                :city, :venue, :price_info, :ticket_url, :source_platform,
                :source_name, :source_url, :description, :cover_url, :media_type,
                :is_featured, :is_manual
            )
            """,
            ev,
        )
    for fd in SEED_FEEDS:
        cur.execute(
            """
            INSERT OR IGNORE INTO feeds (
                uid, platform, category, author, title, content, url,
                published_at, tags, cover_url, images_json, media_type, likes
            ) VALUES (
                :uid, :platform, :category, :author, :title, :content, :url,
                :published_at, :tags, :cover_url, :images_json, :media_type, :likes
            )
            """,
            fd,
        )

    conn.commit()
    conn.close()


def make_uid(prefix: str, *parts: str) -> str:
    raw = "|".join(str(p).strip() for p in parts)
    return f"{prefix}-{hashlib.sha1(raw.encode('utf-8')).hexdigest()[:16]}"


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
        sources.update(stored.get("sources", {}))
        merged["sources"] = sources
        if not merged.get("xhs_keywords"):
            merged["xhs_keywords"] = list(DEFAULT_SETTINGS["xhs_keywords"])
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
    if "xhs_keywords" in new_settings and isinstance(new_settings["xhs_keywords"], list):
        kws = [str(k).strip() for k in new_settings["xhs_keywords"] if str(k).strip()]
        if kws:
            current["xhs_keywords"] = kws[:8]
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


def list_events(category: str = "", query: str = "") -> list[dict]:
    conn = get_conn()
    sql = "SELECT * FROM events WHERE 1=1"
    params = []
    if category and category != "全部":
        sql += " AND category = ?"
        params.append(category)
    if query:
        sql += " AND (title LIKE ? OR venue LIKE ? OR city LIKE ? OR description LIKE ?)"
        q = f"%{query}%"
        params.extend([q, q, q, q])
    sql += " ORDER BY event_date ASC, event_time ASC, id DESC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_event(event_id: int) -> dict | None:
    conn = get_conn()
    row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def upsert_event(ev: dict) -> bool:
    conn = get_conn()
    cur = conn.cursor()

    existing = cur.execute("SELECT id FROM events WHERE uid = ?", (ev["uid"],)).fetchone()
    if existing:
        conn.close()
        return False

    same_day = cur.execute(
        "SELECT id, title FROM events WHERE event_date = ?", (ev["event_date"],)
    ).fetchall()
    norm_new = _normalize(ev["title"])
    for row in same_day:
        norm_old = _normalize(row["title"])
        if norm_new and norm_old and (norm_new in norm_old or norm_old in norm_new):
            conn.close()
            return False

    cur.execute(
        """
        INSERT INTO events (
            uid, title, category, event_date, event_time, end_date,
            city, venue, price_info, ticket_url, source_platform,
            source_name, source_url, description, cover_url, media_type,
            is_featured, is_manual
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ev["uid"],
            ev["title"],
            ev.get("category", "物料"),
            ev["event_date"],
            ev.get("event_time", ""),
            ev.get("end_date", ""),
            ev.get("city", ""),
            ev.get("venue", ""),
            ev.get("price_info", ""),
            ev.get("ticket_url", ""),
            ev.get("source_platform", "微博"),
            ev.get("source_name", ""),
            ev.get("source_url", ""),
            ev.get("description", ""),
            ev.get("cover_url", ""),
            ev.get("media_type", "图文"),
            int(ev.get("is_featured", 0)),
            int(ev.get("is_manual", 0)),
        ),
    )
    conn.commit()
    conn.close()
    return True


def delete_event(event_id: int) -> bool:
    conn = get_conn()
    cur = conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def list_feeds(platform: str = "", category: str = "", query: str = "", limit: int = 120) -> list[dict]:
    conn = get_conn()
    sql = "SELECT * FROM feeds WHERE 1=1"
    params = []
    if platform and platform != "全部":
        sql += " AND platform = ?"
        params.append(platform)
    if category and category != "全部":
        sql += " AND category = ?"
        params.append(category)
    if query:
        sql += " AND (title LIKE ? OR content LIKE ? OR author LIKE ? OR tags LIKE ?)"
        q = f"%{query}%"
        params.extend([q, q, q, q])
    sql += " ORDER BY published_at DESC, id DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    conn.close()

    out = []
    for r in rows:
        item = dict(r)
        try:
            item["images"] = json.loads(item.get("images_json") or "[]")
        except Exception:
            item["images"] = []
        out.append(item)
    return out


def upsert_feed(fd: dict) -> bool:
    conn = get_conn()
    cur = conn.cursor()
    existing = cur.execute("SELECT id, cover_url FROM feeds WHERE uid = ?", (fd["uid"],)).fetchone()
    if existing:
        # Backfill cover/images if previously empty
        if not existing["cover_url"] and fd.get("cover_url"):
            cur.execute(
                "UPDATE feeds SET cover_url = ?, images_json = ?, likes = ? WHERE id = ?",
                (
                    fd.get("cover_url", ""),
                    fd.get("images_json", "[]"),
                    fd.get("likes", ""),
                    existing["id"],
                ),
            )
            conn.commit()
        conn.close()
        return False

    prefix = _normalize(fd.get("content", ""))[:36]
    if prefix:
        recent = cur.execute("SELECT content FROM feeds ORDER BY id DESC LIMIT 80").fetchall()
        for r in recent:
            if _normalize(r["content"])[:36] == prefix:
                conn.close()
                return False

    images_val = fd.get("images_json")
    if not images_val and isinstance(fd.get("images"), list):
        images_val = json.dumps(fd["images"], ensure_ascii=False)

    cur.execute(
        """
        INSERT INTO feeds (
            uid, platform, category, author, title, content, url,
            published_at, tags, cover_url, images_json, media_type, likes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            fd["uid"],
            fd.get("platform", "全网"),
            fd.get("category", "物料"),
            fd.get("author", ""),
            fd.get("title", ""),
            fd["content"],
            fd.get("url", ""),
            fd.get("published_at") or "",
            fd.get("tags", ""),
            fd.get("cover_url", ""),
            images_val or "[]",
            fd.get("media_type", "图文"),
            str(fd.get("likes", "")),
        ),
    )
    conn.commit()
    conn.close()
    return True


def _normalize(text: str) -> str:
    return re.sub(r"[\s#【】\[\]「」《》·\-—_,.，。!！?？:：'\"()（）]", "", text or "").lower()
