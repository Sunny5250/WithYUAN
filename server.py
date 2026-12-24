"""WithYUAN — Local web server, image proxy, and real-time sync scheduler."""

from __future__ import annotations

import json
import mimetypes
import os
import ssl
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from db import (
    delete_event,
    get_event,
    get_last_sync,
    get_settings,
    init_db,
    list_events,
    list_feeds,
    make_uid,
    save_settings,
    upsert_event,
)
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


def _build_ics(events: list[dict]) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//WithYUAN//Zhang Yuan Schedule//CN",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:张远行程 · WithYUAN",
    ]
    now_stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    for ev in events:
        d = (ev.get("event_date") or "").replace("-", "")
        if len(d) != 8:
            continue
        t = (ev.get("event_time") or "").replace(":", "")
        lines.append("BEGIN:VEVENT")
        lines.append(f"UID:{ev.get('uid', ev.get('id'))}@withyuan.local")
        lines.append(f"DTSTAMP:{now_stamp}")
        if len(t) == 4:
            lines.append(f"DTSTART;TZID=Asia/Shanghai:{d}T{t}00")
        else:
            lines.append(f"DTSTART;VALUE=DATE:{d}")
        lines.append(f"SUMMARY:{_ics_escape(ev.get('title', '张远行程'))}")
        loc = " · ".join(p for p in [ev.get("city", ""), ev.get("venue", "")] if p)
        if loc:
            lines.append(f"LOCATION:{_ics_escape(loc)}")
        desc_parts = [ev.get("description", "")]
        if ev.get("price_info"):
            desc_parts.append(f"票价：{ev['price_info']}")
        if ev.get("source_url"):
            desc_parts.append(f"来源：{ev['source_url']}")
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

        if path == "/api/events":
            category = qs.get("category", [""])[0]
            q = qs.get("q", [""])[0]
            self._send_json(
                {
                    "events": list_events(category=category, query=q),
                    "sync": get_last_sync(),
                }
            )
            return

        if path == "/api/feeds":
            platform = qs.get("platform", [""])[0]
            category = qs.get("category", [""])[0]
            q = qs.get("q", [""])[0]
            self._send_json(
                {
                    "feeds": list_feeds(platform=platform, category=category, query=q),
                    "sync": get_last_sync(),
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
            cfg = get_settings()
            cfg["xhs_browser_status"] = {
                "playwright_installed": playwright_available(),
                "logged_in": has_login_profile(),
            }
            self._send_json(cfg)
            return

        if path == "/api/calendar.ics":
            ics = _build_ics(list_events())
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
                ev = get_event(int(parts[2]))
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
                self._send_json({"status": "busy", "sync": get_last_sync()})
                return
            try:
                status = run_sync()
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

        if path == "/api/events":
            try:
                body = self._read_json()
                title = str(body.get("title", "")).strip()
                event_date = str(body.get("event_date", "")).strip()
                if not title or not event_date:
                    self._send_json({"error": "missing_fields"}, 400)
                    return
                ev = {
                    "uid": make_uid("manual", event_date, title, str(time.time())),
                    "title": title,
                    "category": str(body.get("category", "演出")).strip() or "演出",
                    "event_date": event_date,
                    "event_time": str(body.get("event_time", "")).strip(),
                    "end_date": str(body.get("end_date", "")).strip(),
                    "city": str(body.get("city", "")).strip(),
                    "venue": str(body.get("venue", "")).strip(),
                    "price_info": str(body.get("price_info", "")).strip(),
                    "ticket_url": str(body.get("ticket_url", "")).strip(),
                    "source_platform": str(body.get("source_platform", "手动记录")).strip(),
                    "source_name": str(body.get("source_name", "个人添加")).strip(),
                    "source_url": str(body.get("source_url", "")).strip(),
                    "description": str(body.get("description", "")).strip(),
                    "cover_url": str(body.get("cover_url", "")).strip(),
                    "media_type": str(body.get("media_type", "图文")).strip() or "图文",
                    "is_featured": 0,
                    "is_manual": 1,
                }
                upsert_event(ev)
                self._send_json({"status": "ok"}, 201)
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if path == "/api/settings":
            try:
                body = self._read_json()
                updated = save_settings(body)
                self._send_json({"status": "ok", "settings": updated})
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        self._send_json({"error": "not_found"}, HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        parts = parsed.path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "events" and parts[2].isdigit():
            ok = delete_event(int(parts[2]))
            self._send_json({"status": "ok" if ok else "not_found"}, 200 if ok else 404)
            return
        self._send_json({"error": "not_found"}, 404)


def _background_poller() -> None:
    time.sleep(2)
    while True:
        try:
            if _sync_lock.acquire(blocking=False):
                try:
                    run_sync()
                finally:
                    _sync_lock.release()
        except Exception:
            pass
        interval = max(5, int(get_settings().get("refresh_interval_minutes", 15)))
        time.sleep(interval * 60)


def main() -> None:
    init_db()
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
