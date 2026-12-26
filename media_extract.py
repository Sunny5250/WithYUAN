"""Associate each public Sina post with its own detail link."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor

_STAMP = re.compile(r"\b202[5-9]-\d{2}-\d{2}\s+\d{2}:\d{2}\b")
_POST = re.compile(
    r"(?P<link><a\b[^>]*>\s*)?<article\b[^>]*>(?P<content>.*?)</article\s*>",
    re.I | re.S,
)
_DETAIL = re.compile(r"""\bhref\s*=\s*["'](?:https?://www\.sina\.cn)?(/news/detail/\d+\.html)["']""", re.I)


def sina_post_chunks(page: str) -> list[tuple[str, str]]:
    """Return date-first fragments for the existing text/UID parser.

    The public timeline places the anchor *before* its article's timestamp.
    Splitting the page at timestamps would attach the next article's URL or
    avatar and could split the body when someone quotes a date and time.
    """
    rows = []
    for post in _POST.finditer(page):
        content = post["content"]
        stamp = _STAMP.search(content)
        if not stamp:
            continue
        link = _DETAIL.search(post["link"] or "") or _DETAIL.search(content)
        url = "https://www.sina.cn" + link[1] if link else ""
        rows.append((content[stamp.start():], url))
        if len(rows) == 15:
            break
    if not rows:
        # Timestamp-only variant without article markup. Use the account page
        # rather than guessing who owns a link between two timestamps.
        for chunk in re.split(r"(?=" + _STAMP.pattern + ")", page, maxsplit=16)[1:16]:
            rows.append((chunk, ""))
    return rows


_BODY = re.compile(r"""<article\s+class=["']article-content["'][^>]*>(.*?)</article\s*>""", re.I | re.S)
_TIME = re.compile(r"""<meta\s+property=["']time["']\s+content=["']([^"']+)["']""", re.I)
_PHOTO = re.compile(
    r"""<img\b[^>]*?\bsrc=["'](?:https?:)?//(wx\d+\.sinaimg\.cn/[a-z0-9]+/[a-z0-9_-]+\.(?:jpe?g|png|webp))["']""",
    re.I,
)


def _article_photos(page: str, published_at: str) -> list[str]:
    """Only permanent article images, not profile pictures or recommendations."""
    stamp = _TIME.search(page)
    body = _BODY.search(page)
    if not (body and stamp and stamp[1] == published_at):
        return []
    return list(dict.fromkeys("https://" + path for path in _PHOTO.findall(body[1])))[:9]


def enrich_feed_images(feeds: list[dict], get, user_agent: str, known_images=()) -> None:
    """Look up a bounded number of public HTML pages, never fetch the media."""
    candidates = {}
    for feed in sorted(feeds, key=lambda f: f.get("published_at") or "", reverse=True):
        url = feed.get("url") or ""
        if (feed.get("platform") != "微博" or feed.get("cover_url") or feed.get("uid") in known_images
                or not re.fullmatch(r"https://www\.sina\.cn/news/detail/\d+\.html", url)):
            continue
        candidates.setdefault(url, feed)
        if len(candidates) == 8:
            break

    def collect(feed):
        try:
            page = get(feed["url"], headers={"User-Agent": user_agent}, timeout=3)
            images = _article_photos(page, feed.get("published_at", ""))
        except Exception:
            return  # A missing gallery must not invalidate the original post.
        if images:
            feed["images_json"] = json.dumps(images)
            feed["cover_url"] = images[0]

    if candidates:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(collect, candidates.values()))
