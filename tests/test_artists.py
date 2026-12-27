"""Tests for the artist & multi-platform account registry."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import artists

EXPECTED_0713 = {
    "0713",
    "zhangyuan",
    "suxing",
    "luhu",
    "chenchusheng",
    "wangyuexin",
    "wangzhengliang",
}
EXPECTED_SGQT = {
    "sgqt",
    "jiangdunhao",
    "luzhuo",
    "ligengyun",
    "lihao",
    "zhaoyibo",
    "zhuoyuan",
    "zhaoxiaotong",
    "hehaonan",
    "chenshaoxi",
    "wangyiheng",
}
VALID_SYNC_MODES = {"cloud_auto", "cookie_optional", "local_browser", "direct_link"}
VALID_PLATFORMS = {"微博", "小红书", "抖音", "B站", "网易云", "QQ音乐", "猫眼", "大麦", "商城", "新闻", "Instagram"}
VALID_ROLES = {"本人", "工作室", "助理", "团体官号", "周边/IP", "后援/行程", "票务", "音乐", "商城"}


class TestArtistsRegistry(unittest.TestCase):
    def test_loads_groups_and_solo_artists(self):
        items = artists.load_artists()
        self.assertEqual({a["id"] for a in items}, EXPECTED_0713 | EXPECTED_SGQT | {"huangzihongfan", "yushuxin", "tianxiwei", "maoxiaotong"})
        solo = [a for a in items if a["group"] == "个人艺人"]
        self.assertEqual([a["name"] for a in solo], ["黄子弘凡", "虞书欣", "田曦薇", "毛晓彤"])
        self.assertFalse(any(a["is_group"] for a in solo))

        g0713 = {a["id"] for a in items if a["group"] == "0713"}
        gsgqt = {a["id"] for a in items if a["group"] == "十个勤天"}
        self.assertEqual(g0713, EXPECTED_0713)
        self.assertEqual(gsgqt, EXPECTED_SGQT)

        # Default sort puts Zhang Yuan, Su Xing, Lu Hu at top of 0713 members
        m0713 = [a["id"] for a in items if a["group"] == "0713" and not a["is_group"]]
        self.assertEqual(m0713[:3], ["zhangyuan", "suxing", "luhu"])

    def test_accounts_schema_and_verified_sina_coverage(self):
        items = artists.load_artists()
        sina_count = 0
        seen_acc_ids = set()

        for ent in items:
            self.assertTrue(ent.get("aliases"), f"{ent['id']} missing aliases")
            self.assertTrue(ent.get("news_queries"), f"{ent['id']} missing news_queries")
            self.assertTrue(ent.get("xhs_keywords"), f"{ent['id']} missing xhs_keywords")
            accs = ent.get("accounts") or []
            self.assertGreaterEqual(len(accs), 5, f"{ent['id']} should cover multiple platforms")

            ent_sina = 0
            for acc in accs:
                self.assertNotIn(acc["id"], seen_acc_ids, f"duplicate account id {acc['id']}")
                seen_acc_ids.add(acc["id"])
                self.assertIn(acc["platform"], VALID_PLATFORMS)
                self.assertIn(acc["role"], VALID_ROLES)
                self.assertIn(acc["sync_mode"], VALID_SYNC_MODES)
                self.assertTrue(acc["url"].startswith("https://"))
                self.assertIn("is_verified_profile", acc)
                if acc.get("sina_media_id"):
                    self.assertTrue(acc["sina_media_id"].isdigit())
                    self.assertGreaterEqual(len(acc["sina_media_id"]), 8)
                    self.assertEqual(acc["sync_mode"], "cloud_auto")
                    ent_sina += 1
                    sina_count += 1
            self.assertGreaterEqual(ent_sina, 1, f"{ent['id']} must have >=1 live-verified Sina account")

        self.assertGreaterEqual(sina_count, 31)

    def test_no_secret_keys_in_public_payload(self):
        payload = artists.public_artists_payload()
        raw = json.dumps(payload, ensure_ascii=False).lower()
        self.assertNotIn("cookie", raw)
        self.assertNotIn("secret", raw)

    def test_only_sgqt_group_is_published_and_other_artists_are_unchanged(self):
        roster = artists.public_artists_payload()
        self.assertEqual({a["id"] for a in roster if a["group"] == "十个勤天"}, {"sgqt"})
        self.assertEqual(artists.SGQT_MEMBER_IDS, EXPECTED_SGQT - {"sgqt"})
        self.assertEqual({a["id"] for a in roster if a["group"] == "0713"}, EXPECTED_0713)
        self.assertEqual({a["name"] for a in roster if a["group"] == "个人艺人"},
                         {"黄子弘凡", "虞书欣", "田曦薇", "毛晓彤"})

    def test_public_profiles_have_https_portraits_and_catalog_metadata(self):
        for artist in artists.public_artists_payload():
            if not artist["is_group"]:
                self.assertTrue(artist["avatar_url"].startswith("https://"), artist["name"])
            if artist["netease_artist_id"]:
                self.assertTrue(artist["works"], artist["name"])
                for item in artist["works"]:
                    self.assertTrue(item["url"].startswith("https://music.163.com/#/album?id="))
                    self.assertNotIn("audio", item)
                    self.assertNotIn("lyrics", item)

    def test_atomic_update_preserves_schema_and_rejects_secrets(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td) / "artists.json"
            shutil.copy2(artists.ARTISTS_PATH, tmp_path)

            updated = artists.update_artist_settings(
                enabled_map={"suxing": False},
                account_updates=[
                    {
                        "artist_id": "suxing",
                        "account_id": "xhs-sx-self",
                        "url": "https://www.xiaohongshu.com/user/profile/verified123",
                        "is_verified_profile": True,
                        "weibo_cookie": "SHOULD_NOT_BE_SAVED",
                    },
                    {
                        "artist_id": "luhu",
                        "name": "陆虎官方周边店",
                        "platform": "商城",
                        "role": "商城",
                        "url": "https://shop.example.com/luhu",
                        "sync_mode": "direct_link",
                    },
                ],
                path=tmp_path,
            )

            by_id = {a["id"]: a for a in updated}
            self.assertFalse(by_id["suxing"]["enabled"])
            xhs_acc = [a for a in by_id["suxing"]["accounts"] if a["id"] == "xhs-sx-self"][0]
            self.assertEqual(xhs_acc["url"], "https://www.xiaohongshu.com/user/profile/verified123")
            self.assertTrue(xhs_acc["is_verified_profile"])
            self.assertNotIn("weibo_cookie", xhs_acc)

            luhu_shops = [a for a in by_id["luhu"]["accounts"] if a["name"] == "陆虎官方周边店"]
            self.assertEqual(len(luhu_shops), 1)
            self.assertNotIn("SHOULD_NOT_BE_SAVED", tmp_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
