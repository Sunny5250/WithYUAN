import unittest

from event_updates import update_history


class UpdateTests(unittest.TestCase):
    def test_confirmed_restock_matches_only_one_saved_show_in_same_city(self):
        show = dict(uid="concert", category="演出", city="上海", artists=["zhangyuan"],
                    title="张远「远行」巡回演唱会上海站", event_date="2027-01-20")
        drop = dict(uid="sale", category="开票", city="上海", artists=["zhangyuan"],
                    title="张远《远行》上海站二开", sale_status="二次开票", verification="官宣",
                    event_date="2027-01-04", event_time="12:00")
        old = dict(events=[show])
        events = [show, drop]
        updates = update_history(old, events, "2027-01-03 11:00")
        self.assertEqual(updates[1]["uid"], "concert")
        self.assertEqual(updates[1]["source_uid"], "sale")
        self.assertEqual(updates[1]["value"], "2027-01-04 12:00")
        prior = dict(events=events, changes=updates)
        self.assertEqual(update_history(prior, events, "2027-01-03 12:00"), updates)
        for unlinked in (dict(drop, city="南京"), dict(drop, verification="待确认"), dict(drop, title="张远二开")):
            self.assertEqual(len(update_history(old, [show, unlinked], "2027-01-03 11:00")), 1)
        ambiguous = events + [dict(show, uid="matinee", event_time="14:00")]
        self.assertFalse(any(x.get("source_uid") for x in update_history(old, ambiguous, "2027-01-03 11:00")))

    def test_stock_transitions_reposts_and_legacy_corrections(self):
        show = dict(uid="s", event_date="2027-01-09", sale_status="售票中")
        sold = dict(show, sale_status="已售罄")
        self.assertEqual(update_history(dict(events=[show]), [sold], "2027-01-03 12:00")[0]["kind"], "余票变化")
        self.assertEqual(update_history(dict(events=[sold]), [show], "2027-01-03 12:30")[0]["kind"], "补票")
        popup = dict(uid="ev-a", event_date="2027-01-09", source_platform="微博",
                     description="快闪时间：2027.1.9-2027.1.10 10:00-20:00 快闪地址：体育广场")
        corrected = dict(popup, end_date="2027-01-10", event_time="10:00", occurrence_key="ev-b")
        events = [corrected, dict(corrected, uid="ev-b")]
        self.assertEqual(update_history(dict(events=[popup]), events, "2027-01-03 11:00"), [])
        self.assertNotIn("end_date", popup)

    def test_known_changes_are_carried_but_dropped_posts_arent_cancellations(self):
        event = {"uid": "show", "event_date": "2027-01-09", "event_time": "19:00", "sale_status": "缺货登记"}
        old = {"events": [event, dict(event, uid="dropped")]}
        current = [dict(event, event_date="2027-01-12", sale_status="售票中"), dict(event, uid="new")]
        changes = update_history(old, current, "2026-12-26 10:00")
        self.assertEqual([x["kind"] for x in changes], ["改期", "补票", "新增"])
        self.assertEqual(changes[0]["previous"], "2027-01-09 19:00")
        previous = dict(events=current, changes=changes)
        self.assertEqual(update_history(previous, current, "2026-12-26 10:30"), changes)
        self.assertEqual(update_history(previous, current, "2027-01-10 10:31"), [])

    def test_first_build_cancellation_and_new_times(self):
        event = {"uid": "e", "event_date": "2027-01-09"}
        current = [dict(event, event_time="20:00"), dict(event, uid="x", sale_status="已取消"),
                   dict(event, uid="y", sale_status="二次开票"), dict(event, uid="z", is_manual=True)]
        self.assertEqual(update_history(None, current, "2026-12-26 10:00"), [])
        updates = update_history({"events": [event]}, current, "2026-12-26 10:00")
        self.assertEqual([x["kind"] for x in updates], ["时间确定", "取消", "二次开票"])
