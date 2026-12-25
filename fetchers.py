"""Concurrent, fault-isolated multi-platform fetchers for WithYUAN (0713 × 十个勤天).

Cloud-safe zero-login sources (GitHub Actions & local):
- 微博 · 新浪移动镜像 (32 live-verified official/personal/studio/merch accounts across all 18 entities)
- 猫眼演出公开搜索接口 (real-time live shows, ticketing status, posters & cross-artist co-appearance merging)
- 网易云音乐公开接口 (recent single/album releases for all verified artists)
- Bing / Google 新闻聚合 RSS (targeted at 开票 / 周边预售 / 路演 / 演出 / 活动 with homonym noise filtering)
- 可选微博 Cookie 接口 (m.weibo.cn) & 自定义 RSS / RSSHub

Local-only on-demand source:
- 小红书 · 本机浏览器安全抓取 (xhs_browser.py, excluded from background polling & CI)
"""

from __future__ import annotations

import html
import json
import re
import ssl
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

import artists as artists_mod
from db import get_settings, make_uid, set_last_sync, upsert_event, upsert_feed
from parser import (
    AMBIGUOUS_ALIASES,
    classify_category,
    compute_priority,
    detect_media_type,
    extract_event_from_feed,
    is_noise_for_artist,
    match_artists,
)

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
)

SSL_CTX = ssl.create_default_context()

IMG_SRC_RE = re.compile(
    r"""(?:src|data-src)=["']((?:https?:)?//[^"']+\.(?:jpg|jpeg|png|webp)[^"']*)["']""",
    re.I,
)

SINA_DETAIL_LINK_RE = re.compile(r"""href=["']((?:https?://www\.sina\.cn)?/news/detail/\d+\.html)["']""", re.I)

MAOYAN_MUSIC_CATEGORIES = {1, 3, 10}

_HOST_SEMAPHORES: dict[str, threading.Semaphore] = {}
_SEMA_LOCK = threading.Lock()


def _host_semaphore(url: str) -> threading.Semaphore:
    host = urllib.parse.urlparse(url).netloc.lower()
    if "163.com" in host:
        limit = 1
    elif any(k in host for k in ("sina", "maoyan", "weibo")):
        limit = 2
    else:
        limit = 3
    with _SEMA_LOCK:
        if host not in _HOST_SEMAPHORES:
            _HOST_SEMAPHORES[host] = threading.Semaphore(limit)
        return _HOST_SEMAPHORES[host]


def _http_get(url: str, headers: dict | None = None, timeout: int = 10) -> str:
    req_headers = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
    if headers:
        req_headers.update(headers)
    sem = _host_semaphore(url)
    with sem:
        req = urllib.request.Request(url, headers=req_headers)
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, errors="replace")


def _strip_tags(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def _extract_images_from_html(fragment: str) -> list[str]:
    imgs: list[str] = []
    for m in IMG_SRC_RE.finditer(fragment):
        u = html.unescape(m.group(1))
        if u.startswith("//"):
            u = "https:" + u
        low = u.lower()
        if any(skip in low for skip in ("avatar", "icon", "logo", "emoji", "face", "default_avatar", "h5_", "tvax", "tva1.", "tva2.", "tva3.", "tva4.", "crop.")):
            continue
        if u not in imgs:
            imgs.append(u)
    return imgs[:9]


def _parse_date(raw: str) -> str:
    if not raw:
        return datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        m = re.search(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?", raw)
        if m:
            return f"{m.group(1)} {m.group(2) or '00:00'}"
        return datetime.now().strftime("%Y-%m-%d %H:%M")


def _extract_tags(text: str) -> str:
    found = re.findall(r"#([^#\n]{2,18})#", text)
    clean: list[str] = []
    for t in found:
        t = t.replace("[超话]", "").strip()
        if t and t not in clean:
            clean.append(t)
    return ",".join(clean[:3])


def _is_within_days(pub_str: str, days: int) -> bool:
    try:
        dt = datetime.strptime(pub_str[:10], "%Y-%m-%d")
        return dt >= datetime.now() - timedelta(days=days)
    except Exception:
        return True


def fetch_sina_media(
    mirror_url: str,
    author_label: str,
    artist: dict,
    account_role: str = "官方",
    roster: list[dict] | None = None,
) -> list[dict]:
    """Fetch Weibo posts & images via Sina mobile mirror (zero login required)."""
    items: list[dict] = []
    page = _http_get(mirror_url, headers={"User-Agent": MOBILE_UA}, timeout=10)
    if "<title>手机新浪网</title>" in page:
        return []

    raw_chunks = re.split(r"(?=\b202[5-9]-\d{2}-\d{2}\s+\d{2}:\d{2}\b)", page)
    for chunk in raw_chunks[1:16]:
        m_date = re.match(r"(202[5-9]-\d{2}-\d{2}\s+\d{2}:\d{2})", chunk)
        if not m_date:
            continue
        pub_time = m_date.group(1)
        imgs = _extract_images_from_html(chunk)
        detail_m = SINA_DETAIL_LINK_RE.search(chunk)
        post_url = mirror_url
        if detail_m:
            href = detail_m.group(1)
            post_url = f"https://www.sina.cn{href}" if href.startswith("/") else href

        plain = _strip_tags(chunk[m_date.end():])
        body = re.sub(r"\s+", " ", plain).strip()
        body = re.sub(
            r"^来自\s*(?:[\u4e00-\u9fa5A-Za-z0-9_\-\s]{1,28}?(?:iPhone客户端|Android客户端|客户端|微博网页版|微博桌面|微博极速版|微博国际版|微博轻享版|iPhone(?:\s*\d+(?:\s*(?:Pro|Max|Plus|Mini|Air))*)?|Android|HarmonyOS|超话)|[^\s]+)\s*",
            "",
            body,
            flags=re.I,
        ).strip()
        body = re.sub(r"\s*\d+(?:\.\d+)?万?\s+\d+(?:\.\d+)?万?\s+\d+(?:\.\d+)?万?.*$", "", body).strip()
        if len(body) < 8:
            continue

        cat = classify_category(f"{author_label} {body}")
        if account_role == "周边/IP" and cat == "物料":
            cat = "周边预售"

        group_name, artist_id, artist_name, matched_ids = match_artists(
            f"{author_label} {body}", default_artist_id=artist["id"], artists=roster
        )
        priority = compute_priority(cat, body)
        media_type = detect_media_type(body)

        items.append(
            {
                "uid": make_uid("sina", author_label, pub_time, body[:24]),
                "platform": "微博",
                "category": cat,
                "author": author_label,
                "title": body[:48],
                "content": body[:380],
                "url": post_url,
                "published_at": pub_time,
                "tags": _extract_tags(body) or cat,
                "cover_url": imgs[0] if imgs else "",
                "images_json": json.dumps(imgs, ensure_ascii=False),
                "media_type": media_type,
                "likes": "",
                "group_name": group_name,
                "artist_id": artist_id,
                "artist_name": artist_name,
                "artists": matched_ids,
                "account_role": account_role,
                "priority": priority,
            }
        )
    return items


def fetch_weibo_api(
    weibo_uid: str,
    author_label: str,
    artist: dict,
    cookie: str,
    account_role: str = "本人",
    roster: list[dict] | None = None,
) -> list[dict]:
    """Fetch Weibo timeline via m.weibo.cn API when optional WEIBO_COOKIE is configured."""
    if not cookie or not weibo_uid:
        return []
    url = f"https://m.weibo.cn/api/container/getIndex?type=uid&value={weibo_uid}&containerid=107603{weibo_uid}"
    raw = _http_get(
        url,
        headers={
            "User-Agent": MOBILE_UA,
            "Referer": f"https://m.weibo.cn/u/{weibo_uid}",
            "Cookie": cookie,
            "X-Requested-With": "XMLHttpRequest",
        },
        timeout=10,
    )
    data = json.loads(raw)
    cards = (data.get("data") or {}).get("cards") or []
    items: list[dict] = []
    for card in cards[:12]:
        mblog = card.get("mblog")
        if not mblog:
            continue
        body = _strip_tags(mblog.get("text") or "")
        if len(body) < 8:
            continue
        pub = _parse_date(mblog.get("created_at") or "")
        mid = str(mblog.get("id") or mblog.get("mid") or "")
        pics = [(p.get("large") or {}).get("url") or p.get("url") for p in (mblog.get("pics") or []) if p.get("url")]
        cat = classify_category(f"{author_label} {body}")
        group_name, artist_id, artist_name, matched_ids = match_artists(
            f"{author_label} {body}", default_artist_id=artist["id"], artists=roster
        )
        items.append(
            {
                "uid": make_uid("wbapi", weibo_uid, mid or body[:24]),
                "platform": "微博",
                "category": cat,
                "author": author_label,
                "title": body[:48],
                "content": body[:380],
                "url": f"https://m.weibo.cn/detail/{mid}" if mid else f"https://weibo.com/u/{weibo_uid}",
                "published_at": pub,
                "tags": _extract_tags(body) or cat,
                "cover_url": pics[0] if pics else "",
                "images_json": json.dumps(pics[:9], ensure_ascii=False),
                "media_type": detect_media_type(body),
                "likes": str(mblog.get("attitudes_count") or ""),
                "group_name": group_name,
                "artist_id": artist_id,
                "artist_name": artist_name,
                "artists": matched_ids,
                "account_role": account_role,
                "priority": compute_priority(cat, body),
            }
        )
    return items


def _parse_maoyan_time_range(raw: str) -> tuple[str, str, str]:
    """Parse Maoyan showTimeRange like '2026.12.31 19:30 周四' or '2026.12.31 / 2027.01.01'."""
    s = raw or ""
    dates = re.findall(r"(202[5-9])[./\-](\d{1,2})[./\-](\d{1,2})", s)
    if not dates:
        return "", "", ""
    y1, m1, d1 = dates[0]
    start_date = f"{int(y1):04d}-{int(m1):02d}-{int(d1):02d}"
    end_date = ""
    if len(dates) >= 2:
        y2, m2, d2 = dates[-1]
        end_date = f"{int(y2):04d}-{int(m2):02d}-{int(d2):02d}"
    else:
        m_short = re.search(r"[/\-~至]\s*(\d{1,2})[./](\d{1,2})\b", s)
        if m_short:
            end_m, end_d = int(m_short.group(1)), int(m_short.group(2))
            end_y = int(y1) + (1 if end_m < int(m1) else 0)
            end_date = f"{end_y:04d}-{end_m:02d}-{end_d:02d}"

    t_m = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", s)
    ev_time = f"{int(t_m.group(1)):02d}:{t_m.group(2)}" if t_m else ""
    return start_date, ev_time, end_date


def _maoyan_status_info(ticket_status: int, event_date: str) -> tuple[str, str, int]:
    today = datetime.now().strftime("%Y-%m-%d")
    if event_date and event_date < today:
        return "已结束", "演出", 0
    if ticket_status == 1:
        return "即将开票", "开票", 2
    if ticket_status in (2, 3):
        return "售票中", "开票", 2
    if ticket_status in (4, 12):
        return "缺货登记", "演出", 1
    return "待开票", "演出", 1


def fetch_maoyan_shows(artists: list[dict]) -> tuple[list[dict], list[dict]]:
    """Query Maoyan live shows for all enabled artists and merge co-appearances by performanceId."""
    by_perf: dict[str, dict] = {}
    artist_by_id = {a["id"]: a for a in artists}

    def _query_one(ent: dict) -> tuple[dict, list[dict]]:
        kw = (ent.get("maoyan_keyword") or ent.get("name") or "").strip()
        if not kw:
            return ent, []
        enc = urllib.parse.quote(kw)
        url = (
            f"https://show.maoyan.com/maoyansh/myshow/ajax/search/0;st=0;p=1;s=8;k={enc};tft=0"
            "?sellChannel=13&cityId=1&lng=0&lat=0"
        )
        raw = _http_get(url, timeout=10)
        data = json.loads(raw).get("data") or {}
        return ent, list(data.get("performanceVOList") or [])

    enabled_artists = [a for a in artists if a.get("enabled", True) and (a.get("maoyan_keyword") or a.get("name"))]
    success_queries = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(_query_one, ent): ent for ent in enabled_artists}
        for fut in as_completed(futs):
            try:
                ent, shows = fut.result()
                success_queries += 1
            except Exception:
                continue
            for p in shows:
                perf_id = str(p.get("performanceId") or "").strip()
                name = str(p.get("name") or "").strip()
                if not perf_id or not name:
                    continue
                cat_id = p.get("categoryId")
                if cat_id not in MAOYAN_MUSIC_CATEGORIES and ent["name"] not in name:
                    continue
                if is_noise_for_artist(name, ent["id"]):
                    continue
                if perf_id not in by_perf:
                    by_perf[perf_id] = {"perf": p, "artist_ids": [ent["id"]]}
                elif ent["id"] not in by_perf[perf_id]["artist_ids"]:
                    by_perf[perf_id]["artist_ids"].append(ent["id"])

    if enabled_artists and success_queries == 0:
        raise RuntimeError("all Maoyan queries failed")

    events: list[dict] = []
    feeds: list[dict] = []
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    for perf_id, entry in by_perf.items():
        p = entry["perf"]
        matched_ids = sorted(
            entry["artist_ids"],
            key=lambda aid: (artist_by_id[aid].get("group", ""), int(artist_by_id[aid].get("sort_order", 999))),
        )
        name = str(p.get("name") or "").strip()
        primary_id = next((aid for aid in matched_ids if artist_by_id[aid]["name"] in name), matched_ids[0])
        groups = {artist_by_id[aid]["group"] for aid in matched_ids if aid in artist_by_id}
        if len(groups) > 1:
            group_name = "跨团"
        else:
            group_name = next(iter(groups)) if groups else "0713"

        if len(matched_ids) >= 3 and group_name == "十个勤天" and artist_by_id[primary_id]["name"] not in name:
            primary_id = "sgqt" if "sgqt" in artist_by_id else primary_id
            primary_name = "十个勤天"
        elif len(matched_ids) >= 3 and group_name == "0713" and artist_by_id[primary_id]["name"] not in name:
            primary_id = "0713" if "0713" in artist_by_id else primary_id
            primary_name = "0713 / 厚米团"
        else:
            primary_name = artist_by_id[primary_id]["name"]

        event_date, event_time, end_date = _parse_maoyan_time_range(str(p.get("showTimeRange") or ""))
        if not event_date:
            continue

        try:
            t_status = int(p.get("ticketStatus") or 0)
        except Exception:
            t_status = 0
        sale_status, category, priority = _maoyan_status_info(t_status, event_date)
        price_raw = str(p.get("priceRange") or "").strip()
        price_info = f"{price_raw} 元" if price_raw and "元" not in price_raw else price_raw
        detail_url = str(p.get("jumpDetailUrl") or p.get("shareLink") or f"https://show.maoyan.com/qqw#/detail/{perf_id}").strip()
        poster = str(p.get("posterUrl") or "").strip()
        city = str(p.get("cityName") or "").strip()
        venue = str(p.get("shopName") or "").strip()
        address = str(p.get("address") or "").strip()
        members_str = "、".join(artist_by_id[aid]["name"] for aid in matched_ids if aid in artist_by_id)
        desc = f"关联艺人：{members_str}｜时间：{p.get('showTimeRange', event_date)}｜状态：{sale_status}"
        if price_info:
            desc += f"｜票价：{price_info}"
        if address:
            desc += f"｜地址：{address}"

        events.append(
            {
                "uid": f"maoyan-{perf_id}",
                "title": name,
                "category": category,
                "event_date": event_date,
                "event_time": event_time,
                "end_date": end_date,
                "city": city,
                "venue": venue,
                "price_info": price_info,
                "ticket_url": detail_url,
                "action_url": detail_url,
                "sale_status": sale_status,
                "source_platform": "猫眼",
                "source_name": "猫眼演出",
                "source_url": detail_url,
                "description": desc[:280],
                "cover_url": poster,
                "media_type": "演出",
                "group_name": group_name,
                "artist_id": primary_id,
                "artist_name": primary_name,
                "artists": matched_ids,
                "priority": priority,
                "is_featured": 0,
                "is_manual": 0,
            }
        )

        feeds.append(
            {
                "uid": f"feed-maoyan-{perf_id}",
                "platform": "猫眼",
                "category": category,
                "author": "猫眼演出",
                "title": f"[{sale_status}] {name}",
                "content": desc[:380],
                "url": detail_url,
                "published_at": now_str,
                "tags": ",".join(t for t in [sale_status, city, "演出"] if t),
                "cover_url": poster,
                "images_json": json.dumps([poster] if poster else [], ensure_ascii=False),
                "media_type": "演出",
                "likes": "",
                "group_name": group_name,
                "artist_id": primary_id,
                "artist_name": primary_name,
                "artists": matched_ids,
                "account_role": "票务",
                "priority": priority,
            }
        )

    return events, feeds


def fetch_netease_releases(artist: dict, recent_days: int = 120) -> list[dict]:
    """Fetch recent NetEase Cloud Music singles/albums for a verified artist ID."""
    ncm_id = str(artist.get("netease_artist_id") or "").strip()
    if not ncm_id:
        return []
    url = f"https://music.163.com/api/artist/albums/{ncm_id}?limit=5"
    time.sleep(0.35)
    raw = _http_get(url, headers={"Referer": "https://music.163.com/"}, timeout=10)
    data = json.loads(raw)
    if data.get("code") not in (200, None):
        raise RuntimeError(f"NetEase API error code {data.get('code')}")
    albums = data.get("hotAlbums") or []
    cutoff = datetime.now() - timedelta(days=recent_days)
    items: list[dict] = []

    for alb in albums:
        pub_ms = alb.get("publishTime") or 0
        if not pub_ms:
            continue
        dt = datetime.fromtimestamp(pub_ms / 1000.0)
        if dt < cutoff:
            continue
        alb_id = str(alb.get("id") or "")
        name = str(alb.get("name") or "").strip()
        if not name:
            continue
        alb_type = "新专辑" if str(alb.get("type", "")).lower() == "album" else "新单曲"
        cover = str(alb.get("picUrl") or "").strip()
        pub_str = dt.strftime("%Y-%m-%d 00:00")
        title = f"{artist['name']}{alb_type}《{name}》上线"
        content = f"{artist['name']}全新音乐作品《{name}》（{alb.get('type') or '单曲'}）于 {dt.strftime('%Y-%m-%d')} 在网易云音乐上线。"
        items.append(
            {
                "uid": make_uid("ncm", ncm_id, alb_id or name),
                "platform": "网易云",
                "category": "音乐",
                "author": f"{artist['name']} · 网易云音乐",
                "title": title,
                "content": content,
                "url": f"https://music.163.com/#/album?id={alb_id}" if alb_id else f"https://music.163.com/#/artist?id={ncm_id}",
                "published_at": pub_str,
                "tags": f"音乐,{alb_type}",
                "cover_url": cover,
                "images_json": json.dumps([cover] if cover else [], ensure_ascii=False),
                "media_type": "音源",
                "likes": "",
                "group_name": artist["group"],
                "artist_id": artist["id"],
                "artist_name": artist["name"],
                "artists": [artist["id"]],
                "account_role": "音乐",
                "priority": 1 if (datetime.now() - dt).days <= 14 else 0,
            }
        )
    return items


def _parse_rss_items(raw_xml: str, default_platform: str, source_url: str) -> list[dict]:
    entries_out: list[dict] = []
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError:
        return []

    entries = root.findall(".//item")
    is_atom = False
    if not entries:
        entries = [el for el in root.iter() if el.tag.endswith("entry")]
        is_atom = True

    for entry in entries[:15]:
        raw_desc = ""
        if is_atom:
            title, link, pub, author = "", "", "", default_platform
            for child in entry:
                tag = child.tag.split("}")[-1]
                if tag == "title" and child.text:
                    title = _strip_tags(child.text)
                elif tag in ("summary", "content") and child.text:
                    raw_desc = child.text
                elif tag == "link" and child.attrib.get("href"):
                    link = child.attrib["href"]
                elif tag in ("updated", "published") and child.text:
                    pub = _parse_date(child.text)
                elif tag == "author":
                    for a in child:
                        if a.tag.endswith("name") and a.text:
                            author = _strip_tags(a.text)
        else:
            title = _strip_tags(entry.findtext("title") or "")
            raw_desc = entry.findtext("description") or ""
            link = (entry.findtext("link") or "").strip()
            pub = _parse_date(entry.findtext("pubDate") or "")
            source_el = None
            for child in entry:
                if child.tag.lower().endswith("source") and child.text:
                    source_el = _strip_tags(child.text)
                    break
            author = source_el or _strip_tags(entry.findtext("author") or default_platform)

        imgs = _extract_images_from_html(raw_desc)
        desc = _strip_tags(raw_desc)
        content = desc if len(desc) > len(title) else title
        if not content:
            continue
        safe_link = link if (link.startswith("https://") or link.startswith("http://")) else source_url
        entries_out.append(
            {
                "title": title[:88],
                "content": content[:400],
                "url": safe_link,
                "published_at": pub,
                "author": author or default_platform,
                "imgs": imgs,
            }
        )
    return entries_out


def fetch_news_rss(artist: dict, roster: list[dict] | None = None, recent_days: int = 45) -> list[dict]:
    """Fetch targeted Google News RSS (primary) with Bing News simple fallback for an artist."""
    queries = list(artist.get("news_queries") or [])
    if not queries:
        return []
    aliases = [artist["name"]] + [
        a for a in (artist.get("aliases") or []) if len(a) >= 2 and a not in AMBIGUOUS_ALIASES
    ]
    results: list[dict] = []
    seen_titles: set[str] = set()
    ok_calls = 0

    for q in queries[:2]:
        g_url = f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
        parsed: list[dict] = []
        try:
            raw = _http_get(g_url, timeout=9)
            parsed = _parse_rss_items(raw, "新闻", g_url)
            ok_calls += 1
        except Exception:
            # Fallback to Bing News with clean space-separated keywords (Bing CN rejects OR)
            simple_q = re.sub(r"\bOR\b", " ", q).strip()
            simple_terms = simple_q.split()[:3]
            b_url = f"https://www.bing.com/news/search?q={urllib.parse.quote(' '.join(simple_terms))}&format=rss"
            try:
                raw = _http_get(b_url, timeout=9)
                parsed = _parse_rss_items(raw, "新闻", b_url)
                ok_calls += 1
            except Exception:
                continue

        for item in parsed[:8]:
            combined = f"{item['title']} {item['content']}"
            if not _is_within_days(item["published_at"], recent_days):
                continue
            if is_noise_for_artist(combined, artist["id"]):
                continue
            if not any(al in combined for al in aliases):
                continue
            norm_t = item["title"][:28]
            if norm_t in seen_titles:
                continue
            seen_titles.add(norm_t)

            cat = classify_category(combined)
            group_name, artist_id, artist_name, matched_ids = match_artists(
                combined, default_artist_id=artist["id"], artists=roster
            )
            if not artist_id:
                continue
            priority = compute_priority(cat, combined)
            results.append(
                {
                    "uid": make_uid("news", artist["id"], item["title"][:32], item["published_at"][:10]),
                    "platform": "新闻",
                    "category": cat,
                    "author": item["author"] or "全网资讯",
                    "title": item["title"],
                    "content": item["content"],
                    "url": item["url"],
                    "published_at": item["published_at"],
                    "tags": _extract_tags(combined) or cat,
                    "cover_url": item["imgs"][0] if item["imgs"] else "",
                    "images_json": json.dumps(item["imgs"], ensure_ascii=False),
                    "media_type": detect_media_type(combined),
                    "likes": "",
                    "group_name": group_name,
                    "artist_id": artist_id,
                    "artist_name": artist_name,
                    "artists": matched_ids,
                    "account_role": "媒体",
                    "priority": priority,
                }
            )

    if ok_calls == 0:
        raise RuntimeError(f"all news queries failed for {artist['id']}")
    return results


def fetch_custom_rss(url: str, cookie: str = "", roster: list[dict] | None = None) -> list[dict]:
    headers = {"User-Agent": UA}
    if cookie:
        headers["Cookie"] = cookie
    raw = _http_get(url, headers=headers, timeout=10)

    lower_url = url.lower()
    if "xiaohongshu" in lower_url or "xhs" in lower_url:
        default_platform = "小红书"
    elif "weibo" in lower_url or "sina" in lower_url:
        default_platform = "微博"
    elif "damai" in lower_url or "maoyan" in lower_url:
        default_platform = "票务"
    else:
        default_platform = "新闻"

    items: list[dict] = []
    for entry in _parse_rss_items(raw, default_platform, url):
        combined = f"{entry['title']} {entry['content']}"
        cat = classify_category(combined)
        group_name, artist_id, artist_name, matched_ids = match_artists(combined, artists=roster)
        if not artist_id or not matched_ids:
            continue
        items.append(
            {
                "uid": make_uid("rss", default_platform, entry["title"][:32], entry["published_at"][:10]),
                "platform": default_platform,
                "category": cat,
                "author": entry["author"],
                "title": entry["title"],
                "content": entry["content"],
                "url": entry["url"],
                "published_at": entry["published_at"],
                "tags": _extract_tags(combined) or cat,
                "cover_url": entry["imgs"][0] if entry["imgs"] else "",
                "images_json": json.dumps(entry["imgs"], ensure_ascii=False),
                "media_type": detect_media_type(combined),
                "likes": "",
                "group_name": group_name,
                "artist_id": artist_id,
                "artist_name": artist_name,
                "artists": matched_ids,
                "account_role": "订阅源",
                "priority": compute_priority(cat, combined),
            }
        )
    return items


def run_sync(include_xhs: bool = False) -> dict:
    """Execute a concurrent, fault-isolated live sync across enabled sources and 18 entities."""
    t0 = time.time()
    settings = get_settings()
    sources = settings.get("sources", {})
    roster = artists_mod.load_artists()
    enabled_roster = [a for a in roster if a.get("enabled", True)]

    collected_feeds: list[dict] = []
    collected_events: list[dict] = []
    source_report: dict[str, dict] = {}
    weibo_cookie = str(settings.get("weibo_cookie") or "").strip()

    tasks = []

    with ThreadPoolExecutor(max_workers=8) as ex:
        # 1. Weibo via Sina mobile mirror (and optional m.weibo.cn Cookie API)
        if sources.get("weibo_sina", True):
            for ent in enabled_roster:
                for acc in ent.get("accounts") or []:
                    if not acc.get("enabled", True) or acc.get("platform") != "微博":
                        continue
                    mid = str(acc.get("sina_media_id") or "").strip()
                    wuid = str(acc.get("weibo_uid") or "").strip()
                    if mid:
                        url = f"https://www.sina.cn/media/{mid}"
                        fut = ex.submit(
                            fetch_sina_media,
                            url,
                            acc["name"],
                            ent,
                            acc.get("role", "官方"),
                            roster,
                        )
                        tasks.append((acc["id"], "feed", fut))
                    elif wuid and weibo_cookie:
                        fut = ex.submit(
                            fetch_weibo_api,
                            wuid,
                            acc["name"],
                            ent,
                            weibo_cookie,
                            acc.get("role", "本人"),
                            roster,
                        )
                        tasks.append((acc["id"], "feed", fut))

        # 2. Maoyan live shows (runs its own bounded pool internally)
        if sources.get("maoyan", True) and enabled_roster:
            tasks.append(("maoyan", "maoyan", ex.submit(fetch_maoyan_shows, enabled_roster)))

        # 3. NetEase Cloud Music recent releases
        if sources.get("netease", True):
            for ent in enabled_roster:
                if ent.get("netease_artist_id"):
                    tasks.append((f"ncm-{ent['id']}", "feed", ex.submit(fetch_netease_releases, ent)))

        # 4. News RSS (targeted at 开票 / 周边预售 / 路演 / 活动)
        if sources.get("news_rss", True):
            for ent in enabled_roster:
                if ent.get("news_queries"):
                    tasks.append((f"news-{ent['id']}", "feed", ex.submit(fetch_news_rss, ent, roster)))

        # 5. Custom RSS / RSSHub URLs
        for idx, u in enumerate(settings.get("rsshub_urls") or []):
            cookie = settings.get("xhs_cookie", "") if ("xiaohongshu" in u.lower() or "xhs" in u.lower()) else weibo_cookie
            tasks.append((f"custom-rss-{idx}", "feed", ex.submit(fetch_custom_rss, u, cookie, roster)))

        for key, kind, fut in tasks:
            try:
                res = fut.result()
                if kind == "maoyan":
                    evs, fds = res
                    collected_events.extend(evs)
                    collected_feeds.extend(fds)
                    source_report[key] = {"ok": True, "events": len(evs), "count": len(fds)}
                else:
                    collected_feeds.extend(res)
                    source_report[key] = {"ok": True, "count": len(res)}
            except Exception as e:
                source_report[key] = {"ok": False, "count": 0, "error": str(e)}

    # 6. Local-only on-demand Xiaohongshu browser sync (never in background loop or CI)
    if include_xhs and sources.get("xhs_browser", True):
        try:
            from xhs_browser import fetch_xhs_via_browser

            selected_ids = settings.get("xhs_selected_artists")
            max_pages = int(settings.get("xhs_max_pages", 12))
            xhs_items, xhs_err = fetch_xhs_via_browser(roster, selected_ids=selected_ids, max_pages=max_pages)
            collected_feeds.extend(xhs_items)
            source_report["xhs_browser"] = {
                "ok": not bool(xhs_err),
                "count": len(xhs_items),
                "error": xhs_err,
            }
        except Exception as e:
            source_report["xhs_browser"] = {"ok": False, "count": 0, "error": str(e)}

    new_feeds = 0
    new_events = 0

    for ev in collected_events:
        if upsert_event(ev):
            new_events += 1

    for fd in collected_feeds:
        if upsert_feed(fd):
            new_feeds += 1
        if fd.get("platform") != "猫眼":
            ev = extract_event_from_feed(fd, artists=roster)
            if ev and upsert_event(ev):
                new_events += 1

    ok_sources = sum(1 for v in source_report.values() if v.get("ok"))
    status = {
        "synced_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "duration_sec": round(time.time() - t0, 1),
        "fetched_total": len(collected_feeds),
        "new_feeds": new_feeds,
        "new_events": new_events,
        "sources_ok": ok_sources,
        "sources_total": len(source_report),
        "sources": source_report,
    }
    set_last_sync(status)
    return status
