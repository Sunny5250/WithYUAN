"""Tests for multi-artist attribution, noise disambiguation, and priority scoring."""

from __future__ import annotations

import unittest

import parser


class TestMultiArtistParser(unittest.TestCase):
    def test_luhu_automotive_disambiguation(self):
        self.assertTrue(parser.is_noise_for_artist("2026款路虎揽胜极光SUV试驾降价5万", "luhu"))
        self.assertTrue(parser.is_noise_for_artist("陆虎卫士越野车4S店优惠活动", "luhu"))
        self.assertFalse(parser.is_noise_for_artist("陆虎《像你这样的朋友》2027巡演成都站开票", "luhu"))
        self.assertFalse(parser.is_noise_for_artist("陆虎ING官宣深圳WTCC音乐嘉年华演出", "luhu"))

    def test_match_artists_single_multi_and_cross_group(self):
        grp, aid, aname, ids = parser.match_artists("张远、苏醒、陆虎合体亮相音乐节")
        self.assertEqual(grp, "0713")
        self.assertEqual(set(ids), {"zhangyuan", "suxing", "luhu"})

        grp2, aid2, aname2, ids2 = parser.match_artists("十个勤天四周年限定礼盒周边预售开启")
        self.assertEqual(grp2, "十个勤天")
        self.assertEqual(aid2, "sgqt")
        self.assertIn("sgqt", ids2)

        grp3, aid3, aname3, ids3 = parser.match_artists("张远与蒋敦豪、卓沅同台跨年晚会")
        self.assertEqual(grp3, "跨团")
        self.assertEqual(set(ids3), {"zhangyuan", "jiangdunhao", "zhuoyuan"})

    def test_classify_category_and_priority(self):
        self.assertEqual(parser.classify_category("卓沅广州演唱会12月28日12:00正式开票"), "开票")
        self.assertEqual(parser.compute_priority("开票", "12月28日正式开票"), 2)

        self.assertEqual(parser.classify_category("十个勤天官方限定周边礼盒12月26日开启预售"), "周边预售")
        self.assertEqual(parser.compute_priority("周边预售", "限定周边礼盒开启预售"), 2)

        self.assertEqual(parser.classify_category("陈少熙新片成都路演见面会时间公布"), "路演")
        self.assertEqual(parser.compute_priority("路演", "成都路演见面会"), 1)

        self.assertEqual(parser.classify_category("苏醒品牌快闪线下活动打卡攻略"), "活动")
        self.assertEqual(parser.compute_priority("活动", "快闪线下活动"), 1)

        self.assertEqual(parser.classify_category("今日出发图精修写真分享"), "物料")
        self.assertEqual(parser.compute_priority("物料", "出发图精修写真"), 0)

    def test_extract_event_from_feed_for_any_entity(self):
        feed_sgqt = {
            "platform": "微博",
            "author": "十个勤天品宣部",
            "title": "十个勤天四周年周边礼盒12月28日12:00开启预售",
            "content": "十个勤天四周年限定文创周边礼盒将于2026年12月28日12:00在官方商城开启预售，限量发售。",
            "url": "https://www.sina.cn/media/4014073302",
            "published_at": "2026-12-25 10:00",
            "artist_id": "sgqt",
            "artist_name": "十个勤天",
            "group_name": "十个勤天",
            "artists": ["sgqt"],
        }
        ev = parser.extract_event_from_feed(feed_sgqt)
        self.assertIsNotNone(ev)
        self.assertEqual(ev["category"], "周边预售")
        self.assertEqual(ev["event_date"], "2026-12-28")
        self.assertEqual(ev["event_time"], "12:00")
        self.assertEqual(ev["group_name"], "十个勤天")
        self.assertEqual(ev["artist_id"], "sgqt")
        self.assertEqual(ev["priority"], 2)

        feed_roadshow = {
            "platform": "新闻",
            "author": "娱乐快讯",
            "title": "苏醒1月10日杭州路演签售活动官宣",
            "content": "苏醒将于2027年1月10日15:00在杭州举行巡演线下路演见面会活动。",
            "url": "https://example.com/news/1",
            "published_at": "2026-12-25 11:00",
            "artist_id": "suxing",
            "artist_name": "苏醒",
            "group_name": "0713",
            "artists": ["suxing"],
        }
        ev2 = parser.extract_event_from_feed(feed_roadshow)
        self.assertIsNotNone(ev2)
        self.assertEqual(ev2["category"], "路演")
        self.assertEqual(ev2["city"], "杭州")
        self.assertEqual(ev2["event_date"], "2027-01-10")
        self.assertEqual(ev2["priority"], 1)

        # Noise for luhu must return None
        feed_car = {
            "platform": "新闻",
            "author": "汽车之家",
            "title": "路虎揽胜极光2027年1月1日限时发售",
            "content": "陆虎揽胜SUV车型2027年1月1日4S店试驾开售",
            "url": "https://example.com/car",
            "published_at": "2026-12-25 11:00",
            "artist_id": "luhu",
            "artist_name": "陆虎",
            "group_name": "0713",
        }
        self.assertIsNone(parser.extract_event_from_feed(feed_car))


if __name__ == "__main__":
    unittest.main()
