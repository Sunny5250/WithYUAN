"""Real-time multi-platform fetchers for Zhang Yuan (张远) updates.

Built-in sources:
- 微博 · 张远工作室 (Sina mobile mirror, with image extraction)
- 微博 · 呆呆鸟的朋友们 (Sina mobile mirror, IP & merch updates)
- 微博 · 元宝信箱 (Sina mobile mirror, fan & activity hub)
- 小红书 · 本机浏览器自动抓取 (via Playwright persistent Chrome profile)
- 自定义订阅源 (RSS / Atom / RSSHub)
"""

from __future__ import annotations

import html
import json
import re
import ssl
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

from db import get_settings, make_uid, set_last_sync, upsert_event, upsert_feed
from parser import classify_category, detect_media_type, extract_event_from_feed
from xhs_browser import fetch_xhs_via_browser

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
)

SSL_CTX = ssl.create_default_context()

VERIFIED_SINA_SOURCES = {
    "weibo_studio": {
        "url": "https://www.sina.cn/media/6297785592",
        "author": "张远工作室",
        "platform": "微博",
    },
    "weibo_daidai": {
        "url": "https://www.sina.cn/media/8212512536",
        "author": "呆呆鸟的朋友们",
        "platform": "微博",
    },
    "weibo_fans": {
        "url": "https://www.sina.cn/media/6997623266",
        "author": "元宝信箱",
        "platform": "微博",
    },
}

IMG_SRC_RE = re.compile(
    r"""(?:src|data-src)=["']((?:https?:)?//[^"']+\.(?:jpg|jpeg|png|webp)[^"']*)["']""",
    re.I,
)


def _http_get(url: str, headers: dict | None = None, timeout: int = 12) -> str:
    req_headers = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
    if headers:
        req_headers.update(headers)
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
        if any(skip in low for skip in ("avatar", "icon", "logo", "emoji", "face", "default_avatar", "h5_")):
            continue
        if u not in imgs:
            imgs.append(u)
    return imgs[:9]


def _parse_date(raw: str) -> str:
    if not raw:
        return datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        dt = parsedate_to_datetime(raw)
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        m = re.search(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?", raw)
        if m:
            return f"{m.group(1)} {m.group(2) or '00:00'}"
        return datetime.now().strftime("%Y-%m-%d %H:%M")


def _extract_tags(text: str) -> str:
    found = re.findall(r"#([^#\n]{2,16})#", text)
    clean = []
    for t in found:
        t = t.replace("[超话]", "").strip()
        if t and t != "张远" and t not in clean:
            clean.append(t)
    return ",".join(clean[:3])


def fetch_sina_media(mirror_url: str, author_label: str, platform: str = "微博") -> list[dict]:
    """Fetch official Weibo posts & images via Sina mobile mirror (zero login required)."""
    items: list[dict] = []
    page = _http_get(mirror_url, headers={"User-Agent": MOBILE_UA}, timeout=12)

    # Split HTML around timestamp markers so we retain <img> tags for each post
    raw_chunks = re.split(r"(?=\b202[5-9]-\d{2}-\d{2}\s+\d{2}:\d{2}\b)", page)
    for chunk in raw_chunks[1:22]:
        m_date = re.match(r"(202[5-9]-\d{2}-\d{2}\s+\d{2}:\d{2})", chunk)
        if not m_date:
            continue
        pub_time = m_date.group(1)
        imgs = _extract_images_from_html(chunk)
        plain = _strip_tags(chunk[m_date.end():])
        body = re.sub(r"\s+", " ", plain).strip()
        body = re.sub(r"^来自[^\s]+\s*", "", body).strip()
        body = re.sub(r"\s*\d+\s+\d+\s+\d+.*$", "", body).strip()
        if len(body) < 10:
            continue

        cat = classify_category(f"{author_label} {body}")
        if author_label == "呆呆鸟的朋友们" and cat == "物料":
            cat = "周边"
        media_type = detect_media_type(body)

        items.append(
            {
                "uid": make_uid("sina", author_label, pub_time, body[:24]),
                "platform": platform,
                "category": cat,
                "author": author_label,
                "title": body[:44],
                "content": body[:380],
                "url": mirror_url,
                "published_at": pub_time,
                "tags": _extract_tags(body) or cat,
                "cover_url": imgs[0] if imgs else "",
                "images_json": json.dumps(imgs, ensure_ascii=False),
                "media_type": media_type,
                "likes": "",
            }
        )
    return items


def fetch_custom_rss(url: str, cookie: str = "") -> list[dict]:
    items: list[dict] = []
    headers = {"User-Agent": UA}
    if cookie:
        headers["Cookie"] = cookie
    raw = _http_get(url, headers=headers, timeout=12)

    lower_url = url.lower()
    if "xiaohongshu" in lower_url or "xhs" in lower_url:
        default_platform = "小红书"
    elif "weibo" in lower_url or "sina" in lower_url:
        default_platform = "微博"
    elif "damai" in lower_url or "maoyan" in lower_url:
        default_platform = "票务"
    else:
        default_platform = "全网"

    try:
        root = ET.fromstring(raw)
        entries = root.findall(".//item")
        is_atom = False
        if not entries:
            entries = [el for el in root.iter() if el.tag.endswith("entry")]
            is_atom = True

        for entry in entries[:20]:
            raw_desc = ""
            if is_atom:
                title = ""
                link = ""
                pub = ""
                author = default_platform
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
                author = _strip_tags(entry.findtext("author") or default_platform)

            imgs = _extract_images_from_html(raw_desc)
            desc = _strip_tags(raw_desc)
            content = desc if len(desc) > len(title) else title
            if not content:
                continue
            combined = f"{title} {content}"
            cat = classify_category(combined)
            items.append(
                {
                    "uid": make_uid("feed", default_platform, title[:32], pub[:10]),
                    "platform": default_platform,
                    "category": cat,
                    "author": author or default_platform,
                    "title": title[:80],
                    "content": content[:400],
                    "url": link or url,
                    "published_at": pub,
                    "tags": _extract_tags(combined) or cat,
                    "cover_url": imgs[0] if imgs else "",
                    "images_json": json.dumps(imgs, ensure_ascii=False),
                    "media_type": detect_media_type(combined),
                    "likes": "",
                }
            )
    except ET.ParseError:
        pass

    return items


def run_sync() -> dict:
    """Execute a full live sync across all enabled sources."""
    settings = get_settings()
    sources = settings.get("sources", {})
    collected: list[dict] = []
    source_report: dict[str, dict] = {}

    for key, cfg in VERIFIED_SINA_SOURCES.items():
        if sources.get(key, True):
            try:
                res = fetch_sina_media(cfg["url"], cfg["author"], cfg["platform"])
                collected.extend(res)
                source_report[key] = {"ok": True, "count": len(res)}
            except Exception as e:
                source_report[key] = {"ok": False, "error": str(e)}

    if sources.get("xhs_browser", True):
        kws = settings.get("xhs_keywords") or ["张远 行程", "张远 演唱会", "张远 路透", "张远 物料", "张远 呆呆鸟 周边"]
        xhs_items, xhs_err = fetch_xhs_via_browser(kws)
        collected.extend(xhs_items)
        source_report["xhs_browser"] = {
            "ok": not bool(xhs_err),
            "count": len(xhs_items),
            "error": xhs_err,
        }

    custom_urls = settings.get("rsshub_urls", [])
    if custom_urls:
        custom_count = 0
        for u in custom_urls:
            try:
                cookie = settings.get("xhs_cookie", "") if ("xiaohongshu" in u.lower() or "xhs" in u.lower()) else settings.get("weibo_cookie", "")
                res = fetch_custom_rss(u, cookie=cookie)
                collected.extend(res)
                custom_count += len(res)
            except Exception:
                continue
        source_report["custom_feeds"] = {"ok": True, "count": custom_count}

    new_feeds = 0
    new_events = 0
    for fd in collected:
        if upsert_feed(fd):
            new_feeds += 1
        ev = extract_event_from_feed(fd)
        if ev and upsert_event(ev):
            new_events += 1

    status = {
        "synced_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "fetched_total": len(collected),
        "new_feeds": new_feeds,
        "new_events": new_events,
        "sources": source_report,
    }
    set_last_sync(status)
    return status
