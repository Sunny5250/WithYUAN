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

    def test_pinned_old_post_does_not_bump_into_future_year(self):
        feed_pinned = {
            "platform": "微博",
            "author": "陈楚生工作室",
            "title": "#陈楚生2026荒芜之境首站上海官宣# 4月11日-12日上海体育场",
            "content": "#陈楚生2026荒芜之境首站上海官宣# 4月11日-12日上海体育场正式官宣开票",
            "url": "https://www.sina.cn/media/5448924854",
            "published_at": "2026-02-15 10:00",
            "artist_id": "chenchusheng",
            "artist_name": "陈楚生",
            "group_name": "0713",
        }
        ev = parser.extract_event_from_feed(feed_pinned)
        self.assertIsNotNone(ev)
        self.assertEqual(ev["event_date"], "2026-04-11")

    def test_ticket_drop_date_takes_precedence_over_concert_date(self):
        feed_ticket = {
            "platform": "微博",
            "author": "种地吧蒋敦豪",
            "title": "巡演杭州站官宣",
            "content": "演出时间是 01月30日，在杭州！！！ 开票时间是 01月05日，12:00 大麦开票",
            "url": "https://www.sina.cn/media/2821291057",
            "published_at": "2026-12-24 18:00",
            "artist_id": "jiangdunhao",
            "artist_name": "蒋敦豪",
            "group_name": "十个勤天",
        }
        ev = parser.extract_event_from_feed(feed_ticket)
        self.assertIsNotNone(ev)
        self.assertEqual(ev["category"], "开票")
        self.assertEqual(ev["event_date"], "2027-01-05")
        self.assertEqual(ev["event_time"], "12:00")

    def test_venue_does_not_capture_time_digits_and_action_url_not_sina(self):
        self.assertEqual(parser.extract_venue("12月31日19:30衢州市体育中心见"), "衢州市体育中心")
        feed_gala = {
            "platform": "微博",
            "author": "王铮亮工作室",
            "title": "2026B站跨年晚会",
            "content": "12月31日19:30，相聚#2026B站跨年晚会#，一同与@王铮亮 迎接2027",
            "url": "https://www.sina.cn/media/8010785141",
            "published_at": "2026-12-24 12:00",
            "artist_id": "wangzhengliang",
            "artist_name": "王铮亮",
            "group_name": "0713",
        }
        ev = parser.extract_event_from_feed(feed_gala)
        self.assertIsNotNone(ev)
        self.assertEqual(ev["action_url"], "")

    def test_unmatched_text_does_not_default_to_zhangyuan_and_homonym_guards(self):
        grp, aid, aname, ids = parser.match_artists("今天天气晴朗适合出门散步")
        self.assertEqual(ids, [])
        self.assertEqual(aid, "")
        self.assertTrue(parser.is_noise_for_artist("中超直播：国足门将李昊扑救点球", "lihao"))
        self.assertTrue(parser.is_noise_for_artist("火山周边监测与经济苏醒报道", "suxing"))
        self.assertFalse(parser.is_noise_for_artist("陆虎ING在快乐再出发里追极光太浪漫", "luhu"))


if __name__ == "__main__":
    unittest.main()
