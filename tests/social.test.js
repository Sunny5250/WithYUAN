const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { createContext, runInContext } = require("node:vm");

function client(storage = new Map()) {
  const app = createContext({
    URL, location: new URL("https://example.org/WithYUAN/"),
    document: { addEventListener() {} },
    localStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, val) => storage.set(key, val),
    },
  });
  for (const name of ["calendar", "schedule", "feed", "app"]) {
    runInContext(readFileSync(join(__dirname, "../static", name + ".js"), "utf8"), app);
  }
  app.state = runInContext("state", app);
  app.todayISO = () => "2026-12-26";
  app.showToast = () => {};
  return app;
}

const artistPost = {
  uid: "post-a", id: 1, author: "本人", account_role: "本人", platform: "微博", category: "活动",
  artist_id: "a", artist_name: "艺人甲", published_at: "2026-12-25 19:00",
  content: "新的一年想一起听到大家的声音，12 月 31 日晚上 19:30 见，记得一起享受这一场精彩的跨年演出！",
  url: "https://example.org/post/1",
};
const repost = { ...artistPost, uid: "post-b", id: 2, published_at: "2026-12-25 21:00", account_role: "后援/行程",
  author: "后援会", content: "快来一起看！" + artistPost.content, url: "https://example.org/post/2" };

test("the first visit establishes the baseline and read/hidden posts survive reindexing", () => {
  const storage = new Map();
  const app = client(storage);
  app.initFeedState([artistPost]);
  assert.equal(app.isNewFeed(artistPost), false);
  const tab = client(storage);
  const reindexed = { ...artistPost, id: 32 };
  tab.initFeedState([reindexed, repost]);
  assert.equal(tab.isNewFeed(reindexed), false);
  assert.ok(tab.isNewFeed(repost));
  tab.initFeedState([reindexed, repost]);
  const [merged] = tab.getSocialItems([reindexed, repost]);
  assert.ok(tab.isNewFeed(merged));
  tab.updateFeedHistory("read", tab.postKeys(merged), true);
  assert.ok(tab.isReadFeed(merged));
  assert.ok(!tab.isNewFeed(merged));
  tab.updateFeedHistory("hidden", tab.postKeys(merged), true);
  const next = client(storage);
  next.initFeedState([artistPost, repost]);
  assert.equal(next.getSocialItems([artistPost, repost]).length, 0);
  const hidden = next.getSocialItems([artistPost, repost], { hidden: true });
  assert.equal(hidden.length, 1);
  next.updateFeedHistory("hidden", next.postKeys(hidden[0]), false);
  assert.equal(next.getSocialItems([artistPost, repost]).length, 1);
  assert.ok(next.isReadFeed(artistPost));
  next.updateFeedHistory("read", [artistPost.uid], false);
  assert.equal(next.isReadFeed(artistPost), false);
});

test("prefer the same-day official report, preserve related sources and match events on reposts", () => {
  const app = client();
  app.state.events = [{ id: 101, source_url: repost.url }];
  app.initFeedState([artistPost, repost]);
  const [item] = app.getSocialItems([repost, artistPost]);
  assert.equal(item.uid, artistPost.uid);
  assert.equal(item.copies.length, 1);
  assert.equal(item.copies[0].author, "后援会");
  const card = app.socialCard(item);
  for (const link of [repost.url, artistPost.url]) assert.ok(card.includes(link));
  assert.match(card, /2 条相关动态/);
  assert.match(card, /data-open-event="101"/);
  assert.ok(!("copies" in artistPost));
  const byTime = app.getSocialItems([repost, artistPost], { order: "最新发布" });
  assert.equal(byTime[0].uid, repost.uid);
});

test("do not merge different artists, days, start times or cancellations", () => {
  const app = client();
  const changed = [
    { artist_id: "b" },
    { published_at: "2026-12-26 19:00" },
    { content: artistPost.content.replace("19:30", "20:30") },
    { content: "活动已取消！" + artistPost.content },
  ];
  for (const patch of changed) {
    assert.equal(app.getSocialItems([artistPost, { ...artistPost, uid: "other", ...patch }]).length, 2);
  }
});

test("role filters apply before merging and read actions are limited to visible matches", () => {
  const app = client();
  app.state.feeds = [repost, artistPost];
  app.initFeedState(app.state.feeds);
  app.state.feedRole = "后援会";
  const visible = app.viewFeedItems();
  assert.equal(visible[0].uid, repost.uid);
  app.updateFeedHistory("read", visible.flatMap(app.postKeys), true);
  assert.equal(app.isReadFeed(artistPost), false);
  app.state.feedStatus = "未读";
  assert.equal(app.viewFeedItems().length, 0);
  app.state.feedRole = "本人";
  assert.equal(app.viewFeedItems().length, 1);
});

test("ticket summaries keep times and prices without merging separate shows at the same venue", () => {
  const app = client();
  const show = { ...artistPost, platform: "猫眼", title: "[售票中] 甲演出",
    content: "关联艺人：艺人甲｜时间：2027.01.27 19:30｜状态：售票中｜票价：100 元｜地址：体育中心" };
  assert.equal(app.getSocialItems([show, { ...show, uid: "other", title: "[售票中] 乙演出" }]).length, 2);
  const summary = app.feedText(show);
  assert.match(summary, /2027.01.27 19:30 · 100 元/);
  assert.match(summary, /体育中心/);
  assert.doesNotMatch(summary, /关联艺人|状态：/);
});

test("video previews are click-only, with static source links for unsupported or musical media", () => {
  const app = client();
  const entry = { ...artistPost, media_type: "视频", video_url: "https://example.org/clip.webm" };
  assert.match(app.feedMedia(entry), /data-feed-video/);
  assert.doesNotMatch(app.feedMedia(entry), /<video|clip\.webm/);
  assert.equal(app.videoPreviewUrl({ ...entry, category: "音乐" }), "");
  const mirror = app.feedMedia({ ...entry, video_url: "", images: ["https://example.org/cover.jpg", "https://example.org/second.jpg"],
    url: "https://www.sina.cn/news/detail/5380143373091156.html" });
  assert.match(mirror, /https:\/\/m\.weibo\.cn\/detail\/5380143373091156/);
  assert.equal(mirror.match(/data-feed-image/g).length, 2);
  for (const video_url of ["javascript:void(0)", "https://example.org/show?name=clip.mp4", "", "http://example.org/clip.mp4"]) {
    const fallback = app.feedMedia({ ...entry, video_url });
    assert.match(fallback, /原站观看/);
    assert.doesNotMatch(fallback, /data-feed-video/);
  }
});

test("Weibo previews keep shortened links intact across the expansion boundary", () => {
  const app = client();
  const body = "18 Pro " + "近".repeat(99) + "https://t.cn/test42 " + "更".repeat(30) + "http://t.cn/another";
  const html = app.feedText({ ...artistPost, title: body.slice(0, 48), content: body });
  assert.doesNotMatch(html, /18 Pro/);
  assert.match(html, /href="https:\/\/t\.cn\/test42"/);
  assert.match(html, /href="http:\/\/t\.cn\/another"/);
  assert.equal(html.match(/网页链接/g).length, 2);
});
