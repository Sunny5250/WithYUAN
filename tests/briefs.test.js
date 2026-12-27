const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { createContext, Script, runInContext } = require("node:vm");

const scripts = ["calendar", "schedule", "preferences", "feed", "tickets", "hub", "app"].map(name => {
  const filename = join(__dirname, "../static", name + ".js");
  return new Script(readFileSync(filename, "utf8"), { filename });
});

function frontend(storage = new Map()) {
  const app = createContext({
    URL, location: new URL("https://example.github.io/WithYUAN/"),
    document: { addEventListener() {} },
    localStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
    },
  });
  for (const script of scripts) script.runInContext(app);
  app.state = runInContext("state", app);
  app.todayISO = () => "2026-12-26";
  app.showToast = () => {};
  return app;
}

const time = Date.parse("2026-12-26T12:00:00+08:00");
const stage = {id: 1, uid: "show", title: "冬季巡演", category: "演出", artist_id: "zhangyuan",
  event_date: "2026-12-26", event_time: "20:00"};
const post = {uid: "feed-p", artist_id: "zhangyuan", title: "最新单曲", platform: "微博",
  account_role: "工作室", category: "音乐", published_at: "2026-12-26 10:00"};

test("daily brief compares the last seen snapshot, ignores first-visit changes and lazy history", () => {
  const storage = new Map();
  const first = frontend(storage);
  first.state.sync.synced_at = "2026-12-26 09:00";
  first.initFeedState([post]);
  const changes = [
    {uid: stage.uid, stamp: "2026-12-26 09:20", kind: "补票", value: "13:00"},
    {uid: stage.uid, stamp: "2026-12-26 09:00", kind: "新增", value: "20:00"},
  ];
  first.initChanges([stage], changes);
  assert.equal(first.briefSummary([stage], [post]).hasUpdates, false);
  const next = frontend(storage);
  next.state.sync.synced_at = "2026-12-26 11:00";
  const latest = {...post, uid: "feed-new", title: "片尾曲上线"};
  const old = {...post, uid: "feed-old", title: "上个月的歌"};
  next.initFeedState([post, latest]);
  next.initFeedState([post, latest, old], true);
  assert.equal(next.isNewFeed(old), false);
  assert.equal(next.isNewFeed(latest), true);
  next.initChanges([stage], changes);
  const brief = next.briefSummary([stage], [post, latest, old]);
  assert.equal(brief.hasUpdates, true);
  assert.deepEqual([...brief.summaries], ["今天 1 项", "1 条变动", "1 条新动态"]);
  assert.equal(brief.rows[0].label, "补票");
  assert.equal(brief.rows.filter(row => row.event === stage).length, 1);
  assert.match(next.briefRow(brief.rows[0]), /data-open-event="1"/);
  next.updateFeedHistory("read", ["feed-new"], true);
  assert.equal(next.isNewFeed(latest), false);
});

test("today, outstanding sale dates and cancellations are handled independently", () => {
  const app = frontend();
  const sale = {...stage, uid: "sale", event_date: "2026-12-29", sale_at: "2026-12-26 18:00"};
  const sold = {...sale, uid: "past", sale_at: "2026-12-26 11:00"};
  const cancelled = {...sale, uid: "cancelled", sale_status: "已取消"};
  const brief = app.briefSummary([stage, sale, sold, cancelled], [], app.todayISO(), time);
  assert.equal(brief.rows[0].event, sale);
  assert.deepEqual([...brief.summaries], ["今天 1 项", "1 场待开票"]);
  assert.equal(brief.rows.some(row => row.event === cancelled), false);
});

test("per-artist selections persist, match shared appearances, and leave search available", () => {
  const storage = new Map();
  const app = frontend(storage);
  assert.equal(app.saveArtistPreferences("zhangyuan", ["music"], 0), true);
  assert.equal(app.saveArtistPreferences("suxing", ["stage"], 60), true);
  const other = frontend(storage);
  const duo = {...stage, artists: ["zhangyuan", "suxing"]};
  assert.equal(other.matchesFollowPreference(stage), false);
  assert.equal(other.matchesFollowPreference(post), true);
  assert.equal(other.matchesFollowPreference(duo), true);
  assert.equal(other.matchesFollowPreference({artist_id: "zhangyuan"}), true);
  assert.equal(other.artistReminderMinutes(duo), 60);
  other.state.artist = "zhangyuan";
  assert.equal(other.artistReminderMinutes(duo), 0);
  other.state.events = [stage];
  assert.equal(other.homeContent().events.length, 0);
  other.state.query = "冬季";
  assert.equal(other.homeContent().events.length, 1);
  assert.equal(other.saveArtistPreferences("zhangyuan", [], 10), false);
  assert.equal(other.saveArtistPreferences("zhangyuan", other.artistTopics("zhangyuan").map(t => t.value), null), true);
  assert.equal(other.matchesFollowPreference(stage), true);
  assert.equal(other.artistReminderMinutes("zhangyuan"), null);
});

test("hiding a source also removes its linked date from recommendations unless bookmarked", () => {
  const app = frontend();
  const source = {...post, uid: "feed-show"};
  app.state.events = [stage];
  app.state.feeds = [source];
  app.initFeedState([source]);
  app.updateFeedHistory("hidden", [source.uid], true);
  assert.equal(app.homeContent().events.length, 0);
  assert.equal(app.getSocialItems(app.homeContent().posts).length, 0);
  app.state.saved.add(stage.uid);
  assert.equal(app.homeContent().events.length, 1);
});

test("smart order favors fresh announcements, keeps chronological mode and old news in proportion", () => {
  const app = frontend();
  const release = {...post, title: "新歌官宣"};
  const gossip = {...post, uid: "gossip", title: "网传恋情", account_role: "媒体", published_at: "2026-12-26 12:30"};
  const future = {...post, uid: "new", title: "好久不见", account_role: "本人", published_at: "2026-12-30 12:30"};
  app.initFeedState([release, gossip, future]);
  assert.equal(app.getSocialItems([gossip, release])[0].uid, release.uid);
  assert.equal(app.getSocialItems([gossip, release], {order: "最新发布"})[0].uid, gossip.uid);
  assert.equal(app.getSocialItems([gossip, release, future])[0].uid, future.uid);
  assert.equal(app.relativeFeedTime("2026-12-26 11:57", time), "3 分钟前");
  assert.equal(app.relativeFeedTime("2026-12-25 23:58", time), "昨天 23:58");
  assert.equal(app.relativeFeedTime("2025-12-31 19:30", time), "2025-12-31");
});

test("artist channels depend on actual material and never infer airing status from a news report", () => {
  const app = frontend();
  const film = {...post, artist_id: "yushuxin", category: "影视", title: "电视剧即将开播"};
  assert.deepEqual(Array.from(app.profileChannels({id: "yushuxin"}, [], [film], []), t => t.label), ["全部", "影视"]);
  assert.equal(app.profileEmphasis(film, "actor"), "待播预告");
  assert.equal(app.profileEmphasis({...film, account_role: "媒体"}, "actor"), "");
  assert.equal(app.profileEmphasis({...film, title: "电视剧杀青"}, "actor"), "");
  const group = {id: "sgqt"};
  assert.deepEqual(Array.from(app.profileChannels(group, [], [{category: "综艺"}, {category: "周边预售"}], []), t => t.label),
    ["全部", "团综", "周边"]);
  assert.equal(app.artistTopics("huangzihongfan")[1].label, "音乐剧");
});

test("home placement keeps the ticket action while removing repeated dates and plain listings", () => {
  const app = frontend();
  const featured = {...stage, ticket_url: "https://tickets.test/a"};
  const sale = {...stage, uid: "tickets", id: 2, ticket_url: "https://tickets.test/b"};
  const meeting = {...stage, uid: "meeting", id: 3, category: "活动"};
  const notice = {...stage, uid: "notice", id: 4, category: "商务"};
  app.state.events = [featured, sale, meeting, notice];
  app.state.focusEvent = featured;
  const listing = {...post, platform: "猫眼", uid: "feed-tickets"};
  const letter = {...post, platform: "微博", uid: "feed-show"};
  app.initFeedState([listing, letter]);
  const summary = {rows: [{event: sale, kind: "sale"}, {event: notice, kind: "date"}]};
  const sections = app.homeSections(app.state.events, [listing, letter], summary);
  assert.deepEqual(Array.from(sections.agenda, e => e.uid), ["meeting"]);
  assert.deepEqual(Array.from(sections.sales, e => e.uid), ["tickets"]);
  assert.deepEqual(Array.from(sections.news, e => e.uid), ["feed-show"]);
});

test("a long absence offers the full feed without adding hundreds of hidden rows to home", () => {
  const app = frontend();
  const posts = Array.from({length: 140}, (_, i) => ({...post, uid: "p" + i, title: "新内容 " + i}));
  app.initFeedState([post]);
  app.initFeedState(posts);
  const summary = app.briefSummary([], posts);
  assert.equal(summary.rows.length, 12);
  const html = app.dailyBrief(summary);
  assert.match(html, /140 条新动态/);
  assert.match(html, /data-hub-view="fresh"/);
});

test("a blocked local store leaves the existing settings and the current session usable", () => {
  const app = frontend();
  app.localStorage.setItem = () => { throw new Error("storage disabled"); };
  app.state.sync.synced_at = "2026-12-26 11:00";
  assert.doesNotThrow(() => app.initFeedState([post]));
  assert.equal(app.isNewFeed(post), false);
  assert.equal(app.saveArtistPreferences("zhangyuan", ["music"], 10), false);
  assert.equal(app.artistReminderMinutes("zhangyuan"), null);
  assert.equal(app.matchesFollowPreference(stage), true);
});
