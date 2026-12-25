"""WithYUAN — Local web server, image proxy, artist config writeback, and safe background sync."""

from __future__ import annotations

import json
import mimetypes
import os
import ssl
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import artists as artists_mod
import db
from fetchers import run_sync
from xhs_browser import has_login_profile, interactive_login, playwright_available

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
PORT = int(os.environ.get("WITHYUAN_PORT", "8765"))

_sync_lock = threading.Lock()
_login_lock = threading.Lock()
_ssl_ctx = ssl.create_default_context()

IMG_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _ics_escape(val: str) -> str:
    return (val or "").replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def _safe_http_url(val: object) -> str:
    s = str(val or "").strip()
    return s if (s.startswith("https://") or s.startswith("http://")) else ""


def _redact_settings(cfg: dict) -> dict:
    clean = dict(cfg)
    clean["has_weibo_cookie"] = bool(clean.pop("weibo_cookie", ""))
    clean["has_xhs_cookie"] = bool(clean.pop("xhs_cookie", ""))
    return clean


def _build_ics(events: list[dict], cal_name: str = "WithYUAN · 0713 × 十个勤天行程") -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//WithYUAN//0713 x SGQT Schedule//CN",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{_ics_escape(cal_name)}",
    ]
    now_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for ev in events:
        d = (ev.get("event_date") or "").replace("-", "")
        if len(d) != 8:
            continue
        t = (ev.get("event_time") or "").replace(":", "")
        artist_prefix = f"[{ev['artist_name']}] " if ev.get("artist_name") else ""
        lines.append("BEGIN:VEVENT")
        lines.append(f"UID:{ev.get('uid', ev.get('id'))}@withyuan.local")
        lines.append(f"DTSTAMP:{now_stamp}")
        if len(t) == 4:
            lines.append(f"DTSTART;TZID=Asia/Shanghai:{d}T{t}00")
        else:
            lines.append(f"DTSTART;VALUE=DATE:{d}")
        lines.append(f"SUMMARY:{_ics_escape(artist_prefix + (ev.get('title') or '行程'))}")
        loc = " · ".join(p for p in [ev.get("city", ""), ev.get("venue", "")] if p)
        if loc:
            lines.append(f"LOCATION:{_ics_escape(loc)}")
        desc_parts = [ev.get("description", "")]
        if ev.get("price_info"):
            desc_parts.append(f"票价：{ev['price_info']}")
        if ev.get("action_url") or ev.get("source_url"):
            desc_parts.append(f"链接：{ev.get('action_url') or ev.get('source_url')}")
        lines.append(f"DESCRIPTION:{_ics_escape(' '.join(p for p in desc_parts if p))}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


class WithYUANHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def _send_json(self, payload: dict | list, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _handle_img_proxy(self, img_url: str) -> None:
        parsed = urllib.parse.urlparse(img_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            self.send_error(400)
            return
        headers = {"User-Agent": IMG_UA}
        host = parsed.netloc.lower()
        if "sinaimg" in host or "weibo" in host or "sina" in host:
            headers["Referer"] = "https://www.sina.cn/"
        elif "xhscdn" in host or "xiaohongshu" in host:
            headers["Referer"] = f"https://www.{'xiaohongshu'}.com/"
        elif "pipi.cn" in host or "meituan" in host:
            headers["Referer"] = "https://show.maoyan.com/"
        elif "126.net" in host or "163.com" in host:
            headers["Referer"] = "https://music.163.com/"
        try:
            req = urllib.request.Request(img_url, headers=headers)
            with urllib.request.urlopen(req, timeout=10, context=_ssl_ctx) as resp:
                data = resp.read()
                ctype = resp.headers.get("Content-Type", "image/jpeg")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(data)
        except Exception:
            self.send_error(502)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/api/img-proxy":
            self._handle_img_proxy(qs.get("url", [""])[0])
            return

        if path == "/api/artists":
            self._send_json(
                {
                    "artists": artists_mod.public_artists_payload(),
                    "sync": db.get_last_sync(),
                }
            )
            return

        if path == "/api/events":
            category = qs.get("category", [""])[0]
            q = qs.get("q", [""])[0]
            group = qs.get("group", [""])[0]
            artist = qs.get("artist", [""])[0]
            self._send_json(
                {
                    "events": db.list_events(category=category, query=q, group=group, artist_id=artist),
                    "sync": db.get_last_sync(),
                }
            )
            return

        if path == "/api/feeds":
            platform = qs.get("platform", [""])[0]
            category = qs.get("category", [""])[0]
            q = qs.get("q", [""])[0]
            group = qs.get("group", [""])[0]
            artist = qs.get("artist", [""])[0]
            raw_feeds = db.list_feeds(
                platform=platform,
                category=category,
                query=q,
                group=group,
                artist_id=artist,
                limit=1200 if not (group or artist or platform or category or q) else 360,
            )
            if not (group or artist or platform or category or q):
                raw_feeds = db.select_balanced_feeds(raw_feeds, limit=360, min_per_artist=10)
            self._send_json(
                {
                    "feeds": raw_feeds,
                    "sync": db.get_last_sync(),
                }
            )
            return

        if path == "/api/xhs/status":
            self._send_json(
                {
                    "playwright_installed": playwright_available(),
                    "logged_in": has_login_profile(),
                }
            )
            return

        if path == "/api/settings":
            cfg = _redact_settings(db.get_settings())
            cfg["xhs_browser_status"] = {
                "playwright_installed": playwright_available(),
                "logged_in": has_login_profile(),
            }
            self._send_json(cfg)
            return

        if path == "/api/calendar.ics":
            group = qs.get("group", [""])[0]
            artist = qs.get("artist", [""])[0]
            events = db.list_events(group=group, artist_id=artist)
            ics = _build_ics(events)
            raw = ics.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/calendar; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="WithYUAN-Schedule.ics"')
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if path.startswith("/api/events/") and path.endswith("/ics"):
            parts = path.strip("/").split("/")
            if len(parts) == 4 and parts[2].isdigit():
                ev = db.get_event(int(parts[2]))
                if ev:
                    ics = _build_ics([ev])
                    raw = ics.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/calendar; charset=utf-8")
                    self.send_header("Content-Disposition", f'attachment; filename="WithYUAN-{parts[2]}.ics"')
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
            self._send_json({"error": "not_found"}, 404)
            return

        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        file_path = (STATIC_DIR / rel).resolve()
        if not str(file_path).startswith(str(STATIC_DIR.resolve())) or not file_path.is_file():
            file_path = STATIC_DIR / "index.html"

        mime, _ = mimetypes.guess_type(str(file_path))
        raw = file_path.read_bytes()
        ctype = mime or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype = f"{ctype}; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/refresh":
            if not _sync_lock.acquire(blocking=False):
                self._send_json({"status": "busy", "sync": db.get_last_sync()})
                return
            try:
                status = run_sync(include_xhs=False)
                self._send_json({"status": "ok", "sync": status})
            finally:
                _sync_lock.release()
            return

        if path == "/api/xhs/sync":
            if not _sync_lock.acquire(blocking=False):
                self._send_json({"status": "busy", "sync": db.get_last_sync()})
                return
            try:
                status = run_sync(include_xhs=True)
                db.export_local_snapshot()
                self._send_json({"status": "ok", "sync": status})
            finally:
                _sync_lock.release()
            return

        if path == "/api/xhs/login":
            if not _login_lock.acquire(blocking=False):
                self._send_json({"ok": False, "error": "登录窗口已打开"})
                return
            try:
                res = interactive_login()
                self._send_json(res)
            finally:
                _login_lock.release()
            return

        if path == "/api/artists/config":
            try:
                body = self._read_json()
                updated = artists_mod.update_artist_settings(
                    enabled_map=body.get("enabled_map"),
                    account_updates=body.get("account_updates"),
                    keyword_updates=body.get("keyword_updates"),
                )
                self._send_json({"status": "ok", "artists": updated})
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if path == "/api/events":
            try:
                body = self._read_json()
                title = str(body.get("title", "")).strip()
                event_date = str(body.get("event_date", "")).strip()
                if not title or not event_date:
                    self._send_json({"error": "missing_fields"}, 400)
                    return

                artist_map = artists_mod.get_artist_map()
                artist_id = str(body.get("artist_id", "zhangyuan")).strip() or "zhangyuan"
                ent = artist_map.get(artist_id) or artist_map.get("zhangyuan") or {
                    "id": "zhangyuan",
                    "name": "张远",
                    "group": "0713",
                }
                category = str(body.get("category", "演出")).strip() or "演出"
                priority = 2 if category in ("开票", "周边预售") else (1 if category in ("路演", "演出", "活动") else 0)
                source_url = _safe_http_url(body.get("source_url", ""))
                ticket_url = _safe_http_url(body.get("ticket_url", ""))
                action_url = _safe_http_url(body.get("action_url", "")) or ticket_url or (
                    source_url if category in ("开票", "周边预售") else ""
                )
                cover_url = _safe_http_url(body.get("cover_url", ""))

                ev = {
                    "uid": db.make_uid("manual", ent["id"], event_date, title, str(time.time())),
                    "title": title,
                    "category": category,
                    "event_date": event_date,
                    "event_time": str(body.get("event_time", "")).strip(),
                    "end_date": str(body.get("end_date", "")).strip(),
                    "city": str(body.get("city", "")).strip(),
                    "venue": str(body.get("venue", "")).strip(),
                    "price_info": str(body.get("price_info", "")).strip(),
                    "ticket_url": ticket_url,
                    "action_url": action_url,
                    "sale_status": str(body.get("sale_status", "")).strip(),
                    "source_platform": str(body.get("source_platform", "手动记录")).strip(),
                    "source_name": str(body.get("source_name", "个人添加")).strip(),
                    "source_url": source_url,
                    "description": str(body.get("description", "")).strip(),
                    "cover_url": cover_url,
                    "media_type": str(body.get("media_type", "图文")).strip() or "图文",
                    "group_name": ent["group"],
                    "artist_id": ent["id"],
                    "artist_name": ent["name"],
                    "artists": [ent["id"]],
                    "priority": priority,
                    "is_featured": 0,
                    "is_manual": 1,
                }
                db.upsert_event(ev)
                db.export_local_snapshot()
                self._send_json({"status": "ok"}, 201)
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if path == "/api/settings":
            try:
                body = self._read_json()
                updated = _redact_settings(db.save_settings(body))
                self._send_json({"status": "ok", "settings": updated})
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        self._send_json({"error": "not_found"}, HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        parts = parsed.path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "events" and parts[2].isdigit():
            ok = db.delete_event(int(parts[2]))
            if ok:
                db.export_local_snapshot()
            self._send_json({"status": "ok" if ok else "not_found"}, 200 if ok else 404)
            return
        self._send_json({"error": "not_found"}, 404)


def _background_poller() -> None:
    """Background poller: ONLY runs cloud-safe sources (never personal XHS browser)."""
    time.sleep(2)
    while True:
        try:
            if _sync_lock.acquire(blocking=False):
                try:
                    run_sync(include_xhs=False)
                finally:
                    _sync_lock.release()
        except Exception:
            pass
        interval = max(5, int(db.get_settings().get("refresh_interval_minutes", 15)))
        time.sleep(interval * 60)


def main() -> None:
    db.init_db()
    db.import_local_snapshot()
    t = threading.Thread(target=_background_poller, daemon=True)
    t.start()

    server = ThreadingHTTPServer(("127.0.0.1", PORT), WithYUANHandler)
    print(f"WithYUAN listening on 127.0.0.1:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
