"""Local browser automation for Xiaohongshu (小红书) via Playwright.

Uses a persistent browser profile under data/browser_profile so the user only
scans the QR code once, after which scheduled & manual refreshes run headless.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

from db import DATA_DIR, make_uid
from parser import classify_category

PROFILE_DIR = DATA_DIR / "browser_profile"
XHS_HOST = "www." + "xiaohongshu" + ".com"


def playwright_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


def has_login_profile() -> bool:
    return (PROFILE_DIR / "Default" / "Cookies").exists() or (PROFILE_DIR / "Cookies").exists()


def _launch_context(p, headless: bool):
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    # Prefer system Google Chrome so user does not need a separate browser download
    for channel in ("chrome", "msedge", None):
        try:
            kwargs = {
                "user_data_dir": str(PROFILE_DIR),
                "headless": headless,
                "viewport": {"width": 1280, "height": 860},
                "locale": "zh-CN",
                "args": ["--disable-blink-features=AutomationControlled"],
            }
            if channel:
                kwargs["channel"] = channel
            return p.chromium.launch_persistent_context(**kwargs)
        except Exception:
            continue
    raise RuntimeError("未找到可用的 Chrome / Chromium 浏览器")


def interactive_login() -> dict:
    """Open a visible browser window so the user can scan QR to log in to Xiaohongshu."""
    if not playwright_available():
        return {
            "ok": False,
            "error": "尚未安装 Playwright，请双击目录中的 setup_browser.command 一键安装。",
        }

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        ctx = _launch_context(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(f"https://{XHS_HOST}/explore", wait_until="domcontentloaded", timeout=30000)
        # Wait up to 3 minutes for user to finish QR login and close or leave logged in
        deadline = time.time() + 180
        logged_in = False
        while time.time() < deadline:
            if page.is_closed():
                break
            try:
                cookies = ctx.cookies()
                if any(c.get("name") == "web_session" and c.get("value") for c in cookies):
                    logged_in = True
                    time.sleep(2)
                    break
            except Exception:
                break
            time.sleep(1.5)
        try:
            ctx.close()
        except Exception:
            pass
    return {"ok": True, "logged_in": logged_in}


def fetch_xhs_via_browser(keywords: list[str], max_per_keyword: int = 8) -> tuple[list[dict], str]:
    """Scrape latest Xiaohongshu notes with cover images using the local persistent browser."""
    if not playwright_available():
        return [], "未安装 Playwright（双击 setup_browser.command 即可开启小红书自动抓取）"
    if not has_login_profile():
        return [], "小红书尚未登录（请在数据源设置中点击「登录小红书」）"

    from playwright.sync_api import sync_playwright

    results: list[dict] = []
    seen_ids: set[str] = set()

    try:
        with sync_playwright() as p:
            ctx = _launch_context(p, headless=True)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()

            for kw in keywords[:6]:
                q = urllib.parse.quote(kw)
                search_url = f"https://{XHS_HOST}/search_result?keyword={q}&source=web_search_result_notes"
                try:
                    page.goto(search_url, wait_until="domcontentloaded", timeout=20000)
                    page.wait_for_timeout(2600)
                    # Extract structured note cards directly from rendered DOM
                    cards = page.evaluate(
                        """() => {
                            const items = [];
                            const sections = document.querySelectorAll('section.note-item, [class*="note-item"]');
                            for (const el of sections) {
                                const a = el.querySelector('a[href*="/explore/"], a[href*="/search_result/"], a.cover');
                                const img = el.querySelector('img');
                                const titleEl = el.querySelector('.title, a.title, [class*="title"]');
                                const authorEl = el.querySelector('.name, .author-wrapper .name, [class*="author"] span');
                                const likeEl = el.querySelector('.like-wrapper .count, [class*="count"]');
                                const isVideo = Boolean(el.querySelector('.play-icon, [class*="play-icon"], svg[class*="play"]'));
                                const title = (titleEl ? titleEl.innerText : '').trim();
                                const href = a ? a.getAttribute('href') : '';
                                const cover = img ? (img.getAttribute('src') || img.getAttribute('data-src') || '') : '';
                                if (!title && !cover) continue;
                                items.push({
                                    title,
                                    href,
                                    cover,
                                    author: authorEl ? authorEl.innerText.trim() : '小红书用户',
                                    likes: likeEl ? likeEl.innerText.trim() : '',
                                    media_type: isVideo ? '视频' : '图文',
                                });
                            }
                            return items;
                        }"""
                    )
                    for c in cards[:max_per_keyword]:
                        title = (c.get("title") or "").strip()
                        if not title:
                            continue
                        if "张远" not in title and "远行" not in title and "呆呆鸟" not in title and "白日梦" not in title:
                            if "张远" not in kw:
                                continue
                        href = c.get("href") or ""
                        full_url = f"https://{XHS_HOST}{href}" if href.startswith("/") else (href or search_url)
                        note_key = href.split("?")[0] or title
                        if note_key in seen_ids:
                            continue
                        seen_ids.add(note_key)

                        cover = c.get("cover") or ""
                        if cover.startswith("//"):
                            cover = "https:" + cover
                        images = [cover] if cover else []
                        cat = classify_category(f"{kw} {title}")

                        results.append(
                            {
                                "uid": make_uid("xhsb", note_key),
                                "platform": "小红书",
                                "category": cat,
                                "author": c.get("author") or "小红书用户",
                                "title": title[:60],
                                "content": title,
                                "url": full_url,
                                "published_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                                "tags": f"{cat},{kw.replace('张远 ', '').strip()}",
                                "cover_url": cover,
                                "images_json": json.dumps(images, ensure_ascii=False),
                                "media_type": c.get("media_type") or "图文",
                                "likes": c.get("likes") or "",
                            }
                        )
                except Exception:
                    continue

            ctx.close()
    except Exception as e:
        return results, str(e)

    return results, ""


if __name__ == "__main__":
    if "--login" in sys.argv:
        print(json.dumps(interactive_login(), ensure_ascii=False))
    elif "--test" in sys.argv:
        items, err = fetch_xhs_via_browser(["张远 行程", "张远 演唱会"])
        print(json.dumps({"count": len(items), "error": err}, ensure_ascii=False))
