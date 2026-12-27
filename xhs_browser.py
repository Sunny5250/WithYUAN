"""Safe, on-demand local browser automation for Xiaohongshu (小红书) via Playwright.

Designed to protect the user's personal logged-in XHS account:
- Excluded from background polling & CI; runs only on explicit user action or publish.
- Defaults to 2 groups (0713, 十个勤天) + starred members (张远, 苏醒, 陆虎).
- Hard-capped at <= 12 search/profile pages per run, card-only (no bulk detail-page opens),
  with randomized jitter delays between requests.
"""

from __future__ import annotations

import json
import random
import sys
import time
import urllib.parse
from datetime import datetime

import artists as artists_mod
from db import DATA_DIR, make_uid
from parser import classify_category, compute_priority, is_noise_for_artist, match_artists

PROFILE_DIR = DATA_DIR / "browser_profile"
XHS_HOST = "www." + "xiaohongshu" + ".com"
DEFAULT_XHS_ARTISTS = ["0713", "sgqt", "zhangyuan", "suxing", "luhu"]
HARD_MAX_PAGES = 12


def playwright_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


def has_login_profile() -> bool:
    return (PROFILE_DIR / "Default" / "Cookies").exists() or (PROFILE_DIR / "Cookies").exists()


def build_xhs_targets(
    roster: list[dict],
    selected_ids: list[str] | None = None,
    max_pages: int = HARD_MAX_PAGES,
) -> list[dict]:
    """Build a bounded, prioritized list of XHS search/profile targets (hard cap <= 12)."""
    cap = max(1, min(HARD_MAX_PAGES, int(max_pages or HARD_MAX_PAGES)))
    by_id = {a["id"]: a for a in artists_mod.tracked_artists(roster) if a.get("enabled", True)}
    # Collapse old member selections before the page cap is applied.
    chosen_ids = dict.fromkeys(
        "sgqt" if aid in artists_mod.SGQT_MEMBER_IDS else aid
        for aid in (selected_ids or DEFAULT_XHS_ARTISTS)
    )
    chosen = [by_id[aid] for aid in chosen_ids if aid in by_id]
    if not chosen and not selected_ids:
        chosen = list(by_id.values())[:5]

    targets: list[dict] = []
    seen_urls: set[str] = set()

    # Round-robin across selected artists: first verified profile URLs, then keyword slot 0, then keyword slot 1
    for ent in chosen:
        for acc in ent.get("accounts") or []:
            prof = str(acc.get("xhs_profile_url") or "").strip()
            if acc.get("platform") == "小红书" and prof and prof not in seen_urls:
                seen_urls.add(prof)
                targets.append({"kind": "profile", "url": prof, "keyword": ent["name"], "artist": ent})
                if len(targets) >= cap:
                    return targets

    for kw_idx in range(3):
        for ent in chosen:
            kws = list(ent.get("xhs_keywords") or [])
            if kw_idx >= len(kws):
                continue
            kw = kws[kw_idx].strip()
            if not kw:
                continue
            q = urllib.parse.quote(kw)
            url = f"https://{XHS_HOST}/search_result?keyword={q}&source=web_search_result_notes"
            if url in seen_urls:
                continue
            seen_urls.add(url)
            targets.append({"kind": "search", "url": url, "keyword": kw, "artist": ent})
            if len(targets) >= cap:
                return targets

    return targets


def _launch_context(p, headless: bool):
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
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


def fetch_xhs_via_browser(
    roster: list[dict] | None = None,
    selected_ids: list[str] | None = None,
    max_pages: int = HARD_MAX_PAGES,
    max_per_page: int = 8,
) -> tuple[list[dict], str]:
    """Scrape latest Xiaohongshu note cards safely using the local persistent browser."""
    if not playwright_available():
        return [], "未安装 Playwright（双击 setup_browser.command 即可开启小红书本机抓取）"
    if not has_login_profile():
        return [], "小红书尚未登录（请在数据源设置中点击「扫码登录」）"

    all_artists = roster if roster is not None else artists_mod.load_artists()
    targets = build_xhs_targets(all_artists, selected_ids=selected_ids, max_pages=max_pages)
    if not targets:
        return [], ""

    from playwright.sync_api import sync_playwright

    results: list[dict] = []
    seen_ids: set[str] = set()

    try:
        with sync_playwright() as p:
            ctx = _launch_context(p, headless=True)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()

            for idx, target in enumerate(targets):
                ent = target["artist"]
                kw = target["keyword"]
                url = target["url"]
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=20000)
                    wait_ms = int(random.uniform(2500, 4200))
                    page.wait_for_timeout(wait_ms)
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
                    for c in cards[:max_per_page]:
                        title = (c.get("title") or "").strip()
                        if not title:
                            continue
                        if is_noise_for_artist(title, ent["id"]):
                            continue
                        href = c.get("href") or ""
                        full_url = f"https://{XHS_HOST}{href}" if href.startswith("/") else (href or url)
                        note_key = href.split("?")[0] or title
                        if note_key in seen_ids:
                            continue
                        seen_ids.add(note_key)

                        cover = c.get("cover") or ""
                        if cover.startswith("//"):
                            cover = "https:" + cover
                        images = [cover] if cover else []
                        cat = classify_category(f"{kw} {title}")
                        group_name, artist_id, artist_name, matched_ids = match_artists(
                            f"{ent['name']} {title}", default_artist_id=ent["id"], artists=all_artists
                        )
                        priority = compute_priority(cat, title)

                        results.append(
                            {
                                "uid": make_uid("xhsb", note_key),
                                "platform": "小红书",
                                "category": cat,
                                "author": c.get("author") or "小红书用户",
                                "title": title[:64],
                                "content": title,
                                "url": full_url,
                                "published_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                                "tags": f"{cat},{artist_name}",
                                "cover_url": cover,
                                "images_json": json.dumps(images, ensure_ascii=False),
                                "media_type": c.get("media_type") or "图文",
                                "likes": c.get("likes") or "",
                                "group_name": group_name,
                                "artist_id": artist_id,
                                "artist_name": artist_name,
                                "artists": matched_ids,
                                "account_role": "本机小红书",
                                "priority": priority,
                            }
                        )
                    if idx < len(targets) - 1:
                        time.sleep(random.uniform(0.8, 1.8))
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
        items, err = fetch_xhs_via_browser(max_pages=4)
        print(json.dumps({"count": len(items), "error": err}, ensure_ascii=False))
