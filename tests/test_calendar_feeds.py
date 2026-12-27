"""Published calendar behavior, including incremental Pages builds."""
import copy
import tempfile
import unittest
from pathlib import Path

from calendar_feeds import build_ics, write_subscriptions


class CalendarFeedTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.artists = [{"id": "a", "name": "张远", "group": "0713"},
                        {"id": "b", "name": "田曦薇", "group": "个人艺人"}]
        self.show = dict(uid="maoyan-13", title="巡演", event_date="2027-01-09", event_time="19:00",
                         category="开票", artist_id="a", artists=["a"], source_platform="猫眼",
                         ticket_url="https://example.org/13", sale_status="即将开票")

    def read(self, slug):
        raw = (self.root / (slug + ".ics")).read_bytes()
        for line in raw.split(b"\r\n"):
            self.assertLessEqual(len(line), 75)
        self.assertTrue(raw.endswith(b"END:VCALENDAR\r\n"))
        return raw.decode().replace("\r\n ", "")

    def publish(self, rows, previous=None):
        payload = {"artists": self.artists, "events": rows}
        write_subscriptions(self.root, payload, previous)
        return payload

    def test_artist_ticket_alarm_variants_and_manual_exclusion(self):
        self.publish([self.show, dict(self.show, uid="secret", is_manual=True, title="私密记录"),
                      dict(uid="video", artist_id="b", title="直播", event_date="2027-01-03")])
        self.assertEqual(self.read("all").count("BEGIN:VEVENT"), 2)
        self.assertNotIn("私密记录", self.read("all"))
        self.assertNotIn("BEGIN:VALARM", self.read("a"))
        self.assertNotIn("BEGIN:VEVENT", self.read("b-tickets"))
        self.assertIn("直播", self.read("group-solo"))
        self.assertIn("BEGIN:VTIMEZONE", self.read("all"))
        for minutes, value in [(10, "-PT10M"), (60, "-PT1H"), (1440, "-P1D")]:
            calendar = self.read(f"group-0713-tickets-{minutes}")
            self.assertIn("TRIGGER:" + value, calendar)
            self.assertIn("DTSTART;TZID=Asia/Shanghai:20270109T190000", calendar)
            self.assertNotIn("开票 · 巡演", calendar)
            self.assertIn("URL:https://example.org/13", calendar)
            self.assertEqual(self.read(f"all-{minutes}").count("BEGIN:VALARM"), 1)

    def test_merged_reposts_stay_stable_and_split_when_rescheduled(self):
        a = dict(uid="ev-2", title="相约《2027东方卫视跨年盛典》", source_platform="微博", artist_id="a",
                 artists=["a"], category="演出", event_date="2026-12-31", event_time="19:30")
        b = dict(a, uid="ev-4", artist_id="b", artists=["b"])
        before = self.publish([a, b])
        self.assertEqual(self.read("all").count("BEGIN:VEVENT"), 1)
        for name in ["a", "b", "group-0713", "group-solo"]:
            self.assertIn("张远 · 田曦薇", self.read(name))
        again = self.publish([copy.copy(b), dict(a, uid="ev-1"), copy.copy(a)], before)
        self.assertIn("UID:ev-2@withyuan", self.read("all"))
        self.assertIn("SEQUENCE:0", self.read("all"))
        self.publish([dict(a, event_time="20:30"), copy.copy(b)], again)
        self.assertEqual(self.read("all").count("BEGIN:VEVENT"), 2)
        self.assertEqual(self.read("all").count("UID:ev-2@withyuan"), 1)

    def test_old_sgqt_group_links_only_follow_the_group_account(self):
        self.artists.append(dict(id="sgqt", name="十个勤天", group="十个勤天"))
        self.publish([dict(self.show, uid="group-show", artist_id="sgqt", artists=["sgqt"]),
                      dict(self.show, uid="other", group_name="十个勤天")])
        for scope in ("", "-tickets"):
            for reminder in ("", "-10", "-60", "-1440"):
                group = self.read("sgqt" + scope + reminder)
                self.assertEqual(group, self.read("group-sgqt" + scope + reminder))
                self.assertIn("UID:group-show@", group)
                self.assertNotIn("UID:other@", group)

    def test_date_change_and_cancellation_preserve_identity_and_disable_alarm(self):
        before = self.publish([self.show])
        after = self.publish([dict(self.show, event_date="2027-01-11")], before)
        self.assertIn("DTSTART;TZID=Asia/Shanghai:20270111T190000", self.read("all-10"))
        self.assertIn("SEQUENCE:1", self.read("all-10"))
        self.publish([dict(after["events"][0], sale_status="已取消")], after)
        item = self.read("all-10")
        self.assertIn("UID:maoyan-13@withyuan", item)
        self.assertIn("SEQUENCE:2", item)
        self.assertIn("STATUS:CANCELLED", item)
        self.assertNotIn("BEGIN:VALARM", item)

    def test_untimed_repost_links_only_to_an_unambiguous_ticket_listing(self):
        show = dict(self.show, title="WTCC-PX网球音乐嘉年华", city="深圳", event_time="", end_date="2027-01-10")
        repost = dict(uid="ev-notice", source_platform="微博", category="演出", artist_id="a",
                      event_date=show["event_date"], description="今晚见 #WTCC-PX网球音乐嘉年华#")
        self.publish([repost, show])
        self.assertEqual(self.read("all").count("BEGIN:VEVENT"), 1)
        self.assertIn("UID:maoyan-13@withyuan", self.read("all"))
        self.assertIn("DTEND;VALUE=DATE:20270111", self.read("all"))
        for conflict in (dict(city="北京"), dict(event_time="18:00"), dict(artist_id="b"),
                         dict(description="#音乐嘉年华#"), dict(category="开票")):
            self.publish([dict(repost, **conflict), show])
            self.assertEqual(self.read("all").count("BEGIN:VEVENT"), 2)
        self.publish([repost, show, dict(show, uid="maoyan-14", event_time="20:00")])
        self.assertEqual(self.read("all").count("BEGIN:VEVENT"), 3)

    def test_separate_ticket_time_only_when_explicit(self):
        self.publish([dict(self.show, sale_at="2026-12-28 12:00")])
        item = self.read("a-tickets-10")
        self.assertIn("UID:maoyan-13-sale@withyuan", item)
        self.assertEqual(item.count("BEGIN:VALARM"), 2)
        self.assertIn("DTSTART;TZID=Asia/Shanghai:20261228T120000", item)
        self.assertIn("DTSTART;TZID=Asia/Shanghai:20270109T190000", item)

    def test_all_day_end_escape_and_unicode_folding(self):
        event = dict(self.show, end_date="2027-01-10", event_time="", title="🎤巡演" * 40,
                     description="abc\\,\r\nEND:VEVENT\r\nFAKE:1;", ticket_url="javascript:bad")
        item = build_ics([event], reminder=60)
        self.assertTrue(all(len(x.encode()) <= 75 for x in item.split("\r\n")))
        self.assertIn("DTEND;VALUE=DATE:20270111", item)
        self.assertNotIn("BEGIN:VALARM", item)
        self.assertNotIn("javascript:", item)
        self.assertNotIn("\r\nFAKE:", item)
        self.assertIn(event["title"], item.replace("\r\n ", ""))
