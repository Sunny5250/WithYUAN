"""Tests for SQLite migration, multi-artist dedup, enrichment, and snapshot hydration."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import db


class TestDBUpgrade(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.orig_db_path = db.DB_PATH
        self.orig_data_dir = db.DATA_DIR
        db.DATA_DIR = self.tmp
        db.DB_PATH = self.tmp / "test.db"

    def tearDown(self):
        db.DB_PATH = self.orig_db_path
        db.DATA_DIR = self.orig_data_dir
        self._td.cleanup()

    def test_migrates_legacy_v1_database_without_data_loss(self):
        # Create a legacy v1 schema with existing rows
        conn = sqlite3.connect(str(db.DB_PATH))
        conn.execute(
            """
            CREATE TABLE events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '动态',
                event_date TEXT NOT NULL,
                event_time TEXT DEFAULT '',
                end_date TEXT DEFAULT '',
                city TEXT DEFAULT '',
                venue TEXT DEFAULT '',
                price_info TEXT DEFAULT '',
                ticket_url TEXT DEFAULT '',
                source_platform TEXT DEFAULT '微博',
                source_name TEXT DEFAULT '',
                source_url TEXT DEFAULT '',
                description TEXT DEFAULT '',
                is_featured INTEGER DEFAULT 0,
                is_manual INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE feeds (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid TEXT UNIQUE NOT NULL,
                platform TEXT NOT NULL,
                author TEXT DEFAULT '',
                title TEXT DEFAULT '',
                content TEXT NOT NULL,
                url TEXT DEFAULT '',
                published_at TEXT NOT NULL,
                tags TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute(
            "INSERT INTO events (uid, title, category, event_date, is_manual) VALUES (?, ?, ?, ?, ?)",
            ("legacy-merch-1", "呆呆鸟限定盲盒预售", "周边", "2026-12-28", 1),
        )
        conn.commit()
        conn.close()

        db.init_db()

        evs = db.list_events(artist_id="zhangyuan")
        legacy = [e for e in evs if e["uid"] == "legacy-merch-1"]
        self.assertEqual(len(legacy), 1)
        self.assertEqual(legacy[0]["group_name"], "0713")
        self.assertEqual(legacy[0]["artist_id"], "zhangyuan")
        self.assertEqual(legacy[0]["category"], "周边预售")
        self.assertIn("zhangyuan", legacy[0]["artists"])

    def test_old_parsed_fields_are_corrected_on_read_but_manual_records_are_untouched(self):
        db.init_db()
        legacy = {
            "uid": "ev-legacy",
            "title": "开票时间是 01月05日，12",
            "description": "开票时间是 01月05日，12:00！活动时间 10:00-22:00",
            "event_date": "2027-01-05",
            "category": "开票",
            "sale_status": "售票中",
            "price_info": "00-22 元",
        }
        db.hydrate_from_site_data({"events": [legacy, dict(legacy, uid="ev-manual", is_manual=1)]})
        events = {e["uid"]: e for e in db.list_events()}
        corrected = db.get_event(events["ev-legacy"]["id"])
        self.assertEqual(corrected, events["ev-legacy"])
        self.assertEqual(corrected["price_info"], "")
        self.assertEqual(corrected["event_time"], "12:00")
        self.assertEqual(corrected["sale_status"], "开票提醒")
        self.assertEqual(events["ev-manual"]["price_info"], "00-22 元")
        self.assertEqual(events["ev-manual"]["sale_status"], "售票中")

    def test_year_end_correction_deduplicates_future_syncs_and_keeps_uid(self):
        db.init_db()
        legacy = {
            "uid": "ev-old-gala", "title": "王铮亮跨年晚会", "category": "演出",
            "description": "2026再出发，去往2027新的旅程！12月31日19:30",
            "artist_id": "wangzhengliang", "event_date": "2027-12-31",
        }
        db.hydrate_from_site_data({"events": [legacy]})
        current = dict(legacy, uid="ev-new-gala", event_date="2026-12-31")
        self.assertFalse(db.upsert_event(current))
        # Also reproduce an older local database before migration.
        conn = db.get_conn()
        conn.execute("UPDATE events SET event_date = '2027-12-31' WHERE uid = 'ev-old-gala'")
        conn.commit()
        conn.close()
        db.init_db()
        self.assertFalse(db.upsert_event(current))
        events = db.list_events(artist_id="wangzhengliang")
        self.assertEqual([(e["uid"], e["event_date"]) for e in events], [("ev-old-gala", "2026-12-31")])

    def test_sort_order_uses_recovered_opening_time(self):
        db.init_db()
        common = {"event_date": "2027-01-05", "category": "开票", "priority": 2, "artist_id": "suxing"}
        db.upsert_event(dict(common, uid="ev-later", title="开票时间是 01月05日，12:00"))
        db.upsert_event(dict(common, uid="ev-earlier", title="上午开票", event_time="10:00"))
        events = db.list_events(artist_id="suxing")
        self.assertEqual([e["event_time"] for e in events], ["10:00", "12:00"])

    def test_multiday_maoyan_event_time_only_comes_from_the_show_listing(self):
        db.init_db()
        show = {
            "uid": "maoyan-519105", "source_platform": "猫眼", "title": "陈楚生跨年演唱会",
            "artist_id": "chenchusheng", "city": "汕头", "category": "开票",
            "event_date": "2026-12-31", "end_date": "2027-01-01", "event_time": "13:00",
            "description": "关联艺人：陈楚生｜时间：2026.12.31 / 2027.01.01｜状态：售票中",
        }
        db.hydrate_from_site_data({"events": [show]})
        event = db.list_events(artist_id="chenchusheng")[0]
        self.assertEqual(event["event_time"], "")
        self.assertFalse(db.upsert_event(dict(show, uid="ev-post", source_platform="微博", end_date="")))
        self.assertEqual(db.get_event(event["id"])["event_time"], "")
        updated = dict(show, event_time="19:30", description="关联艺人：陈楚生｜时间：2026.12.31 19:30 / 2027.01.01｜状态：售票中")
        self.assertFalse(db.upsert_event(updated))
        self.assertEqual(db.get_event(event["id"])["event_time"], "19:30")
        for changes in ({"event_date": "2026-12-30"}, {"end_date": "2027-01-02"}, {"end_date": ""}):
            with self.subTest(changes=changes):
                db.upsert_event(dict(updated, event_time="20:30", description="不同场期", **changes))
                unchanged = db.get_event(event["id"])
                self.assertEqual(unchanged["event_time"], "19:30")
                self.assertEqual(unchanged["description"], updated["description"])

    def test_rescheduled_maoyan_listing_does_not_supply_time_for_old_date(self):
        db.init_db()
        show = {
            "uid": "maoyan-single", "source_platform": "猫眼", "title": "演唱会",
            "artist_id": "chenchusheng", "event_date": "2027-02-01", "event_time": "",
        }
        db.upsert_event(show)
        db.upsert_event(dict(show, event_date="2027-02-02", event_time="18:00"))
        self.assertEqual(db.list_events(artist_id="chenchusheng")[0]["event_time"], "")

    def test_maoyan_verified_reschedule_updates_day_and_clock_atomically(self):
        db.init_db()
        listing = {"uid": "maoyan-884", "source_platform": "猫眼", "title": "张远巡演",
                   "event_date": "2027-04-05", "event_time": "15:30", "sale_status": "缺货登记",
                   "artist_id": "zhangyuan", "ticket_url": "https://show.maoyan.com/qqw#/detail/884"}
        self.assertTrue(db.upsert_event(listing))
        updated = dict(listing, event_date="2027-04-07", event_time="20:00", sale_status="售票中")
        self.assertFalse(db.upsert_event(updated))
        shows = [r for r in db.list_events() if r["uid"] == listing["uid"]]
        self.assertEqual(len(shows), 1)
        self.assertEqual((shows[0]["event_date"], shows[0]["event_time"], shows[0]["sale_status"]),
                         ("2027-04-07", "20:00", "售票中"))

    def test_merged_maoyan_project_moves_without_losing_favourite(self):
        db.init_db()
        old = dict(uid="ev-original", title="演唱会旧场次", category="演出", event_date="2027-03-02",
                   source_platform="微博", source_name="张远工作室", source_url="https://www.sina.cn/media/6297785592",
                   ticket_url="https://show.maoyan.com/qqw#/detail/123?old=1", sale_status="缺货登记", city="北京")
        updated = dict(old, uid="maoyan-123", source_platform="猫眼", title="演唱会新场次", event_date="2027-04-07",
                       event_time="19:30", ticket_url="https://show.maoyan.com/qqw#/detail/123", sale_status="售票中")
        self.assertTrue(db.upsert_event(old))
        new_poll = dict(updated, event_date=old["event_date"], event_time="")
        self.assertFalse(db.upsert_event(new_poll))
        self.assertEqual(next(r["title"] for r in db.list_events() if r["uid"] == old["uid"]), old["title"])
        self.assertFalse(db.upsert_event(updated))
        items = [row for row in db.list_events() if row["uid"] in ("maoyan-123", "ev-original")]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["uid"], "ev-original")
        self.assertEqual(items[0]["event_date"], "2027-04-07")
        self.assertEqual(items[0]["sale_status"], "售票中")
        self.assertEqual(items[0]["source_url"], old["source_url"])

    def test_batch_keeps_existing_feed_uid_and_rolls_back_on_write_failure(self):
        db.init_db()
        post = dict(uid="sina-old", author="张远工作室", platform="微博", published_at="2027-01-01 09:00",
                    content="18 Pro 这里是原始正文", url="https://www.sina.cn/news/detail/4321.html")
        db.upsert_feed(post)
        db.upsert_batch([], [dict(post, uid="sina-new", content="这里是原始正文")])
        rows = [row for row in db.list_feeds() if row["url"] == post["url"]]
        self.assertEqual([(r["uid"], r["content"]) for r in rows], [("sina-old", "这里是原始正文")])
        valid = dict(uid="ev-batched", title="第一批活动", event_date="2027-02-28")
        invalid = dict(valid, uid="ev-invalid", event_date="2027-02-29")
        self.assertEqual(db.hydrate_from_site_data(dict(events=[invalid])), {"events": 0, "feeds": 0})
        with self.assertRaises(KeyError):
            db.upsert_batch([valid], [{"uid": "missing-content"}])
        self.assertNotIn(valid["uid"], [row["uid"] for row in db.list_events()])

    def test_retired_sale_windows_only_available_to_old_bookmarks(self):
        db.init_db()
        for day, status in (("2026-12-29", "优先购"), ("2026-12-30", "正式预售")):
            db.upsert_event(dict(uid=f"seed-{day}-zhuoyuan-guangzhou", artist_id="zhuoyuan",
                artist_name="卓沅", title="广州站 · " + status, category="开票", event_date=day,
                event_time="11:16", sale_status=status, source_platform="票务",
                source_url="https://www.sina.cn/news/detail/5379992514987937.html"))
        db.init_db()
        self.assertEqual(db.list_events(artist_id="zhuoyuan"), [])
        drops = db.list_events(archived=True)
        self.assertEqual([(r["event_date"], r["event_time"], r["sale_status"]) for r in drops],
                         [("2026-12-29", "11:16", "优先购"), ("2026-12-30", "11:16", "正式预售")])
        for drop in drops:
            self.assertEqual(drop["source_url"], "https://www.sina.cn/news/detail/5379992514987937.html")
            self.assertFalse(drop["ticket_url"])

    def test_old_personal_posts_do_not_crowd_out_group_sources(self):
        db.init_db()
        shared = dict(artist_id="sgqt", artist_name="十个勤天", group_name="十个勤天", platform="微博", content="动态")
        db.upsert_feed(dict(shared, uid="official", published_at="2028-01-02 11:11", title="十个勤天团专",
                            author="展开一天专辑官博", artists=["lihao", "zhuoyuan", "sgqt"]))
        db.upsert_feed(dict(shared, uid="personal", published_at="2028-01-03 11:11", artist_id="lihao",
                            author="种地吧李昊", title="个人动态", artists=["lihao", "sgqt"]))
        db.upsert_feed(dict(shared, uid="news-member", published_at="2028-01-04 11:11", platform="新闻",
                            title="“十个勤天”成员卓沅巡回演唱会", artists=["zhuoyuan", "sgqt"]))
        db.upsert_feed(dict(shared, uid="news-handle", published_at="2028-01-04 12:11", platform="新闻",
                            title="何浩楠超话 @种地吧何浩楠", artists=["hehaonan", "sgqt"]))
        posts = db.list_feeds(limit=1)
        self.assertEqual([(p["uid"], p["artists"]) for p in posts], [("official", ["sgqt"])])
        self.assertEqual(db.list_feeds(artist_id="sgqt"), posts)

    def test_mixed_listing_retains_other_artists_and_manual_records_are_untouched(self):
        db.init_db()
        db.upsert_event(dict(uid="mixed", title="跨年晚会", category="演出", event_date="2027-01-01",
            artist_id="sgqt", artist_name="十个勤天", source_platform="猫眼",
            artists=["lihao","zhuoyuan","zhaoyibo","tianxiwei"], group_name="跨团",
            description="关联艺人：李昊、卓沅、赵一博、田曦薇｜时间：2027-01-01"))
        db.upsert_event(dict(uid="own", title="个人笔记", category="活动", event_date="2027-01-09",
            artist_id="lihao", artist_name="李昊", artists=["lihao"], is_manual=1))
        event = db.list_events(artist_id="tianxiwei")[0]
        self.assertEqual(event["artist_name"], "田曦薇")
        self.assertEqual(event["artists"], ["tianxiwei"])
        self.assertEqual(event["description"], "关联艺人：田曦薇｜时间：2027-01-01")
        self.assertEqual(db.list_events(artist_id="sgqt"), [])
        self.assertEqual([r["uid"] for r in db.list_events(artist_id="lihao")], ["own"])

    def test_same_day_sale_and_two_performances_stay_separate_after_hydration(self):
        db.init_db()
        common = {"uid": "ev-same-prefix", "artist_id": "zhangyuan", "title": "张远巡演",
                  "source_url": "https://example.org/program",
                  "event_date": "2027-04-05", "source_platform": "微博", "city": "广州"}
        batch = [dict(common, event_time=t, category=c) for t, c in (
            ("10:00", "开票"), ("14:00", "演出"), ("19:30", "演出"))]
        for _ in range(2):
            db.hydrate_from_site_data({"events": batch})
        rows = [r for r in db.list_events() if r["event_date"] == common["event_date"]]
        self.assertEqual([r["event_time"] for r in rows], ["10:00", "14:00", "19:30"])
        self.assertEqual(len({r["uid"] for r in rows}), 3)

    def test_feed_link_repair_ticket_updates_and_dated_video(self):
        db.init_db()
        post = {"uid": "sina-123", "platform": "微博", "category": "活动",
                "url": "https://www.sina.cn/news/detail/1.html", "content": "开票时间变更",
                "published_at": "2027-01-01 09:00"}
        db.upsert_feed(post)
        fixed = dict(post, url="https://www.sina.cn/news/detail/2.html",
                     video_url="https://example.org/post.webm")
        db.upsert_feed(fixed)
        db.upsert_feed(dict(fixed, uid="sina-music", category="音乐"))
        item = dict(post, uid="feed-maoyan-940", platform="猫眼")
        db.upsert_feed(item)
        db.upsert_feed(dict(item, published_at="2027-01-01 10:00"))
        first = {fd["uid"]: fd for fd in db.list_feeds()}
        self.assertEqual(first["sina-123"]["url"], fixed["url"])
        self.assertEqual(first["sina-123"]["video_url"], fixed["video_url"])
        self.assertFalse(first["sina-music"]["video_url"])
        self.assertEqual(first[item["uid"]]["published_at"], item["published_at"])
        db.upsert_feed(dict(item, title="缺货登记", content="本场缺货", published_at="2027-01-01 11:00"))
        current = {fd["uid"]: fd for fd in db.list_feeds()}[item["uid"]]
        self.assertEqual((current["title"], current["published_at"]), ("缺货登记", "2027-01-01 11:00"))

    def test_balanced_export_keeps_one_recent_music_entry(self):
        feeds = [dict(uid=str(i), artist_id="a", published_at=f"2026-12-{i:02}", priority=2) for i in range(4, 1, -1)]
        feeds.append(dict(uid="music", artist_id="a", account_role="音乐", published_at="2026-11-01"))
        selected = db.select_balanced_feeds(feeds, limit=2, min_per_artist=2)
        self.assertEqual([row["uid"] for row in selected], ["4", "music"])

    def test_same_day_different_artists_do_not_collide_and_maoyan_enriches(self):
        db.init_db()
        ev_zy = {
            "uid": "ev-zy-spring",
            "title": "春日巡演特别场",
            "category": "演出",
            "event_date": "2027-03-15",
            "event_time": "19:30",
            "city": "杭州",
            "venue": "奥体中心体育场",
            "group_name": "0713",
            "artist_id": "zhangyuan",
            "artist_name": "张远",
            "artists": ["zhangyuan"],
            "source_platform": "微博",
            "priority": 1,
        }
        ev_ccs = {
            "uid": "ev-ccs-spring",
            "title": "春日巡演特别场",
            "category": "演出",
            "event_date": "2027-03-15",
            "event_time": "19:30",
            "city": "汕头",
            "venue": "汕头体育中心",
            "group_name": "0713",
            "artist_id": "chenchusheng",
            "artist_name": "陈楚生",
            "artists": ["chenchusheng"],
            "source_platform": "猫眼",
            "price_info": "310-1388 元",
            "ticket_url": "https://show.maoyan.com/qqw#/detail/519105",
            "action_url": "https://show.maoyan.com/qqw#/detail/519105",
            "sale_status": "售票中",
            "priority": 2,
        }
        self.assertTrue(db.upsert_event(ev_zy))
        self.assertTrue(db.upsert_event(ev_ccs))

        # Both distinct artists must exist on 2027-03-15
        ccs_list = db.list_events(artist_id="chenchusheng")
        self.assertEqual(len(ccs_list), 1)
        self.assertEqual(ccs_list[0]["city"], "汕头")

        # Enriching same artist + same date + same city from Maoyan merges metadata instead of duplicating
        ev_zy_maoyan = {
            "uid": "maoyan-999001",
            "title": "「远行」张远2027杭州演唱会",
            "category": "开票",
            "event_date": "2027-03-15",
            "event_time": "19:30",
            "city": "杭州",
            "venue": "杭州奥体中心大莲花体育场",
            "price_info": "380-1280 元",
            "ticket_url": "https://show.maoyan.com/qqw#/detail/999001",
            "action_url": "https://show.maoyan.com/qqw#/detail/999001",
            "cover_url": "https://p0.pipi.cn/poster.png",
            "sale_status": "售票中",
            "group_name": "0713",
            "artist_id": "zhangyuan",
            "artist_name": "张远",
            "artists": ["zhangyuan", "suxing"],
            "source_platform": "猫眼",
            "priority": 2,
        }
        self.assertFalse(db.upsert_event(ev_zy_maoyan))

        # Should merge into existing 2027-03-15 Hangzhou Zhang Yuan event and enrich fields
        hz_zy = [e for e in db.list_events(artist_id="zhangyuan") if e["event_date"] == "2027-03-15" and e["city"] == "杭州"]
        self.assertEqual(len(hz_zy), 1)
        self.assertEqual(hz_zy[0]["action_url"], "https://show.maoyan.com/qqw#/detail/999001")
        self.assertEqual(hz_zy[0]["cover_url"], "https://p0.pipi.cn/poster.png")
        self.assertEqual(hz_zy[0]["sale_status"], "售票中")
        self.assertIn("suxing", hz_zy[0]["artists"])

        # Multi-artist filter: querying suxing finds the co-appearance event too!
        sx_evs = db.list_events(artist_id="suxing")
        self.assertTrue(any(e["city"] == "杭州" and e["event_date"] == "2027-03-15" for e in sx_evs))

    def test_local_snapshot_and_hydration_preserve_xhs_and_deletions_without_cookies(self):
        db.init_db()
        db.save_settings({"weibo_cookie": "SECRET_SUB_COOKIE_12345"})

        # Add local XHS feed + two manual events, then delete one
        db.upsert_feed(
            {
                "uid": "xhsb-note-001",
                "platform": "小红书",
                "category": "路演",
                "author": "前方路演速报",
                "title": "十个勤天杭州线下路演时间公布",
                "content": "十个勤天杭州线下路演时间公布",
                "url": "https://www.xiaohongshu.com/explore/abc",
                "published_at": "2026-12-25 14:00",
                "group_name": "十个勤天",
                "artist_id": "sgqt",
                "artist_name": "十个勤天",
                "artists": ["sgqt"],
                "priority": 1,
            }
        )
        db.upsert_event(
            {
                "uid": "manual-keep-1",
                "title": "苏醒成都路演签售",
                "category": "路演",
                "event_date": "2027-01-12",
                "city": "成都",
                "group_name": "0713",
                "artist_id": "suxing",
                "artist_name": "苏醒",
                "artists": ["suxing"],
                "is_manual": 1,
                "priority": 1,
            }
        )
        db.upsert_event(
            {
                "uid": "manual-del-1",
                "title": "误填日程待删",
                "category": "活动",
                "event_date": "2027-01-18",
                "city": "北京",
                "group_name": "0713",
                "artist_id": "luhu",
                "artist_name": "陆虎",
                "artists": ["luhu"],
                "is_manual": 1,
            }
        )
        del_row = [e for e in db.list_events() if e["uid"] == "manual-del-1"][0]
        self.assertTrue(db.delete_event(del_row["id"]))

        snap_path = self.tmp / "local-snapshot.json"
        db.export_local_snapshot(snap_path)
        snap_text = snap_path.read_text(encoding="utf-8")
        self.assertNotIn("SECRET_SUB_COOKIE_12345", snap_text)

        # Simulate stateless CI: brand new DB hydrated with stale site-data (still containing deleted manual event!)
        stale_site_data = {
            "events": [
                {
                    "uid": "cloud-hist-1",
                    "title": "十个勤天跨年演唱会",
                    "category": "演出",
                    "event_date": "2026-12-31",
                    "city": "广州",
                    "group_name": "十个勤天",
                    "artist_id": "sgqt",
                    "artist_name": "十个勤天",
                    "artists": ["sgqt"],
                    "is_manual": 0,
                },
                {
                    "uid": "manual-del-1",
                    "title": "误填日程待删",
                    "category": "活动",
                    "event_date": "2027-01-18",
                    "city": "北京",
                    "group_name": "0713",
                    "artist_id": "luhu",
                    "artist_name": "陆虎",
                    "artists": ["luhu"],
                    "is_manual": 1,
                },
            ],
            "feeds": [],
        }

        db.DB_PATH = self.tmp / "ci_fresh.db"
        db.init_db()
        db.hydrate_from_site_data(stale_site_data)
        db.import_local_snapshot(snap_path)

        all_ev_uids = {e["uid"] for e in db.list_events()}
        all_fd_uids = {f["uid"] for f in db.list_feeds()}
        self.assertIn("cloud-hist-1", all_ev_uids)
        self.assertIn("manual-keep-1", all_ev_uids)
        self.assertNotIn("manual-del-1", all_ev_uids)
        self.assertIn("xhsb-note-001", all_fd_uids)

    def test_maoyan_overwrites_sina_action_url_and_manual_events_not_dropped_and_tombstones_hold(self):
        db.init_db()
        # 1. Existing Weibo event with sina action_url gets overwritten by Maoyan ticket URL
        self.assertTrue(
            db.upsert_event(
                {
                    "uid": "wb-show-1",
                    "title": "苏醒杭州演唱会",
                    "category": "演出",
                    "event_date": "2027-04-01",
                    "city": "杭州",
                    "action_url": "https://www.sina.cn/news/detail/123.html",
                    "source_platform": "微博",
                    "group_name": "0713",
                    "artist_id": "suxing",
                    "artist_name": "苏醒",
                    "artists": ["suxing"],
                }
            )
        )
        db.upsert_event(
            {
                "uid": "maoyan-777",
                "title": "苏醒巡回演唱会杭州站",
                "category": "开票",
                "event_date": "2027-04-01",
                "city": "杭州",
                "ticket_url": "https://show.maoyan.com/qqw#/detail/777",
                "action_url": "https://show.maoyan.com/qqw#/detail/777",
                "sale_status": "售票中",
                "source_platform": "猫眼",
                "group_name": "0713",
                "artist_id": "suxing",
                "artist_name": "苏醒",
                "artists": ["suxing"],
                "priority": 2,
            }
        )
        sx = [e for e in db.list_events(artist_id="suxing") if e["event_date"] == "2027-04-01"]
        self.assertEqual(len(sx), 1)
        self.assertEqual(sx[0]["action_url"], "https://show.maoyan.com/qqw#/detail/777")

        # 2. Manual event on same day/city is NOT silently dropped
        self.assertTrue(
            db.upsert_event(
                {
                    "uid": "manual-sx-hz-note",
                    "title": "苏醒杭州站个人抢票提醒",
                    "category": "开票",
                    "event_date": "2027-04-01",
                    "city": "杭州",
                    "group_name": "0713",
                    "artist_id": "suxing",
                    "artist_name": "苏醒",
                    "artists": ["suxing"],
                    "is_manual": 1,
                }
            )
        )
        sx_after = [e for e in db.list_events(artist_id="suxing") if e["event_date"] == "2027-04-01"]
        self.assertEqual(len(sx_after), 2)

        # 3. Deleted non-manual event does NOT resurrect on next upsert_event
        self.assertTrue(db.delete_event(sx[0]["id"]))
        self.assertFalse(
            db.upsert_event(
                {
                    "uid": "wb-show-1",
                    "title": "苏醒杭州演唱会",
                    "category": "演出",
                    "event_date": "2027-04-01",
                    "city": "杭州",
                    "group_name": "0713",
                    "artist_id": "suxing",
                    "artist_name": "苏醒",
                    "artists": ["suxing"],
                }
            )
        )
        self.assertNotIn("wb-show-1", {e["uid"] for e in db.list_events()})


if __name__ == "__main__":
    unittest.main()
