import json
import unittest

from media_extract import _article_photos, enrich_feed_images, sina_post_chunks


class TestSinaPostChunks(unittest.TestCase):
    def test_anchor_precedes_its_own_post_and_date_in_body_stays_put(self):
        html = """
        <a class="post-link" href="/news/detail/123.html">
          <article class="post"><div>2026-12-26 18:00</div>
          今晚见，2026-12-27 20:00 还有一场。</article>
        </a>
        <a href='https://www.sina.cn/news/detail/456.html'>
          <article class="post"><img src="avatar.jpg">2026-12-26 16:00 下条。</article>
        </a>"""
        first, second = sina_post_chunks(html)
        self.assertTrue(first[0].startswith("2026-12-26 18:00"))
        self.assertIn("2026-12-27 20:00", first[0])
        self.assertNotIn("avatar", first[0])
        self.assertEqual(first[1], "https://www.sina.cn/news/detail/123.html")
        self.assertEqual(second, ("2026-12-26 16:00 下条。", "https://www.sina.cn/news/detail/456.html"))

    def test_ignore_unknown_target_and_preserve_order_and_limit(self):
        item = '<a href="https://other.invalid/news/detail/42.html"><article>2026-12-26 09:20 内容</article></a>'
        self.assertEqual(sina_post_chunks(item * 30), [("2026-12-26 09:20 内容", "")] * 15)
        self.assertEqual(sina_post_chunks("2026-12-26 12:00 A 2026-12-26 14:00 B"), [
            ("2026-12-26 12:00 A ", ""), ("2026-12-26 14:00 B", "")
        ])


class TestPublicMedia(unittest.TestCase):
    html = """
    <meta property="time" content="2026-12-25 15:40"/>
    <div class="avatar"><img src="https://tvax2.sinaimg.cn/ava/pic.jpg"/></div>
    <article class="article-content"><div class="image-grid">
      <img src="http://wx1.sinaimg.cn/middle/a.jpg" alt="">
      <img src="http://wx1.sinaimg.cn/middle/a.jpg" alt="">
      <img src="https://wx2.sinaimg.cn/middle/b.jpg" alt="">
      <img src="https://other.example/middle/c.jpg">
    </div></article>
    <aside><img src="https://wx2.sinaimg.cn/middle/d.jpg"></aside>"""

    def test_match_time_exclude_recommendations_and_avatars(self):
        self.assertEqual(_article_photos(self.html, "2026-12-25 15:40"), [
            "https://wx1.sinaimg.cn/middle/a.jpg", "https://wx2.sinaimg.cn/middle/b.jpg",
        ])
        self.assertEqual(_article_photos(self.html, "2026-12-25 15:41"), [])

    def test_detail_budget_cache_filter_and_partial_failure(self):
        urls = []
        def get(url, headers, timeout):
            urls.append(url)
            if url.endswith("1.html"):
                raise TimeoutError
            return self.html
        feeds = [{"uid": str(i), "platform": "微博", "published_at": "2026-12-25 15:40",
                  "url": f"https://www.sina.cn/news/detail/{i}.html"} for i in range(12)]
        enrich_feed_images(feeds, get, "test", {"0"})
        self.assertEqual(len(urls), 8)
        self.assertNotIn("cover_url", feeds[0])
        self.assertNotIn("cover_url", feeds[1])
        self.assertEqual(feeds[2]["cover_url"], "https://wx1.sinaimg.cn/middle/a.jpg")
        self.assertEqual(len(json.loads(feeds[2]["images_json"])), 2)
