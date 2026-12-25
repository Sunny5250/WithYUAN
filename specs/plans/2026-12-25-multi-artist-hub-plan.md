# WithYUAN 0713 × 十个勤天 多平台实时情报站 Implementation Plan

> **For agentic workers:** Executing inline via `superpowers:executing-plans` + `superpowers:test-driven-development` + `superpowers:verification-before-completion`. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Upgrade WithYUAN from a Zhang Yuan single-artist dashboard into a multi-artist real-time intelligence & accounts hub covering 0713 (6 members + group) and 十个勤天 (10 members + group) — 18 entities total — with zero-login cloud sync (31 live-verified Sina/Weibo feeds, Maoyan live shows, NetEase releases, Bing/Google News RSS), optional Weibo Cookie & safe on-demand local Xiaohongshu scraping, stateless CI hydration, and a redesigned dual-group UI with a High-Priority Radar and Accounts Matrix.

**Architecture:** Data-driven registry (`data/artists.json` + `artists.py`) feeds a backward-compatible SQLite layer (`db.py`), multi-artist classifier & priority engine (`parser.py`), concurrent fault-isolated multi-source fetcher (`fetchers.py`), on-demand local Playwright Xiaohongshu scraper (`xhs_browser.py`), local HTTP server with atomic registry writeback (`server.py`), and hydrating static exporter (`export_static.py`) powering a vanilla HTML/CSS/JS 4-tab frontend (`static/` copied into `docs/`).

**Tech Stack:** Python 3.9+ standard library (`sqlite3`, `urllib.request`, `concurrent.futures`, `http.server`, `xml.etree.ElementTree`, `unittest`), optional local Playwright (`xhs_browser.py`), vanilla HTML/CSS/JS, GitHub Actions + GitHub Pages (`docs/`).

**Spec:** `specs/2026-12-25-multi-artist-hub-design.md`

## Global Constraints

- Core Python runtime MUST support both local macOS `Python 3.9.6` and GitHub Actions `Python 3.11` with **zero third-party pip dependencies** (`from __future__ import annotations`; never use `A | B` in runtime `isinstance`).
- Frontend stays vanilla HTML/CSS/JS with zero build step; `docs/` is exclusively the static GitHub Pages output.
- Zero hallucinated numeric IDs in `data/artists.json`: every `sina_media_id`, `weibo_uid`, `netease_artist_id`, and `is_verified_profile: true` URL MUST be live-verified; unverified external profiles use official search URLs with `is_verified_profile: false`.
- `data/withyuan.db` MUST be untracked from Git and listed in `.gitignore`; cookies (`weibo_cookie`, `xhs_cookie`) MUST NEVER be written to `data/artists.json` or `data/local-snapshot.json`.
- `CATEGORIES = ["开票", "周边预售", "路演", "演出", "活动", "综艺", "音乐", "直播", "路透", "物料", "商务"]`.
- `export_static.py --sync` MUST complete within 90s, produce `docs/data/site-data.json` ≤ 1.5MB, and preserve local XHS/manual items + rolling 180-day history across stateless CI runs.

## Review Focus

1. **陆虎 vs 路虎 (Land Rover) disambiguation**: News RSS or feed text mentioning `陆虎` alongside automotive terms (`路虎`, `揽胜`, `卫士`, `极光`, `SUV`, `试驾`, `4S店`, `捷豹`) MUST be rejected, while real entertainment/music posts mentioning `陆虎` MUST pass.
2. **Same-day distinct-artist deduplication**: Two events on the same date for different artists (e.g. 张远 and 苏醒 concerts on `2026-12-31`) MUST NOT collide or merge; same-show cross-source events (Maoyan + Weibo for the same artist/city/date) MUST merge and enrich ticket/poster/action fields.
3. **Stateless CI hydration & deletion preservation**: Re-running `export_static.py --sync` on an empty DB with a live/local `site-data.json` + `data/local-snapshot.json` (including deleted event UIDs and local XHS/manual items) MUST retain local items and NOT resurrect deleted manual events.
4. **Partial source failure isolation**: If Sina mirror, Maoyan, NetEase, or News RSS raises a timeout/HTTP error/malformed JSON/XML for one artist, the remaining sources and artists MUST still succeed and persist without crashing `run_sync()`.
5. **Cookie isolation on Settings save & snapshot export**: Saving `weibo_cookie` via `/api/settings` and updating artist enabled flags/URLs MUST keep `weibo_cookie` strictly inside SQLite `meta`, NEVER writing it to `data/artists.json`, `data/local-snapshot.json`, or `docs/data/site-data.json`.

---

## File Structure

- Create `data/artists.json` — Verified 18-entity registry (0713 + 十个勤天) with 31 live-verified Sina/Weibo accounts, 17 verified NetEase IDs, Maoyan keywords, News queries, XHS keywords, and full multi-platform Accounts Matrix entries.
- Create `artists.py` — Registry loader, validator, lookup helpers, atomic non-secret writer (`load_artists`, `get_artist_map`, `save_artists_atomic`, `update_artist_config`, `public_artists_payload`).
- Modify `db.py` — Schema migration (`group_name`, `artist_id`, `artist_name`, `artists_json`, `priority`, `action_url`, `sale_status`, `account_role`, `deleted_uids`), multi-artist filtering, artist-aware deduplication & Maoyan enrichment, local snapshot export/import (`export_local_snapshot`, `import_local_snapshot`, `hydrate_from_site_data`).
- Modify `parser.py` — Multi-artist matching (`match_artists`), 陆虎 automotive disambiguation (`is_noise_for_artist`), upgraded 11-category classification, `compute_priority`, `extract_event_from_feed` with artist/priority/action_url.
- Modify `fetchers.py` — Concurrent fault-isolated fetchers (`fetch_sina_media`, `fetch_weibo_api`, `fetch_maoyan_shows` with `performanceId` co-appearance merging, `fetch_netease_releases`, `fetch_news_rss`, `fetch_custom_rss`, `run_sync(include_xhs=False)`).
- Modify `xhs_browser.py` — Safe on-demand multi-artist XHS scraper (default 2 groups + starred members, hard cap ≤ 12 pages, randomized jitter, card-only).
- Modify `server.py` — New/updated endpoints (`/api/artists`, `/api/artists/<id>/accounts`, `/api/xhs/sync`, filtered `/api/events` & `/api/feeds` & `/api/calendar.ics`, background poller excluding XHS, atomic `artists.json` writeback).
- Modify `export_static.py`, `publish_to_github.command`, `.github/workflows/deploy.yml`, `.gitignore` — Untrack `data/withyuan.db`, hydrate from live Pages URL + `data/local-snapshot.json`, balanced caps, Secrets `WEIBO_COOKIE` + `RSSHUB_URLS`.
- Modify `static/index.html`, `static/styles.css`, `static/app.js` — Dual-group (`0713` navy × `十个勤天` olive) switcher, starred member pins, top High-Priority Radar (开票/周边预售/路演), upgraded Schedule/Feed/Calendar, new `账号矩阵` 4th tab, upgraded local Settings modal & dedicated XHS sync button.
- Create `tests/` — `test_artists.py`, `test_db.py`, `test_parser.py`, `test_fetchers.py`, `test_export_and_server.py`.

---

### Task 1: Verified Artist & Account Registry (`data/artists.json` & `artists.py`)

**Files:**
- Create: `data/artists.json`
- Create: `artists.py`
- Test: `tests/test_artists.py`

**Interfaces:**
- Produces:
  - `load_artists(path: Path = ARTISTS_PATH) -> list[dict]`
  - `get_artist_map(path: Path = ARTISTS_PATH) -> dict[str, dict]`
  - `save_artists_atomic(artists: list[dict], path: Path = ARTISTS_PATH) -> None`
  - `update_artist_settings(enabled_map: dict[str, bool], account_updates: list[dict] | None = None, path: Path = ARTISTS_PATH) -> list[dict]`
  - `public_artists_payload(path: Path = ARTISTS_PATH) -> list[dict]`

- [ ] **Step 1: Write failing tests in `tests/test_artists.py`**
  - Verify `load_artists()` returns 18 entities (7 in `0713`, 11 in `十个勤天`), all required fields present, valid `sync_mode` / `role` / `platform` values, zero cookie keys, all 31 verified `sina_media_id` accounts use numeric digits, atomic writeback updates `enabled` and custom URLs without dropping fields or leaking secrets.
- [ ] **Step 2: Run `python3 -m unittest tests.test_artists -v` -> FAIL**
- [ ] **Step 3: Create `data/artists.json` with all 18 entities and verified accounts, and implement `artists.py`**
- [ ] **Step 4: Run `python3 -m unittest tests.test_artists -v` -> PASS**
- [ ] **Step 5: Commit `data/artists.json`, `artists.py`, `tests/test_artists.py`, `specs/`**

---

### Task 2: Database Migration, Multi-Artist Dedup & Snapshot Persistence (`db.py`)

**Files:**
- Modify: `db.py`
- Modify: `.gitignore`
- Test: `tests/test_db.py`

**Interfaces:**
- Consumes: `artists.load_artists`
- Produces:
  - `CATEGORIES = ["开票", "周边预售", "路演", "演出", "活动", "综艺", "音乐", "直播", "路透", "物料", "商务"]`
  - `init_db(db_path: Path | None = None) -> None`
  - `list_events(category="", query="", group="", artist_id="") -> list[dict]`
  - `list_feeds(platform="", category="", query="", group="", artist_id="", limit=350) -> list[dict]`
  - `upsert_event(ev: dict) -> bool` (artist-overlap-aware dedup + Maoyan/rich-metadata merge)
  - `upsert_feed(fd: dict) -> bool`
  - `delete_event(event_id: int) -> bool` (records deleted manual/snapshot `uid` in `meta.deleted_uids`)
  - `export_local_snapshot(path: Path) -> dict` (non-secret XHS feeds + manual events + deleted UIDs)
  - `import_local_snapshot(path: Path) -> dict`
  - `hydrate_from_site_data(payload: dict) -> dict`

- [ ] **Step 1: Write failing tests in `tests/test_db.py`**
  - Test legacy v1 DB migration (preserving 张远 seed/manual rows with `group_name='0713'`, `artist_id='zhangyuan'`, mapping legacy `周边` -> `周边预售`).
  - Test same-day different-artist events DO NOT collide, while same-day same-city same-artist Maoyan event merges & enriches existing event with `price_info`, `ticket_url`, `action_url`, `cover_url`, `sale_status`, and merged `artists_json`.
  - Test `list_events` / `list_feeds` filtering by `group` and `artist_id` (including multi-artist `artists_json` membership!).
  - Test `export_local_snapshot` excludes cookies & cloud-only rows, preserves XHS + manual events + deleted UIDs, and `hydrate_from_site_data` + `import_local_snapshot` does NOT resurrect deleted manual events.
- [ ] **Step 2: Run `python3 -m unittest tests.test_db -v` -> FAIL**
- [ ] **Step 3: Implement `db.py` upgrades and untrack `data/withyuan.db` via `.gitignore`**
- [ ] **Step 4: Run `python3 -m unittest discover -s tests -v` -> PASS**
- [ ] **Step 5: Commit**

---

### Task 3: Multi-Artist Parser, Disambiguation & Priority Engine (`parser.py`)

**Files:**
- Modify: `parser.py`
- Test: `tests/test_parser.py`

**Interfaces:**
- Consumes: `artists.load_artists`
- Produces:
  - `match_artists(text: str, default_artist_id: str = "", artists: list[dict] | None = None) -> tuple[str, str, str, list[str]]` returning `(group_name, primary_artist_id, primary_artist_name, matched_ids)`
  - `is_noise_for_artist(text: str, artist_id: str) -> bool`
  - `classify_category(text: str) -> str`
  - `compute_priority(category: str, text: str, sale_status: str = "") -> int`
  - `extract_event_from_feed(feed: dict, artists: list[dict] | None = None) -> dict | None`

- [ ] **Step 1: Write failing tests in `tests/test_parser.py`**
  - Test `is_noise_for_artist` rejects `"路虎揽胜极光SUV试驾降价"` for `luhu`, accepts `"陆虎巡演成都站开票"` for `luhu`.
  - Test `match_artists` tags multi-member posts (e.g. `"张远、苏醒、陆虎合体音乐节"` -> `group='0713'`, all 3 IDs; `"张远与蒋敦豪同台"` -> `group='跨团'`, both IDs; `"十个勤天四周年周边预售"` -> `group='十个勤天'`, `artist_id='sgqt'`).
  - Test `classify_category` & `compute_priority` for `开票` (`2`), `周边预售` (`2`), `路演` (`1`), `演出` (`1`), `活动` (`1`), `物料` (`0`).
  - Test `extract_event_from_feed` extracts date/time/city/venue/action_url/priority for any of the 18 entities (not hardcoded to 张远).
- [ ] **Step 2: Run `python3 -m unittest tests.test_parser -v` -> FAIL**
- [ ] **Step 3: Implement `parser.py`**
- [ ] **Step 4: Run `python3 -m unittest discover -s tests -v` -> PASS**
- [ ] **Step 5: Commit**

---

### Task 4: Concurrent Multi-Source Fetcher & Maoyan Co-Appearance Merging (`fetchers.py`)

**Files:**
- Modify: `fetchers.py`
- Test: `tests/test_fetchers.py`

**Interfaces:**
- Consumes: `artists.load_artists`, `db.*`, `parser.*`, `xhs_browser.fetch_xhs_via_browser`
- Produces:
  - `fetch_sina_media(mirror_url: str, author_label: str, artist: dict, account_role: str = "官方") -> list[dict]`
  - `fetch_weibo_api(weibo_uid: str, author_label: str, artist: dict, cookie: str, account_role: str = "本人") -> list[dict]`
  - `fetch_maoyan_shows(artists: list[dict]) -> tuple[list[dict], list[dict]]` (returns `(events, feeds)` with `performanceId` co-appearance merging & category filtering)
  - `fetch_netease_releases(artist: dict) -> list[dict]`
  - `fetch_news_rss(artist: dict) -> list[dict]`
  - `run_sync(include_xhs: bool = False) -> dict`

- [ ] **Step 1: Write failing tests in `tests/test_fetchers.py`**
  - Test Maoyan multi-artist `performanceId` aggregation: two artists returning the same festival `performanceId` produce ONE merged event with both in `artists_json`, valid `action_url`, `sale_status`, `priority`, and exclude non-music categories (e.g. `categoryId` exhibition) unless artist name is in title.
  - Test NetEase release parsing filters to recent 120 days and assigns `category='音乐'`, `artist_id`, cover art.
  - Test News RSS parsing drops 陆虎 automotive noise and retains real 周边预售/路演/开票 articles.
  - Test fault isolation in `run_sync(include_xhs=False)`: one raising fetcher records `ok: False` in `source_report` while other fetchers still persist feeds/events.
- [ ] **Step 2: Run `python3 -m unittest tests.test_fetchers -v` -> FAIL**
- [ ] **Step 3: Implement concurrent `fetchers.py` with per-host semaphores and fault isolation**
- [ ] **Step 4: Run `python3 -m unittest discover -s tests -v` -> PASS**
- [ ] **Step 5: Commit**

---

### Task 5: Safe On-Demand XHS Scraper, Server API & Hydrating Static Exporter

**Files:**
- Modify: `xhs_browser.py`
- Modify: `server.py`
- Modify: `export_static.py`
- Modify: `publish_to_github.command`
- Modify: `.github/workflows/deploy.yml`
- Test: `tests/test_export_and_server.py`

**Interfaces:**
- Consumes: `artists.*`, `db.*`, `fetchers.run_sync`
- Produces:
  - `xhs_browser.build_xhs_targets(artists: list[dict], selected_ids: list[str] | None, max_pages: int = 12) -> list[dict]`
  - `xhs_browser.fetch_xhs_via_browser(artists: list[dict], selected_ids: list[str] | None = None, max_pages: int = 12) -> tuple[list[dict], str]`
  - `server.py` endpoints: `GET /api/artists`, `POST /api/artists/config`, `POST /api/xhs/sync`, `GET /api/events?group=&artist=&category=&q=`, `GET /api/feeds?group=&artist=&platform=&category=&q=`, `GET /api/calendar.ics?group=&artist=`
  - `export_static.export(do_sync: bool = False, include_xhs: bool = False, hydrate: bool = True) -> dict`

- [ ] **Step 1: Write failing tests in `tests/test_export_and_server.py`**
  - Test `build_xhs_targets` enforces hard cap ≤ 12 pages and defaults to 2 groups + `zhangyuan`/`suxing`/`luhu`.
  - Test `export(do_sync=False, hydrate=True)` merges hydrated cloud payload + `data/local-snapshot.json`, balances feeds per artist, stays under cap, never contains cookie strings, and respects deleted manual UIDs.
  - Test server `/api/settings` keeps `weibo_cookie` out of `data/artists.json`, while `/api/artists/config` writes enabled/account updates atomically to `data/artists.json`.
- [ ] **Step 2: Run `python3 -m unittest tests.test_export_and_server -v` -> FAIL**
- [ ] **Step 3: Update `xhs_browser.py`, `server.py`, `export_static.py`, `publish_to_github.command`, `.github/workflows/deploy.yml`**
- [ ] **Step 4: Run `python3 -m unittest discover -s tests -v` -> PASS**
- [ ] **Step 5: Commit**

---

### Task 6: Frontend Redesign — Dual-Group Navigation, High-Priority Radar & Accounts Matrix

**Files:**
- Modify: `static/index.html`
- Modify: `static/styles.css`
- Modify: `static/app.js`

**Interfaces:**
- Consumes: `/api/events`, `/api/feeds`, `/api/artists`, `/api/settings`, `/api/xhs/sync`, `/api/artists/config` (local mode) and `./data/site-data.json` (static GitHub Pages mode).

- [ ] **Step 1: Update `static/index.html`**
  - Title `WithYUAN · 0713 × 十个勤天 实时情报站`; 4th nav tab `账号矩阵`; persistent Group/Member bar (`全部 / 0713 / 十个勤天` + member pills + star favorites toggle); top `高优情报雷达` mount; expanded 11-category pills & multi-platform filters (`全部平台 / 微博 / 猫眼 / 小红书 / 网易云 / 新闻 / 票务`); updated Add Event modal (with artist selector) and Settings modal (artist sync toggles, add/edit account URL, optional Weibo Cookie, XHS scope & dedicated 「同步小红书」 button).
- [ ] **Step 2: Update `static/styles.css`**
  - Retain warm editorial aesthetic (`#F7F6F2` paper, `#1E3A5F` 0713 navy, `#F9C938` Daidai yellow) and introduce `#3F6A47` / `#4A6B46` 十个勤天 wheat-olive palette, clean High-Priority Radar cards, Group/Member horizontal scrollable bar, artist badges, and Accounts Matrix grid with sync-status indicators (green auto-sync pulse, blue local/cookie, muted direct-link).
- [ ] **Step 3: Update `static/app.js`**
  - Dual-mode loader reading `artists` from `/api/artists` or `site-data.json`.
  - Hierarchical Group (`全部` / `0713` / `十个勤天`) + Member filtering + localStorage starred pins (default `['zhangyuan', 'suxing', 'luhu']`), affecting Schedule, Radar, Feed, Calendar, and `.ics` export.
  - High-Priority Radar pulling upcoming `priority >= 1` (`开票`, `周边预售`, `路演`, imminent shows) with countdown, artist pill, and direct action button (`购票 / 抢购 / 详情 / 日历`).
  - Accounts Matrix view grouped by `0713` / `十个勤天` with platform & role filters, live sync badge counts, and one-click links.
  - Node syntax check (`node --check static/app.js` if node exists) + full live verification.
- [ ] **Step 4: Commit**

---

### Task 7: End-to-End Live Sync, Visual Verification, Whole-Branch Review & GitHub Pages Deploy

- [ ] **Step 1: Run full unit test suite** (`python3 -m unittest discover -s tests -v`) — confirm 100% pass.
- [ ] **Step 2: Run live `python3 export_static.py --sync`** — inspect runtime (<90s), `docs/data/site-data.json` size (<1.5MB), event/feed counts across 0713 & 十个勤天, verify zero cookies in `docs/` or `data/artists.json`, verify zero 陆虎 automotive noise.
- [ ] **Step 3: Start local server briefly or inspect rendered UI & check API responses** (verify desktop & mobile layout, zero JS errors, working filters/radar/accounts matrix).
- [ ] **Step 4: Dispatch fresh-context code reviewer (`research` subagent)** against the full diff + spec + Review Focus; fix any Critical/Important findings via TDD.
- [ ] **Step 5: Untrack `data/withyuan.db` cleanly, commit `docs/` and all finalized changes, push to `origin/main` to trigger GitHub Pages deployment.**
