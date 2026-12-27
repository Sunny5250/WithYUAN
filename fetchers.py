"""Concurrent, fault-isolated multi-platform fetchers for WithYUAN.

Cloud-safe zero-login sources (GitHub Actions & local):
- 微博 · 新浪移动镜像
- 猫眼演出公开搜索接口 (real-time live shows, ticketing status, posters & cross-artist co-appearance merging)
- 网易云音乐公开接口 (recent single/album releases for all verified artists)
- Bing / Google 新闻聚合 RSS (targeted at 开票 / 周边预售 / 路演 / 演出 / 活动 with homonym noise filtering)
- 可选微博 Cookie 接口 (m.weibo.cn) & 自定义 RSS / RSSHub

Local-only on-demand source:
- 小红书 · 本机浏览器安全抓取 (xhs_browser.py, excluded from background polling & CI)
"""

from __future__ import annotations

import html
import http.client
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
from db import get_settings, list_feeds, make_uid, set_last_sync, upsert_batch
from media_extract import enrich_feed_images, sina_post_chunks
from public_channels import CHANNELS, CHANNEL_NAMES, channel_artists
from music_catalog import apple_works, cached_works, netease_works, release_feeds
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
    cookie = req_headers.pop("Cookie", None)
    sem = _host_semaphore(url)
    with sem:
        req = urllib.request.Request(url, headers=req_headers)
        if cookie:
            req.add_unredirected_header("Cookie", cookie)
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
        return ""
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo:
                dt = dt.astimezone()
            return dt.strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return ""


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
        today = datetime.now().date()
        return today - timedelta(days=days) <= dt.date() <= today + timedelta(days=1)
    except (TypeError, ValueError):
        return False


def fetch_sina_media(
    mirror_url: str,
    author_label: str,
    artist: dict | None,
    account_role: str = "官方",
    roster: list[dict] | None = None,
) -> list[dict]:
    """Fetch Weibo posts & images via Sina mobile mirror (zero login required)."""
    items: list[dict] = []
    page = _http_get(mirror_url, headers={"User-Agent": MOBILE_UA}, timeout=10)
    chunks = sina_post_chunks(page)
    if not chunks or "<title>手机新浪网</title>" in page:
        raise ValueError("Sina timeline unavailable")
    if artist is None and f"<title>{author_label}的微博_新浪新闻</title>" not in page:
        raise ValueError("Unexpected public channel identity")

    for chunk, detail_url in chunks:
        m_date = re.match(r"(202[5-9]-\d{2}-\d{2}\s+\d{2}:\d{2})", chunk)
        if not m_date:
            continue
        pub_time = m_date.group(1)
        imgs = _extract_images_from_html(chunk)
        post_url = detail_url or mirror_url
        post = re.search(r'<div class="post-text">(.*?)</div>', chunk, re.S)
        plain = _strip_tags(post[1] if post else chunk[m_date.end():])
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

        # Shared channels mention many artists and may have no relevant posts.
        # Only an artist's own account has an implicit artist attribution.
        credits = channel_artists(body, roster or []) if artist is None else roster
        group_name, artist_id, artist_name, matched_ids = match_artists(
            body if artist is None else f"{author_label} {body}",
            default_artist_id=artist["id"] if artist else "", artists=credits
        )
        if not artist_id:
            continue
        cat = classify_category(body if artist is None else f"{author_label} {body}")
        if artist is None and cat == "物料" and author_label in ("声生不息官微", "音乐缘计划", "湖南卫视你好星期六"):
            cat = "综艺"
        if account_role == "周边/IP" and cat == "物料":
            cat = "周边预售"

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


def _timeline(mirror_id, account, artist, roster, cookie):
    """Only a configured account ID can use the optional, first-party API."""
    label, role = account["name"], account.get("role", "本人")
    try:
        return fetch_sina_media(f"https://www.sina.cn/media/{mirror_id}", label, artist, role, roster), False
    except (ValueError, OSError, RuntimeError, http.client.HTTPException):
        if not cookie or not account.get("weibo_uid"):
            raise
    backup = fetch_weibo_api(account["weibo_uid"], label, artist, cookie, role, roster)
    if not backup:
        raise ValueError("Both Weibo timelines unavailable")
    return backup, True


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
    dates = list(re.finditer(r"(?<!\d)(20\d\d)[./-](\d{1,2})[./-](\d{1,2})(?!\d)", s))
    if not dates:
        return "", "", ""
    try:
        start = datetime(*map(int, dates[0].groups())).date()
        end = datetime(*map(int, dates[-1].groups())).date()
        if len(dates) == 1:
            # Never parse the month/day inside the start date as a second date.
            short = re.search(r"[/\-~至]\s*(\d{1,2})[./](\d{1,2})(?!\d)", s[dates[0].end():])
            if short:
                month, day = map(int, short.groups())
                end = start.replace(year=start.year + (month < start.month), month=month, day=day)
    except ValueError:
        return "", "", ""
    if end < start:
        return "", "", ""

    t_m = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", s)
    ev_time = f"{int(t_m.group(1)):02d}:{t_m.group(2)}" if t_m else ""
    return start.isoformat(), ev_time, end.isoformat() if end > start else ""


def _maoyan_status_info(ticket_status: int, event_date: str) -> tuple[str, str, int]:
    today = datetime.now().strftime("%Y-%m-%d")
    if event_date and event_date < today:
        return "已结束", "演出", 0
    if ticket_status == 1:
        return "即将开票", "演出", 2
    if ticket_status in (2, 3):
        return "售票中", "演出", 2
    if ticket_status in (4, 12):
        return "缺货登记", "演出", 1
    return "票务信息", "演出", 1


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
        if not isinstance(data.get("performanceVOList"), list):
            raise ValueError("Invalid Maoyan search response")
        return ent, data["performanceVOList"]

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

        if len(matched_ids) >= 3 and group_name == "0713" and artist_by_id[primary_id]["name"] not in name:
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
        sale_status, category, priority = _maoyan_status_info(t_status, end_date or event_date)
        # Search gives the performance date; the sale phase and present stock are independent.
        if sale_status == "售票中" and p.get("stockOut") is True:
            sale_status = "缺货登记" if p.get("stockOutRegister") in (1, "1") else "已售罄"
            priority = 1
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
    raw = _http_get(url, headers={"Referer": "https://music.163.com/"}, timeout=5)
    return release_feeds(artist, netease_works(artist, json.loads(raw)), recent_days)


def _music_fallback(roster: list[dict], report: dict, feeds: list[dict]) -> None:
    """Retry failed catalogs by verified Apple ID. Static works do not count as a live sync."""
    failed = [a for a in roster if report.get("ncm-" + a["id"], {}).get("ok") is False]
    if not failed:
        return
    cached = cached_works(failed)
    # Multi-ID lookups keep the call count below the provider's request limit.
    for i in range(0, len(failed), 4):
        batch = failed[i:i + 4]
        try:
            catalogs = apple_works(batch, _http_get)
        except (ValueError, KeyError, OSError, TypeError, AttributeError, RuntimeError, http.client.HTTPException):
            catalogs = {}
        for artist in batch:
            aid = artist["id"]
            primary = report["ncm-" + aid]
            primary["status"] = "cached" if cached.get(aid) else "unavailable"
            if not artist.get("apple_music_id"):
                continue
            secondary = report["apple-" + aid] = {"ok": False, "count": 0}
            if aid not in catalogs:
                continue
            try:
                items = release_feeds(artist, catalogs[aid])
            except (ValueError, KeyError, TypeError):
                continue
            secondary.update(ok=True, count=len(items))
            primary["status"] = "fallback"
            feeds.extend(items)


def _parse_rss_items(raw_xml: str, default_platform: str, source_url: str) -> list[dict]:
    entries_out: list[dict] = []
    root = ET.fromstring(raw_xml)
    if root.tag.split("}")[-1].lower() not in ("rss", "feed", "rdf"):
        raise ValueError("Expected an RSS or Atom feed")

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


def fetch_news_rss(artist: dict, roster: list[dict] | None = None, recent_days: int = 45,
                   *, report: dict | None = None) -> list[dict]:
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
                if report is not None:
                    report["status"] = "fallback"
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


def fetch_custom_rss(url: str, *, roster: list[dict] | None = None) -> list[dict]:
    """Read public subscriptions without sharing platform login credentials."""
    raw = _http_get(url, timeout=10)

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
    """Execute a concurrent, fault-isolated live sync across enabled sources and artists."""
    t0 = time.time()
    settings = get_settings()
    sources = settings.get("sources", {})
    roster = artists_mod.load_artists()
    # Keep the full registry for name matching, even for members without a personal source.
    enabled_roster = [a for a in artists_mod.tracked_artists(roster) if a.get("enabled", True)]

    collected_feeds: list[dict] = []
    collected_events: list[dict] = []
    source_report: dict[str, dict] = {}
    weibo_cookie = str(settings.get("weibo_cookie") or "").strip()

    tasks = []
    news_reports = {}

    with ThreadPoolExecutor(max_workers=8) as ex:
        # Interleave hosts so all workers don't wait behind the same per-host
        # semaphore. Each artist's accounts still run in registry order.
        if sources.get("maoyan", True) and enabled_roster:
            tasks.append(("maoyan", "maoyan", ex.submit(fetch_maoyan_shows, enabled_roster)))
        for ent in enabled_roster:
            if sources.get("weibo_sina", True):
                for acc in ent.get("accounts") or []:
                    if not acc.get("enabled", True) or acc.get("platform") != "微博":
                        continue
                    mid = str(acc.get("sina_media_id") or "").strip()
                    wuid = str(acc.get("weibo_uid") or "").strip()
                    if mid:
                        fut = ex.submit(_timeline, mid, acc, ent, roster, weibo_cookie)
                        tasks.append((acc["id"], "timeline", fut))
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

            if sources.get("netease", True) and ent.get("netease_artist_id"):
                tasks.append((f"ncm-{ent['id']}", "feed", ex.submit(fetch_netease_releases, ent)))
            if sources.get("news_rss", True) and ent.get("news_queries"):
                key = f"news-{ent['id']}"
                news_reports[key] = {}
                tasks.append((key, "feed", ex.submit(fetch_news_rss, ent, roster, report=news_reports[key])))

        # One public timeline per issuer, not one request per artist. Do not
        # send login cookies to any of these public channels.
        if sources.get("weibo_sina", True) and enabled_roster:
            for mid, (name, role) in CHANNELS.items():
                fut = ex.submit(fetch_sina_media, f"https://www.sina.cn/media/{mid}",
                                name, None, role, enabled_roster)
                tasks.append((f"channel-{mid}", "feed", fut))

        # Custom RSS / RSSHub URLs
        for idx, u in enumerate(settings.get("rsshub_urls") or []):
            tasks.append((f"custom-rss-{idx}", "feed", ex.submit(fetch_custom_rss, u, roster=roster)))

        for key, kind, fut in tasks:
            try:
                res = fut.result()
                if kind == "maoyan":
                    evs, fds = res
                    collected_events.extend(evs)
                    collected_feeds.extend(fds)
                    source_report[key] = {"ok": True, "events": len(evs), "count": len(fds)}
                else:
                    used_backup = False
                    if kind == "timeline":
                        res, used_backup = res
                    collected_feeds.extend(res)
                    source_report[key] = {"ok": True, "count": len(res), **news_reports.get(key, {})}
                    if used_backup:
                        source_report[key]["status"] = "fallback"
            except Exception as e:
                source_report[key] = {"ok": False, "count": 0, "status": "unavailable", "error": str(e)}

    _music_fallback(enabled_roster, source_report, collected_feeds)

    # Local-only on-demand Xiaohongshu browser sync (never in background loop or CI)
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

    thumbnails = {row["uid"] for row in list_feeds(limit=1200) if row.get("cover_url")}
    enrich_feed_images(collected_feeds, _http_get, MOBILE_UA, thumbnails)
    for fd in collected_feeds:
        if fd.get("platform") not in ("猫眼", "网易云", "Apple Music"):
            credits = roster
            if fd.get("platform") == "微博" and fd.get("author") in CHANNEL_NAMES:
                # The public-issuer pass has already resolved explicit credits.
                # Do not expand aliases or turn a mixed sales roundup into one date.
                credits = [entry for entry in enabled_roster if entry["id"] in fd["artists"]]
                if fd.get("account_role") == "票务" and re.search(
                    r"开票日历|开票汇总|开票合集|开票播报|抢票日历|抢票播报", fd["content"]
                ):
                    continue
            ev = extract_event_from_feed(fd, artists=credits)
            if ev:
                collected_events.append(ev)

    added = upsert_batch(collected_events, collected_feeds)
    ok_sources = sum(1 for v in source_report.values() if v.get("ok"))
    status = {
        "synced_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "duration_sec": round(time.time() - t0, 1),
        "fetched_total": len(collected_feeds),
        "new_feeds": added["feeds"],
        "new_events": added["events"],
        "sources_ok": ok_sources,
        "sources_total": len(source_report),
        "sources": source_report,
    }
    set_last_sync(status)
    return status
