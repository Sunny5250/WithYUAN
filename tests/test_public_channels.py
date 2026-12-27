"""No external traffic. Each fixture represents a public feed response."""
import unittest
from datetime import datetime
from unittest.mock import patch

import fetchers
from event_identity import mark_occurrences
from public_channels import channel_artists, source_verification


class TestChannels(unittest.TestCase):
    def setUp(self):
        self.artist = dict(id="huangzihongfan", name="黄子弘凡", group="个人艺人")
        self.group = dict(id="sgqt", name="十个勤天", group="十个勤天", is_group=True, aliases=["种地吧"])
        self.roster = [self.artist, self.group]

    def test_shared_weibo_timeline_checks_the_issuer_and_explicit_artist(self):
        url = "https://www.sina.cn/media/5926613262"
        page = """<title>音乐缘计划的微博_新浪新闻</title>
            <div>2026-12-27 11:00</div>来自 iPhone 18 Pro
            <div class="post-text">#音乐缘计划# @黄子弘凡_Lars 现场花絮来了</div>
            <div>2026-12-27 10:00</div>
            <div class="post-text">#音乐缘计划# @种地吧蒋敦豪 现场花絮来了</div>
            <div>2026-12-27 09:00</div>
            <div class="post-text">今日歌单更新，来看看舞台背后的故事</div>"""
        with patch.object(fetchers, "_http_get", return_value=page) as get:
            rows = fetchers.fetch_sina_media(url, "音乐缘计划", None, "团体官号", self.roster)
            self.assertNotIn("Cookie", get.call_args.kwargs["headers"])
            with self.assertRaises(ValueError):
                fetchers.fetch_sina_media(url, "大麦APP", None, "票务", self.roster)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["artists"], ["huangzihongfan"])
        self.assertTrue(rows[0]["content"].startswith("#音乐缘计划#"))
        self.assertEqual(rows[0]["category"], "综艺")

    def test_group_only_credit_on_shared_channels(self):
        for solo in ("十个勤天成员王一珩官宣巡演", "十个勤天-王一珩新歌", "种地吧王一珩", "十个勤天三位成员"):
            self.assertEqual(channel_artists(solo, self.roster), [])
        self.assertEqual(channel_artists("十个勤天演唱会官宣", self.roster), [self.group])

    def test_malformed_mirror_can_use_optional_configured_weibo_backup(self):
        account = dict(weibo_uid="110", name="黄子弘凡工作室", role="工作室")
        with patch.object(fetchers, "_http_get", return_value="<title>手机新浪网</title>"), \
             patch.object(fetchers, "fetch_weibo_api", return_value=[{"uid": "backup"}]) as backup:
            with self.assertRaises(ValueError):
                fetchers._timeline("110", account, self.artist, self.roster, "")
            backup.assert_not_called()
            self.assertEqual(fetchers._timeline("110", account, self.artist, self.roster, "test"),
                             ([{"uid": "backup"}], True))
            self.assertEqual(backup.call_args.args[:2], ("110", "黄子弘凡工作室"))

    def test_invalid_news_response_uses_bing_and_empty_valid_rss_does_not(self):
        artist = dict(self.artist, news_queries=["黄子弘凡 演唱会"])
        date = datetime.now().strftime("%Y-%m-%d")
        xml = f"<rss><channel><item><title>黄子弘凡演唱会</title><pubDate>{date}</pubDate></item></channel></rss>"
        with patch.object(fetchers, "_http_get", side_effect=["<html/>", xml]) as get:
            report = {}
            rows = fetchers.fetch_news_rss(artist, self.roster, report=report)
            self.assertEqual(report["status"], "fallback")
            self.assertIn("www.bing.com/news/", get.call_args.args[0])
            self.assertEqual(len(rows), 1)
        with patch.object(fetchers, "_http_get", return_value="<rss><channel/></rss>") as get:
            self.assertEqual(fetchers.fetch_news_rss(artist, self.roster), [])
            self.assertEqual(get.call_count, 1)
        self.assertFalse(fetchers._is_within_days("2099-01-03", 30))
        self.assertEqual(fetchers._parse_date("broken"), "")

    def test_official_badge_requires_a_matching_source(self):
        entry = dict(uid="ev-123", source_platform="微博", artist_id="huangzihongfan",
                     source_name="大麦APP", source_url="https://www.sina.cn/media/1722647874")
        self.assertEqual(source_verification(entry, {}), ("官宣", "票务官微发布"))
        self.assertEqual(source_verification(dict(entry, is_manual=1), {}), ("", ""))
        for attrs in (dict(source_name="粉丝群"), dict(source_name="江苏卫视"), dict(sale_status="已审批"),
                      dict(description="网传即将开票"), dict(source_url="https://news.example.com/article")):
            self.assertEqual(source_verification(dict(entry, **attrs), {})[0], "待确认")


class TestIdentity(unittest.TestCase):
    def test_mark_sources_and_preserve_distinct_sessions(self):
        base = dict(uid="a", category="演出", event_date="2027-02-27", city="合肥", artists=["zhangyuan"],
                    description="张远《远行》巡回演唱会合肥站审批通过", venue="合肥少荃体育中心")
        official = dict(base, uid="b", description="张远「远行」巡回演唱会", event_time="19:30", sale_status="已审批")
        mark_occurrences([base, official])
        self.assertEqual(base["occurrence_key"], "b")
        self.assertEqual(official["occurrence_key"], "b")
        self.assertEqual(base["uid"], "a")
        other = dict(base, uid="c", event_time="14:00")
        for ev in (base, official, other):
            ev.pop("occurrence_key")
        mark_occurrences([base, official, other])
        self.assertFalse(any(ev.get("occurrence_key") for ev in (base, official, other)))

    def test_programme_first_broadcast_links_studio_and_channel(self):
        first = dict(uid="a", category="综艺", artists=["yushuxin"], event_date="2026-12-30",
                     event_time="12:00", description="相约#今天好好吃#")
        official = dict(first, uid="b", description="#今天好好吃# 首播上线", venue="腾讯视频")
        mark_occurrences([first, official])
        self.assertEqual(first["display_title"], "《今天好好吃》")
        self.assertEqual(first["occurrence_key"], "b")
