"""Tests for concurrent multi-source fetchers, Maoyan merging, and fault isolation."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import db
import fetchers
import music_catalog
import xhs_browser


class TestMultiSourceFetchers(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.orig_db_path = db.DB_PATH
        self.orig_data_dir = db.DATA_DIR
        db.DATA_DIR = self.tmp
        db.DB_PATH = self.tmp / "test_fetchers.db"
        db.init_db()

    def tearDown(self):
        db.DB_PATH = self.orig_db_path
        db.DATA_DIR = self.orig_data_dir
        self._td.cleanup()

    def test_sgqt_queries_only_group_sources_but_matches_member_names(self):
        roster = [
            {
                "id": aid, "name": name, "group": group, "is_group": aid == "sgqt",
                "netease_artist_id": "123", "news_queries": [name],
                "accounts": [{"id": f"wb-{aid}", "name": name, "platform": "微博", "sina_media_id": "123"}],
            }
            for aid, name, group in [
                ("sgqt", "十个勤天", "十个勤天"),
                ("wangyiheng", "王一珩", "十个勤天"),
                ("zhangyuan", "张远", "0713"),
            ]
        ]
        with mock.patch.object(fetchers.artists_mod, "load_artists", return_value=roster), \
             mock.patch.object(fetchers, "fetch_maoyan_shows", return_value=([], [])) as maoyan, \
             mock.patch.object(fetchers, "fetch_netease_releases", return_value=[]), \
             mock.patch.object(fetchers, "fetch_sina_media", return_value=[]) as sina, \
             mock.patch.object(fetchers, "fetch_news_rss", return_value=[]) as news:
            status = fetchers.run_sync()

        self.assertEqual(set(status["sources"]), {
            "maoyan", "wb-sgqt", "news-sgqt", "ncm-sgqt", "wb-zhangyuan", "news-zhangyuan", "ncm-zhangyuan",
            *(f"channel-{mid}" for mid in fetchers.CHANNELS),
        })
        self.assertEqual({a["id"] for a in maoyan.call_args.args[0]}, {"sgqt", "zhangyuan"})
        for call in sina.call_args_list + news.call_args_list:
            shared = len(call.args) == 5 and call.args[2] is None
            self.assertEqual(call.args[-1], fetchers.artists_mod.tracked_artists(roster) if shared else roster)

    def test_xhs_legacy_sgqt_selections_become_one_group_target(self):
        roster = fetchers.artists_mod.load_artists()
        group = xhs_browser.build_xhs_targets(roster, ["sgqt"])
        self.assertTrue(group)
        for ids in [["wangyiheng"], ["zhuoyuan", "sgqt", "lihao"]]:
            self.assertEqual(xhs_browser.build_xhs_targets(roster, ids), group)
        mixed = xhs_browser.build_xhs_targets(roster, ["zhangyuan", "zhuoyuan"])
        self.assertEqual({target["artist"]["id"] for target in mixed}, {"zhangyuan", "sgqt"})
        disabled = [dict(a, enabled=False) if a["id"] == "sgqt" else a for a in roster]
        self.assertEqual(xhs_browser.build_xhs_targets(disabled, ["zhuoyuan"]), [])

    def test_maoyan_merges_co_appearances_and_filters_irrelevant_categories(self):
        test_artists = [
            {"id": "ligengyun", "name": "李耕耘", "group": "十个勤天", "maoyan_keyword": "李耕耘", "enabled": True},
            {"id": "zhuoyuan", "name": "卓沅", "group": "十个勤天", "maoyan_keyword": "卓沅", "enabled": True},
            {"id": "wangyiheng", "name": "王一珩", "group": "十个勤天", "enabled": True},
        ]

        shared_show = {
            "performanceId": 524947,
            "ticketStatus": 2,
            "categoryId": 1,
            "name": "2026-2027湖南卫视芒果TV跨年演唱会",
            "cityName": "广州",
            "shopName": "海心沙亚运公园",
            "showTimeRange": "2026.12.31 19:30 周四",
            "priceRange": "580-1880",
            "posterUrl": "https://p0.pipi.cn/shared.png",
            "jumpDetailUrl": "https://show.maoyan.com/qqw#/detail/524947?isNewPage=true",
        }
        irrelevant_exhibit = {
            "performanceId": 999888,
            "ticketStatus": 2,
            "categoryId": 5,
            "name": "城市当代插画艺术展",
            "cityName": "北京",
            "shopName": "某美术馆",
            "showTimeRange": "2026.12.30 - 2027.01.20",
            "priceRange": "68",
            "posterUrl": "",
            "jumpDetailUrl": "https://show.maoyan.com/qqw#/detail/999888",
        }

        def fake_get(url, headers=None, timeout=10):
            if "%E6%9D%8E%E8%80%95%E8%80%98" in url:
                return json.dumps({"code": 200, "data": {"performanceVOList": [shared_show, irrelevant_exhibit]}})
            return json.dumps({"code": 200, "data": {"performanceVOList": [shared_show]}})

        with mock.patch.object(fetchers, "_http_get", side_effect=fake_get):
            events, feeds = fetchers.fetch_maoyan_shows(test_artists)

        self.assertEqual(len(events), 1)
        ev = events[0]
        self.assertEqual(ev["event_date"], "2026-12-31")
        self.assertEqual(ev["event_time"], "19:30")
        self.assertEqual(ev["city"], "广州")
        self.assertEqual(ev["sale_status"], "售票中")
        self.assertEqual(ev["priority"], 2)
        self.assertEqual(ev["group_name"], "十个勤天")
        self.assertEqual(set(ev["artists"]), {"ligengyun", "zhuoyuan", "wangyiheng"})
        self.assertIn(ev["artist_id"], ev["artists"])
        self.assertNotEqual(ev["artist_name"], "十个勤天")
        self.assertEqual(ev["action_url"], shared_show["jumpDetailUrl"])
        self.assertEqual(len(feeds), 1)

    def test_netease_releases_filters_recent_and_formats_metadata(self):
        recent_ms = int((datetime.now() - timedelta(days=5)).timestamp() * 1000)
        old_ms = int((datetime.now() - timedelta(days=400)).timestamp() * 1000)
        payload = {
            "code": 200,
            "artist": {"id": 10695, "name": "张远"},
            "hotAlbums": [
                {
                    "id": 98765,
                    "name": "冬日新单曲",
                    "type": "Single",
                    "publishTime": recent_ms,
                    "picUrl": "https://p1.music.126.net/cover.jpg",
                },
                {
                    "id": 11111,
                    "name": "两年前旧专",
                    "type": "Album",
                    "publishTime": old_ms,
                    "picUrl": "https://p1.music.126.net/old.jpg",
                },
            ],
        }
        artist = {"id": "zhangyuan", "name": "张远", "group": "0713", "netease_artist_id": "10695"}
        with mock.patch.object(fetchers, "_http_get", return_value=json.dumps(payload)):
            items = fetchers.fetch_netease_releases(artist)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["platform"], "网易云")
        self.assertEqual(items[0]["category"], "音乐")
        self.assertEqual(items[0]["artist_id"], "zhangyuan")
        self.assertEqual(items[0]["cover_url"], "https://p1.music.126.net/cover.jpg")

    def test_catalog_filters_unknown_owners_and_uncredited_albums(self):
        artist = {"id": "zhangyuan", "name": "张远", "group": "0713", "netease_artist_id": "10695"}
        album = {"id": 123, "name": "其他艺人作品", "publishTime": 1789000000000, "artists": [{"id": 900}]}
        for owner in ({"name": "张远", "id": 999}, {"name": "同名误配", "id": 10695}, {}):
            with self.assertRaises(ValueError):
                music_catalog.netease_works(artist, {"artist": owner, "hotAlbums": [album]})
        data = {"artist": {"name": "张远", "id": 10695}, "hotAlbums": [album]}
        self.assertEqual(music_catalog.netease_works(artist, data), [])

    def test_apple_backup_is_identity_checked_and_cache_not_counted_as_live(self):
        artist = {"id": "zhangyuan", "name": "张远", "group": "0713", "apple_music_id": "100",
                  "netease_artist_id": "10695"}
        other = dict(artist, id="luhu", name="陆虎", apple_music_id="200", netease_artist_id="3793")
        data = {"results": [
            {"wrapperType": "artist", "artistId": 100, "artistName": "张远"},
            {"wrapperType": "collection", "artistId": 100, "collectionId": 345,
             "collectionName": "第一张 - Single", "releaseDate": datetime.now().date().isoformat(),
             "previewUrl": "https://example.invalid/preview"},
            {"wrapperType": "artist", "artistId": 200, "artistName": "陆虎同名"},
            {"wrapperType": "collection", "artistId": 200, "collectionId": 999,
             "collectionName": "错配", "releaseDate": datetime.now().date().isoformat()},
        ]}
        report = {"ncm-zhangyuan": {"ok": False}, "ncm-luhu": {"ok": False}}
        feeds = []
        with mock.patch.object(fetchers, "_http_get", return_value=json.dumps(data)) as request:
            fetchers._music_fallback([artist, other], report, feeds)
        self.assertEqual(request.call_count, 1)
        self.assertIn("lookup?id=100,200", request.call_args.args[0])
        self.assertEqual(len(feeds), 1)
        self.assertEqual(feeds[0]["platform"], "Apple Music")
        self.assertNotIn("preview", str(feeds))
        self.assertEqual(report["apple-zhangyuan"], {"ok": True, "count": 1})
        self.assertFalse(report["ncm-zhangyuan"]["ok"])
        self.assertEqual(report["ncm-zhangyuan"]["status"], "fallback")
        self.assertFalse(report["apple-luhu"]["ok"])
        self.assertEqual(report["ncm-luhu"]["status"], "cached")

    def test_maoyan_open_listing_stock_and_show_dates_are_distinct(self):
        artist = {"id": "yushuxin", "name": "虞书欣", "group": "个人艺人"}
        show = {"categoryId": 1, "name": "虞书欣广州演唱会", "showTimeRange": "2029.01.09 19:30"}
        payload = {"data": {"performanceVOList": [
            dict(show, performanceId=1, ticketStatus=1),
            dict(show, performanceId=2, ticketStatus=2, stockOut=True, stockOutRegister=1),
            dict(show, performanceId=3, ticketStatus=2, stockOut=True, stockOutRegister=0),
        ]}}
        with mock.patch.object(fetchers, "_http_get", return_value=json.dumps(payload)):
            events, _ = fetchers.fetch_maoyan_shows([artist])
        self.assertEqual([e["sale_status"] for e in events], ["即将开票", "缺货登记", "已售罄"])
        self.assertTrue(all(e["category"] == "演出" and e["event_time"] == "19:30" for e in events))

    def test_maoyan_rejects_invalid_intervals_and_unusable_api_payloads(self):
        parse = fetchers._parse_maoyan_time_range
        self.assertEqual(parse("2027.01.09 19:30"), ("2027-01-09", "19:30", ""))
        self.assertEqual(parse("2026.12.31 / 01.01"), ("2026-12-31", "", "2027-01-01"))
        for invalid in ("2027.02.29 19:30", "2027.01.19 / 2027.01.18"):
            self.assertEqual(parse(invalid), ("", "", ""))
        with mock.patch.object(fetchers, "_http_get", return_value='{"code":403}'):
            with self.assertRaises(RuntimeError):
                fetchers.fetch_maoyan_shows([{"id": "luhu", "name": "陆虎", "group": "0713"}])

    def test_news_rss_drops_luhu_car_noise_and_keeps_real_news(self):
        pub_now = datetime.now().strftime("%a, %d %b %Y %H:%M:%S +0800")
        rss_xml = f"""<?xml version="1.0" encoding="utf-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>2026款路虎揽胜极光SUV试驾降价优惠</title>
            <description>陆虎4S店限时试驾降价</description>
            <link>https://example.com/car</link>
            <pubDate>{pub_now}</pubDate>
          </item>
          <item>
            <title>陆虎2027巡演成都路演见面会官宣</title>
            <description>歌手陆虎将于2027年1月15日举行成都路演见面会活动</description>
            <link>https://example.com/luhu-show</link>
            <pubDate>{pub_now}</pubDate>
          </item>
        </channel></rss>"""
        artist = {
            "id": "luhu",
            "name": "陆虎",
            "group": "0713",
            "aliases": ["陆虎", "陆虎ING"],
            "news_queries": ["陆虎 演唱会 OR 路演"],
        }
        with mock.patch.object(fetchers, "_http_get", return_value=rss_xml):
            items = fetchers.fetch_news_rss(artist)

        self.assertEqual(len(items), 1)
        self.assertIn("陆虎2027巡演", items[0]["title"])
        self.assertEqual(items[0]["artist_id"], "luhu")
        self.assertEqual(items[0]["category"], "路演")

    def test_run_sync_isolates_failing_source(self):
        mini_roster = [
            {
                "id": "suxing",
                "name": "苏醒",
                "group": "0713",
                "group_label": "0713 再就业男团",
                "is_group": False,
                "enabled": True,
                "aliases": ["苏醒", "苏醒AllenSu"],
                "maoyan_keyword": "苏醒",
                "netease_artist_id": "",
                "news_queries": [],
                "accounts": [
                    {
                        "id": "wb-sx-self",
                        "platform": "微博",
                        "role": "本人",
                        "name": "苏醒AllenSu",
                        "sina_media_id": "1296241304",
                        "weibo_uid": "1296241304",
                        "sync_mode": "cloud_auto",
                        "enabled": True,
                    }
                ],
            }
        ]
        maoyan_ev = {
            "uid": "maoyan-517055",
            "title": "苏醒·情歌而已 巡回演唱会-深圳站",
            "category": "开票",
            "event_date": "2026-12-26",
            "event_time": "19:00",
            "city": "深圳",
            "venue": "深圳湾体育中心",
            "price_info": "380-1280 元",
            "ticket_url": "https://show.maoyan.com/qqw#/detail/517055",
            "action_url": "https://show.maoyan.com/qqw#/detail/517055",
            "sale_status": "售票中",
            "source_platform": "猫眼",
            "source_name": "猫眼演出",
            "source_url": "https://show.maoyan.com/qqw#/detail/517055",
            "description": "苏醒深圳演唱会",
            "cover_url": "",
            "media_type": "演出",
            "group_name": "0713",
            "artist_id": "suxing",
            "artist_name": "苏醒",
            "artists": ["suxing"],
            "priority": 2,
            "is_featured": 0,
            "is_manual": 0,
        }
        with mock.patch("fetchers.artists_mod.load_artists", return_value=mini_roster), \
             mock.patch.object(fetchers, "fetch_sina_media", side_effect=TimeoutError("sina timeout")), \
             mock.patch.object(fetchers, "fetch_maoyan_shows", return_value=([maoyan_ev], [])):
            status = fetchers.run_sync(include_xhs=False)

        self.assertFalse(status["sources"]["wb-sx-self"]["ok"])
        self.assertTrue(status["sources"]["maoyan"]["ok"])
        self.assertGreaterEqual(status["new_events"], 1)
        evs = db.list_events(artist_id="suxing")
        self.assertEqual(len(evs), 1)

    def test_custom_rss_never_receives_platform_cookies(self):
        urls = [f"https://feeds.example.com/{path}" for path in ("news", "weibo", "xhs")]
        db.save_settings({
            "rsshub_urls": urls,
            "weibo_cookie": "SUB=test",
            "xhs_cookie": "web_session=test",
            "sources": {"maoyan": False, "netease": False, "news_rss": False},
        })
        roster = [{
            "id": "suxing", "name": "苏醒", "group": "0713",
            "accounts": [{"id": "wb-test", "platform": "微博", "name": "苏醒", "weibo_uid": "123"}],
        }]
        rss = "<rss><channel><item><title>苏醒巡演</title></item></channel></rss>"

        def fake_open(req, **kwargs):
            response = mock.MagicMock()
            response.__enter__.return_value = response
            response.headers.get_content_charset.return_value = "utf-8"
            response.read.return_value = ("{}" if req.host == "m.weibo.cn" else rss).encode()
            return response

        with mock.patch.object(fetchers.artists_mod, "load_artists", return_value=roster), \
             mock.patch.object(fetchers.urllib.request, "urlopen", side_effect=fake_open) as opened:
            status = fetchers.run_sync()

        requests = {call.args[0].full_url: call.args[0] for call in opened.call_args_list}
        for index, url in enumerate(urls):
            self.assertIsNone(requests[url].get_header("Cookie"))
            self.assertEqual(status["sources"][f"custom-rss-{index}"]["count"], 1)
        api = next(req for req in requests.values() if req.host == "m.weibo.cn")
        self.assertEqual(api.get_header("Cookie"), "SUB=test")
        self.assertNotIn("Cookie", api.headers)  # urllib only copies these headers on redirects.

    def test_sina_strips_device_prefixes_and_wan_counters_and_rss_surfaces_total_failure(self):
        fake_html = """
        <html><head><title>陆虎ING的微博_新浪新闻</title></head><body>
        <div>2026-12-25 10:00</div>
        <div>来自 虎桔有话说iPhone客户端 跨年演唱会彩排花絮来了！ 1.6万 1.9万 820</div>
        <div>2026-12-24 18:00</div>
        <div>来自 iPhone 18 Pro 明天深圳见大家！ 234 56 1.2万</div>
        </body></html>
        """
        artist = {"id": "luhu", "name": "陆虎", "group": "0713"}
        with mock.patch.object(fetchers, "_http_get", return_value=fake_html):
            items = fetchers.fetch_sina_media("https://www.sina.cn/media/1240959311", "陆虎ING", artist, "本人")
        self.assertEqual(len(items), 2)
        self.assertFalse(items[0]["content"].startswith("来自"))
        self.assertNotIn("1.6万", items[0]["content"])
        self.assertFalse(items[1]["content"].startswith("来自"))
        self.assertNotIn("1.2万", items[1]["content"])

        # News RSS raises when all queries fail (so run_sync marks ok: False)
        luhu_artist = {"id": "luhu", "name": "陆虎", "group": "0713", "aliases": ["陆虎"], "news_queries": ["陆虎 演唱会"]}
        with mock.patch.object(fetchers, "_http_get", side_effect=TimeoutError("network down")):
            with self.assertRaises(RuntimeError):
                fetchers.fetch_news_rss(luhu_artist)

        # RSS rejects javascript: URLs
        bad_rss = '<rss version="2.0"><channel><item><title>恶意</title><link>javascript:alert(1)</link><description>test</description></item></channel></rss>'
        parsed = fetchers._parse_rss_items(bad_rss, "新闻", "https://example.com/rss")
        self.assertEqual(parsed[0]["url"], "https://example.com/rss")


if __name__ == "__main__":
    unittest.main()
