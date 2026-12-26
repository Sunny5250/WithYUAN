import unittest

from event_updates import update_history


class UpdateTests(unittest.TestCase):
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
