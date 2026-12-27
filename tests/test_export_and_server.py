"""Tests for safe XHS target capping, hydrating static export, and server API endpoints."""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
import unittest
import urllib.request
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import artists
import db
import export_static
import server
import xhs_browser


class TestExportAndServer(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.orig_db_path = db.DB_PATH
        self.orig_data_dir = db.DATA_DIR
        self.orig_snap_path = db.LOCAL_SNAPSHOT_PATH
        self.orig_artists_path = artists.ARTISTS_PATH
        self.orig_docs_dir = export_static.DOCS_DIR
        self.orig_docs_data_dir = export_static.DOCS_DATA_DIR

        db.DATA_DIR = self.tmp / "data"
        db.DATA_DIR.mkdir(parents=True, exist_ok=True)
        db.DB_PATH = db.DATA_DIR / "test.db"
        db.LOCAL_SNAPSHOT_PATH = db.DATA_DIR / "local-snapshot.json"
        artists.ARTISTS_PATH = db.DATA_DIR / "artists.json"
        shutil.copy2(self.orig_artists_path, artists.ARTISTS_PATH)

        export_static.DOCS_DIR = self.tmp / "docs"
        export_static.DOCS_DATA_DIR = export_static.DOCS_DIR / "data"

    def tearDown(self):
        db.DB_PATH = self.orig_db_path
        db.DATA_DIR = self.orig_data_dir
        db.LOCAL_SNAPSHOT_PATH = self.orig_snap_path
        artists.ARTISTS_PATH = self.orig_artists_path
        export_static.DOCS_DIR = self.orig_docs_dir
        export_static.DOCS_DATA_DIR = self.orig_docs_data_dir
        self._td.cleanup()

    def test_xhs_targets_cap_and_default_scope(self):
        roster = artists.load_artists()
        default_targets = xhs_browser.build_xhs_targets(roster, selected_ids=None, max_pages=12)
        self.assertGreaterEqual(len(default_targets), 5)
        self.assertLessEqual(len(default_targets), 12)
        target_artists = {t["artist"]["id"] for t in default_targets}
        self.assertTrue({"0713", "sgqt", "zhangyuan", "suxing", "luhu"}.issubset(target_artists))

        all_ids = [a["id"] for a in roster]
        db.init_db()
        settings = db.save_settings({"xhs_selected_artists": all_ids})
        self.assertEqual(settings["xhs_selected_artists"], all_ids)
        solo = xhs_browser.build_xhs_targets(roster, selected_ids=["huangzihongfan"])
        self.assertEqual({t["artist"]["name"] for t in solo}, {"黄子弘凡"})
        capped = xhs_browser.build_xhs_targets(roster, selected_ids=all_ids, max_pages=12)
        self.assertLessEqual(len(capped), 12)

    def test_export_hydrates_preserves_local_snapshot_and_strips_cookies(self):
        db.init_db()
        db.save_settings({"weibo_cookie": "SUPER_SECRET_COOKIE_XYZ"})
        db.upsert_event(
            {
                "uid": "manual-local-1",
                "title": "陆虎线下路演活动",
                "category": "路演",
                "event_date": "2027-02-14",
                "city": "成都",
                "group_name": "0713",
                "artist_id": "luhu",
                "artist_name": "陆虎",
                "artists": ["luhu"],
                "is_manual": 1,
                "priority": 1,
            }
        )
        db.upsert_event(
            {
                "uid": "manual-deleted-9",
                "title": "已删除日程",
                "category": "活动",
                "event_date": "2027-02-20",
                "group_name": "0713",
                "artist_id": "suxing",
                "artist_name": "苏醒",
                "artists": ["suxing"],
                "is_manual": 1,
            }
        )
        del_id = [e["id"] for e in db.list_events() if e["uid"] == "manual-deleted-9"][0]
        db.delete_event(del_id)
        db.upsert_feed(
            {
                "uid": "xhsb-local-99",
                "platform": "小红书",
                "category": "周边预售",
                "author": "周边情报站",
                "title": "十个勤天新品预售预告",
                "content": "十个勤天新品预售预告",
                "published_at": "2026-12-25 16:00",
                "group_name": "十个勤天",
                "artist_id": "sgqt",
                "artist_name": "十个勤天",
                "artists": ["sgqt"],
                "priority": 2,
            }
        )
        db.export_local_snapshot(db.LOCAL_SNAPSHOT_PATH)

        # Simulate fresh stateless CI database with stale live site-data.json
        db.DB_PATH = db.DATA_DIR / "ci_fresh.db"
        stale_remote = {
            "events": [
                {
                    "uid": "cloud-old-1",
                    "title": "十个勤天跨年舞台",
                    "category": "演出",
                    "event_date": "2026-12-31",
                    "city": "广州",
                    "group_name": "十个勤天",
                    "artist_id": "sgqt",
                    "artist_name": "十个勤天",
                    "artists": ["sgqt"],
                },
                {
                    "uid": "manual-deleted-9",
                    "title": "已删除日程",
                    "category": "活动",
                    "event_date": "2027-02-20",
                    "group_name": "0713",
                    "artist_id": "suxing",
                    "artist_name": "苏醒",
                    "artists": ["suxing"],
                    "is_manual": 1,
                },
            ],
            "feeds": [],
        }

        with mock.patch.object(export_static, "_fetch_remote_site_data", return_value=stale_remote):
            summary = export_static.export(do_sync=False, include_xhs=False, hydrate=True)

        out_file = export_static.DOCS_DATA_DIR / "site-data.json"
        self.assertTrue(out_file.is_file())
        raw_text = out_file.read_text(encoding="utf-8")
        self.assertNotIn("SUPER_SECRET_COOKIE_XYZ", raw_text)

        exported = json.loads(raw_text)
        self.assertEqual(len(exported["artists"]), len(artists.tracked_artists(artists.load_artists())))
        ev_uids = {e["uid"] for e in exported["events"]}
        fd_uids = {f["uid"] for f in exported["feeds"]}
        self.assertIn("cloud-old-1", ev_uids)
        self.assertIn("manual-local-1", ev_uids)
        self.assertNotIn("manual-deleted-9", ev_uids)
        self.assertIn("xhsb-local-99", fd_uids)
        self.assertEqual(summary["artists"], len(artists.tracked_artists(artists.load_artists())))
        feeds_dir = export_static.DOCS_DIR / "calendars"
        self.assertEqual(len(list(feeds_dir.glob("*.ics"))), summary["calendars"])
        self.assertIn("cloud-old-1@withyuan", (feeds_dir / "group-sgqt-10.ics").read_text(encoding="utf-8"))
        self.assertNotIn("manual-local-1", (feeds_dir / "all.ics").read_text(encoding="utf-8"))

    def test_only_a_recent_successful_public_snapshot_skips_a_scheduled_sync(self):
        status = {"sources_ok": 3, "fetched_total": 100, "synced_at": "2026-12-26 09:58"}
        data = {"artists": [{}], "feeds": [{}], "events": [], "sync": status}
        with mock.patch.object(export_static, "_fetch_remote_site_data", return_value=data) as fetch:
            self.assertTrue(export_static.site_is_current(datetime(2026, 12, 26, 10, 22)))
            fetch.assert_called_once_with(fallback=False)
            self.assertFalse(export_static.site_is_current(datetime(2026, 12, 26, 10, 23)))
            self.assertFalse(export_static.site_is_current(datetime(2026, 12, 26, 9, 57)))
            for invalid in (None, {}, {**data, "sync": {**status, "fetched_total": 0}},
                            {**data, "sync": {**status, "synced_at": "invalid"}}):
                fetch.return_value = invalid
                self.assertFalse(export_static.site_is_current(datetime(2026, 12, 26, 10, 5)))

    def test_failed_or_empty_sync_preserves_previous_export_and_timestamp(self):
        db.init_db()
        previous = {"synced_at": "2026-12-26 09:58"}
        db.set_last_sync(previous)
        export_static.DOCS_DATA_DIR.mkdir(parents=True)
        snapshot = export_static.DOCS_DATA_DIR / "site-data.json"
        original = json.dumps({"sync": previous})
        snapshot.write_text(original, encoding="utf-8")

        def empty_sync(include_xhs):
            result = {"synced_at": "2026-12-26 15:43", "fetched_total": 0, "sources_ok": ok,
                      "sources_total": 2, "sources": {"rss": {"ok": False, "error": "SECRET"}}}
            db.set_last_sync(result)
            return result

        for ok in (0, 2):
            with self.subTest(ok=ok), mock.patch.object(export_static, "run_sync", side_effect=empty_sync):
                with self.assertRaisesRegex(RuntimeError, f"sources {ok}/2") as error:
                    export_static.export(do_sync=True, hydrate=False)
                self.assertNotIn("SECRET", str(error.exception))
                self.assertEqual(db.get_last_sync(), previous)
                self.assertEqual(snapshot.read_text(encoding="utf-8"), original)
                self.assertFalse((export_static.DOCS_DIR / "index.html").exists())

    def test_partial_sync_with_no_new_items_publishes_safe_stats(self):
        result = {
            "synced_at": "2026-12-26 15:43", "sources_ok": 1, "sources_total": 2,
            "fetched_total": 8, "new_feeds": 0, "new_events": 0,
            "sources": {"rss": {"ok": False, "error": "SECRET", "status": "SECRET"},
                        "maoyan": {"ok": True, "count": 8, "status": "fallback"}},
        }
        with mock.patch.object(export_static, "run_sync", return_value=result):
            summary = export_static.export(do_sync=True, hydrate=False)
        content = (export_static.DOCS_DATA_DIR / "site-data.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(content)["sync"]["synced_at"], result["synced_at"])
        self.assertEqual(summary["sync"]["fetched_total"], 8)
        self.assertNotIn("sources", summary["sync"])
        self.assertNotIn("SECRET", content + json.dumps(summary))
        self.assertEqual(json.loads(content)["sync"]["sources"]["maoyan"]["status"], "fallback")

    def test_first_deployment_seeds_only_new_artist_public_data(self):
        db.init_db()
        prior = {"artists": [{"id": "zhangyuan"}]}
        feed = {"artist_id": "maoxiaotong", "uid": "mxt", "title": "新剧", "content": "新剧开播"}
        event = {"artist_id": "huangzihongfan", "uid": "hzhf", "title": "演唱会", "event_date": "2027-01-09"}
        export_static.DOCS_DATA_DIR.mkdir(parents=True)
        (export_static.DOCS_DATA_DIR / "site-data.json").write_text(json.dumps({
            "events": [event, dict(event, uid="private", is_manual=1)],
            "feeds": [feed, dict(feed, uid="previous", artist_id="zhangyuan")],
        }), encoding="utf-8")
        export_static._seed_new_artists(prior)
        self.assertEqual([e["uid"] for e in db.list_events(artist_id="huangzihongfan")], ["hzhf"])
        self.assertIn("mxt", [f["uid"] for f in db.list_feeds()])
        self.assertNotIn("previous", [f["uid"] for f in db.list_feeds()])

    def test_server_endpoints_and_cookie_isolation(self):
        db.init_db()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.WithYUANHandler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(f"{base}/api/artists") as r:
                arts_resp = json.loads(r.read().decode("utf-8"))
            self.assertEqual(len(arts_resp["artists"]), len(artists.tracked_artists(artists.load_artists())))

            # Save cookie via /api/settings — response MUST NOT echo plaintext cookies!
            req = urllib.request.Request(
                f"{base}/api/settings",
                data=json.dumps({"weibo_cookie": "PRIVATE_SUB_999", "refresh_interval_minutes": 20}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as r:
                self.assertEqual(r.status, 200)
                post_body = r.read().decode("utf-8")
                self.assertNotIn("PRIVATE_SUB_999", post_body)

            with urllib.request.urlopen(f"{base}/api/settings") as r:
                get_body = r.read().decode("utf-8")
                self.assertNotIn("PRIVATE_SUB_999", get_body)
                get_cfg = json.loads(get_body)
                self.assertTrue(get_cfg["has_weibo_cookie"])

            # Existing account update MUST reject javascript: URLs
            req_xss = urllib.request.Request(
                f"{base}/api/artists/config",
                data=json.dumps(
                    {
                        "account_updates": [
                            {
                                "artist_id": "suxing",
                                "account_id": "xhs-sx-self",
                                "url": "javascript:alert(1)",
                            }
                        ]
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_xss) as r:
                self.assertEqual(r.status, 200)
            self.assertNotIn("javascript:", artists.ARTISTS_PATH.read_text(encoding="utf-8"))

            # Update non-secret artist config via /api/artists/config
            req2 = urllib.request.Request(
                f"{base}/api/artists/config",
                data=json.dumps(
                    {
                        "enabled_map": {"wangyiheng": False},
                        "account_updates": [
                            {
                                "artist_id": "suxing",
                                "name": "苏醒周边快闪",
                                "platform": "商城",
                                "role": "商城",
                                "url": "https://shop.example.com/suxing",
                                "sync_mode": "direct_link",
                            }
                        ],
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req2) as r:
                cfg_resp = json.loads(r.read().decode("utf-8"))
            self.assertEqual(cfg_resp["status"], "ok")

            artists_raw = artists.ARTISTS_PATH.read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE_SUB_999", artists_raw)
            self.assertIn("苏醒周边快闪", artists_raw)

            # Filtered ICS endpoint
            with urllib.request.urlopen(f"{base}/api/calendar.ics?artist=zhangyuan&reminder=60") as r:
                ics_text = r.read().decode("utf-8")
            self.assertIn("BEGIN:VCALENDAR", ics_text)
            self.assertIn("TRIGGER:-PT1H", ics_text)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
