const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { createContext, Script, runInContext } = require("node:vm");

const scripts = ["calendar", "accounts", "schedule", "preferences", "feed", "settings", "subscriptions", "tickets", "hub", "history", "app"].map((name) => {
  const filename = join(__dirname, "../static", name + ".js");
  return new Script(readFileSync(filename, "utf8"), { filename });
});

// Load the page's classic scripts together without starting DOM bindings or any network requests.
function frontend(storage = new Map()) {
  const app = createContext({
    URL, location: new URL("https://example.github.io/WithYUAN/"),
    document: { addEventListener() {}, querySelectorAll: () => [] },
    CSS: { escape: String },
    localStorage: {
      getItem: (key) => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
    },
  });
  for (const script of scripts) script.runInContext(app);
  app.state = runInContext("state", app);
  app.todayISO = () => "2026-12-26";
  app.showToast = () => {};
  return app;
}

test("search combines aliases, co-appearances, venue and source across filters", () => {
  const { state, matchesGlobalFilter, formatArtistLabel } = frontend();
  state.artistMap = new Map([
    ["zy", { name: "张远", group: "0713" }],
    ["sx", { name: "苏醒", group: "0713", aliases: ["AllenSu"] }],
    ["sgqt", { name: "十个勤天", group: "十个勤天" }],
  ]);
  const event = { artist_id: "zy", artists: ["zy", "sx", "sgqt"], group_name: "跨团", city: "深圳", source_platform: "猫眼" };
  state.group = "十个勤天";
  state.artist = "sgqt";
  state.query = "allensu   深圳 猫眼";
  assert.equal([event].filter(matchesGlobalFilter).length, 1);
  assert.equal(formatArtistLabel(event, true), "张远 · 苏醒 · 十个勤天");
  state.query += " 广州";
  assert.equal(matchesGlobalFilter(event), false);
});

test("old member follows collapse once, with separate preferences and bookmarks intact", () => {
  const key = "withyuan_starred_artists_v2";
  const saved = "withyuan_saved_events_v1";
  const storage = new Map([[key, '["jiangdunhao","zhangyuan","zhuoyuan","sgqt","yushuxin"]'],
    [saved, '["old-sale"]']]);
  const app = frontend(storage);
  assert.deepEqual([...app.state.starred], ["sgqt", "zhangyuan", "yushuxin"]);
  assert.deepEqual(JSON.parse(storage.get(key)), [...app.state.starred]);
  assert.equal(storage.get(saved), '["old-sale"]');
  assert.ok(frontend().state.starred.has("sgqt"));
  storage.set(key, '["luhu"]');
  assert.deepEqual([...frontend(storage).state.starred], ["luhu"]);
  storage.set(key, "[]");
  assert.equal(frontend(storage).state.starred.size, 0);
});

test("archived solo events can be retrieved by bookmark without entering active events", async () => {
  const app = frontend(new Map([["withyuan_saved_events_v1", '["old-sale"]']]));
  app.jsonRequest = async url => {
    assert.equal(url, "./data/previous-events.json");
    return [{uid:"old-sale",artist_id:"zhuoyuan",sale_status:"售票中"}, {uid:"other-sale"}];
  };
  await app.restoreBookmarks();
  assert.equal(app.state.events.length, 0);
  assert.equal(app.state.savedArchive.length, 1);
  const ev = app.findScheduleEvent("archive-old-sale");
  assert.equal(ev.artist_id, "zhuoyuan");
  assert.equal(ev.sale_status, "");
  assert.ok(app.isSaved(ev));
});

test("a group credited alongside individual members is searchable and can be starred", () => {
  const { state, matchesGlobalFilter } = frontend();
  const event = { artist_id: "sgqt", artists: ["ligengyun", "zhaoyibo"], group_name: "十个勤天" };
  state.artist = "sgqt";
  assert.ok(matchesGlobalFilter(event));
  state.artist = "全部";
  state.starredOnly = true;
  state.starred = new Set(["sgqt"]);
  assert.ok(matchesGlobalFilter(event));
  state.starred.clear();
  assert.ok(!matchesGlobalFilter(event));
});

test("changing the global filter resets dates, pagination and highlights, retaining view choices", () => {
  const { state, updateFilters } = frontend();
  Object.assign(state, { selectedDate: "2027-01-01", scheduleDate: "2026-12-31", feedLimit: 54, focusIndex: 3, category: "综艺" });
  updateFilters({ query: "跨年" });
  assert.equal(state.query, "跨年");
  assert.equal(state.category, "综艺");
  assert.equal(state.selectedDate, "");
  assert.equal(state.scheduleDate, "");
  assert.equal(state.focusIndex, 0);
  assert.equal(state.feedLimit, 18);
});

test("a Maoyan performance date is distinct from an actual sale date", () => {
  const { eventCategory, eventAction } = frontend();
  const event = { source_platform: "猫眼", category: "开票", event_date: "2026-12-26", action_url: "https://show.maoyan.com/detail/12" };
  assert.equal(eventCategory(event), "演出");
  assert.equal(eventCategory({ ...event, source_platform: "微博" }), "开票");
  assert.equal(eventAction({ ...event, sale_status: "售票中" }).label, "去购票");
  for (const sale_status of ["即将开票", "缺货登记", ""]) {
    assert.equal(eventAction({ ...event, sale_status }).label, "查看票务");
  }
  assert.equal(eventAction({ ...event, event_date: "2026-12-25" }), null);
  assert.ok(eventAction({ ...event, event_date: "2026-12-25", end_date: "2026-12-26" }));
});

test("spotlight prioritizes featured events, recognizes ongoing dates and stays out of search and saved lists", () => {
  const { state, spotlight } = frontend();
  const agenda = [
    { title: "开票公告", event_date: "2026-12-27", priority: 2 },
    { title: "跨日音乐节", event_date: "2026-12-25", end_date: "2026-12-26", priority: 1, is_featured: 1 },
  ];
  assert.match(spotlight(agenda), /跨日音乐节/);
  assert.match(spotlight(agenda), /进行中/);
  state.focusIndex = 1;
  assert.match(spotlight(agenda), /开票公告/);
  state.query = "开票";
  assert.equal(spotlight(agenda), "");
  state.query = "";
  state.timeRange = "saved";
  assert.equal(spotlight(agenda), "");
});

test("source links are not promoted to purchase buttons and unusable destinations are omitted", () => {
  const { eventAction, safeUrl } = frontend();
  const url = "https://weibo.com/post/12";
  const event = { event_date: "2026-12-28", category: "周边预售", source_url: url };
  assert.equal(eventAction(event), null);
  assert.equal(eventAction({ ...event, action_url: url }).label, "查看原文");
  assert.equal(eventAction({ ...event, action_url: "https://shop.example.org/item/1" }).label, "查看预售");
  for (const invalid of ["", "#", "https://", "javascript:void(0)"]) {
    assert.equal(safeUrl(invalid), "");
    assert.equal(eventAction({ ...event, ticket_url: invalid, action_url: invalid }), null);
    assert.equal(eventAction({ ...event, ticket_url: invalid, action_url: url }).label, "查看原文");
  }
});

test("account search is entry-specific and profiles exclude platform search links", () => {
  const { state, accountLink } = frontend();
  const artist = { id: "zy", name: "张远", group: "0713" };
  const account = { platform: "微博", name: "张远工作室", role: "工作室", url: "https://weibo.com/u/42" };
  state.query = "张远 工作室";
  assert.ok(accountLink(artist, account));
  assert.equal(accountLink(artist, { ...account, name: "张远Bird", role: "本人" }), "");
  state.query = "";
  state.profileOnly = true;
  assert.ok(accountLink(artist, account));
  for (const url of ["https://search.damai.cn/search.htm", "https://show.maoyan.com/qqw#/search?k=1",
    "https://www.xiaohongshu.com/search_result?keyword=1", "#"]) {
    assert.equal(accountLink(artist, { ...account, url, is_verified_profile: true }), "");
  }
});

test("post preview removes duplicated title text and renders only usable media and actions", () => {
  const { feedImages, feedCard } = frontend();
  const image = "https://images.example.org/photo.jpg";
  const feed = { id: 42, title: "近况", content: "近况" + "🎤".repeat(120), images: [image, "#", image], platform: "微博" };
  assert.deepEqual([...feedImages(feed)], [image]);
  const card = feedCard({ feed });
  assert.equal(card.match(/近况/g).length, 1);
  assert.match(card, /展开全文/);
  assert.match(card, /转日程/);
  assert.doesNotMatch(card, /href=/);
  const linked = feedCard({ feed, event: { id: 123 } });
  assert.match(linked, /查看日程/);
  assert.doesNotMatch(linked, /转日程/);
});

test("bookmarks persist by UID across re-indexing and failed writes leave the prior state intact", () => {
  const storage = new Map();
  const app = frontend(storage);
  app.state.events = [{ id: 1, uid: "festival" }];
  app.toggleBookmark("1");
  const reloaded = frontend(storage);
  const event = { id: 62, uid: "festival" };
  reloaded.state.events = [event];
  assert.ok(reloaded.isSaved(event));
  reloaded.localStorage.setItem = () => { throw new Error("storage unavailable"); };
  reloaded.toggleBookmark("62");
  assert.ok(reloaded.isSaved(event));
  assert.ok(!reloaded.isSaved({ id: 1, uid: "different" }));
});

test("Pages reads the project-relative snapshot once and searching stays offline", async () => {
  const app = frontend();
  app.render = () => {};
  const calls = [];
  app.fetch = async (url) => {
    calls.push(url);
    return { ok: true, json: () => ({ feeds: [], events: [], artists: [], history_batch:"current" }) };
  };
  await app.readData();
  app.state.loaded = true;
  app.updateFilters({ query: "新歌" });
  app.updateFilters({ query: "新歌 上线" });
  assert.deepEqual(calls, ["./data/current.json"]);
});

test("temporary local API failures never redirect saved changes to the browser", async () => {
  const app = frontend();
  app.state.isStatic = false;
  app.state.loaded = true;
  app.fetch = async () => ({ ok: false, status: 500 });
  await assert.rejects(app.readData());
  assert.equal(app.state.isStatic, false);
});
test("Weibo titles skip short links, leaving manual titles intact", () => {
  const { eventTitle } = frontend();
  const post = { uid: "ev-a", source_platform: "微博", category: "演出", title: "12月26日16:15 空降",
    description: "空降《https://t.cn/example》酷狗歌曲评论区，见《情歌而已》酷狗歌曲评论区" };
  assert.equal(eventTitle(post), "《情歌而已》酷狗歌曲评论区互动");
  assert.equal(eventTitle({ ...post, is_manual: true }), post.title);
  assert.equal(eventTitle({ ...post, description: "", title: "内容：跨年官宣 官微：http://t.cn/example" }), "跨年官宣");
});

test("repeated broadcast announcements keep artists, links and bookmarks without merging other sessions", () => {
  const app = frontend();
  const a = { uid: "ev-a", source_platform: "微博", title: "相约《迎新跨年晚会》", artist_id: "a",
    event_date: "2026-12-31", event_time: "19:30", group_name: "0713", category: "活动" };
  const b = { ...a, uid: "ev-b", artist_id: "b", group_name: "个人艺人", category: "演出", source_url: "https://weibo.com/123" };
  const rows = app.groupAnnouncements([a, b, { ...a, event_time: "20:30" }, { ...b, is_manual: true }, { ...b, category: "开票" }]);
  assert.equal(rows.length, 4);
  assert.deepEqual([...rows[0].artists], ["a", "b"]);
  assert.equal(rows[0].related[0].source_url, b.source_url);
  assert.equal(rows[0].category, "演出");
  assert.equal(a.category, "活动");
  app.state.saved.add("ev-b");
  assert.ok(app.isSaved(rows[0]));
});

test("sync times use Beijing time and distinguish a stale sync from a manual check", () => {
  const app = frontend();
  const stamp = "2026-12-26 09:58";
  assert.equal(app.syncDelayed(stamp, Date.parse("2026-12-26T02:43:00Z")), false);
  assert.equal(app.syncDelayed(stamp, Date.parse("2026-12-26T02:43:01Z")), true);
  assert.equal(app.syncDelayed(""), true);
  app.syncDelayed = () => true;
  app.state.sync = { synced_at: stamp };
  app.state.generated = "2026-12-26 15:42";
  let toast;
  app.showToast = (message, link) => { toast = { message, link }; };
  app.showCheckResult(stamp);
  assert.match(toast.message, /上次同步 12\/26 09:58/);
  assert.equal(toast.link, false);
  app.location = new URL("https://sunny5250.github.io/WithYUAN/");
  app.showCheckResult(stamp);
  assert.equal(toast.link, true);
  app.syncDelayed = () => false;
  app.showCheckResult("2026-12-26 07:04");
  assert.match(toast.message, /已更新/);
  assert.equal(toast.link, false);
});

test("manual checks bypass caches and discard stale or unchanged snapshots without redrawing", async () => {
  const app = frontend();
  const stamp = "2026-12-26 09:58";
  Object.assign(app.state, { loaded: true, sync: { synced_at: stamp }, generated: stamp });
  app.renderSyncStamp = () => {};
  let redraws = 0;
  app.applyData = () => redraws++;
  for (const synced_at of ["", "2026-12-26 09:30", stamp, "2026-12-26 10:28"]) {
    app.fetch = async (url, init) => {
      assert.match(url, /^\.\/data\/site-data\.json\?check=\d+$/);
      assert.equal(init.cache, "no-store");
      return { ok: true, json: () => ({ sync: { synced_at }, generated_at: synced_at, feeds: [], events: [], artists: [] }) };
    };
    assert.ok(await app.loadData({ manual: true }));
  }
  assert.equal(redraws, 1);
});

test("background checks wait for idle, run once and leave an open dialog untouched", async () => {
  const app = frontend();
  app.state.loaded = true;
  app.renderSyncStamp = () => {};
  let checks = 0, redraws = 0, done;
  app.applyData = () => redraws++;
  app.readData = (recheck) => {
    assert.equal(recheck, true);
    checks++;
    return new Promise(resolve => { done = resolve; });
  };
  app.document.hidden = true;
  app.checkForUpdates();
  assert.equal(checks, 0);
  app.document.hidden = false;
  app.document.querySelector = () => null;
  app.checkForUpdates();
  app.checkForUpdates();
  assert.equal(checks, 1);
  app.document.querySelector = () => ({ open: true });
  done({ sync: { synced_at: "2026-12-26 15:42" }, feeds: [], events: [], artists: [] });
  await new Promise(setImmediate);
  assert.equal(redraws, 0);
  app.document.querySelector = () => null;
  app.checkForUpdates();
  assert.equal(checks, 1);
});
test("countdowns use Beijing sale times and never count down to a Maoyan performance", () => {
  const { ticketGroup, saleEpoch, ticketCountdown, saleTime, isTicket } = frontend();
  const ev = { event_date: "2026-12-29", event_time: "11:16", category: "开票", source_platform: "票务" };
  const now = Date.parse("2026-12-28T03:15:59Z");
  assert.equal(ticketGroup(ev, now), "即将开票");
  assert.equal(ticketCountdown(saleEpoch(ev), now), "1 天 00:00:01");
  assert.equal(ticketGroup(ev, saleEpoch(ev)), "其他");
  assert.equal(saleTime({...ev, event_time: "24:60"}), "");
  assert.equal(saleTime({...ev, source_platform: "猫眼"}), "");
  assert.equal(ticketGroup({...ev, sale_status: "已延期"}, now), "其他");
  assert.equal(ticketGroup({...ev, sale_status: "已售罄"}, now), "缺货登记");
  assert.equal(ticketGroup({...ev, sale_status: "售票中"}, saleEpoch(ev)), "售票中");
  assert.equal(isTicket({category:"周边预售", sale_status:"预售中"}), false);
});

test("a standalone presale can show the announced performance without changing either time", () => {
  const { ticketPerformance, ticketCard, state } = frontend();
  const sale = { artist_id:"a", artist_name:"艺人", city:"广州", event_date:"2026-12-29", event_time:"11:16",
    title:"艺人「K.E.Y」广州站 · 优先购", category:"开票", description:"「K.E.Y」2027 年 1 月 30 日 19:00 演出。" };
  const show = {artist_id:"a", city:"广州", event_date:"2027-01-30", event_time:"19:00", category:"演出", title:"K.E.Y巡演广州站"};
  state.events = [sale, show];
  assert.equal(ticketPerformance(sale), show);
  assert.match(ticketCard(sale), /优先购[\s\S]*开票 12\.29 11:16[\s\S]*演出 2027-01-30 .*19:00/);
  for (const change of [{city:"杭州"}, {artist_id:"b"}, {event_date:"2028-01-30"}, {title:"跨年演出"}]) {
    assert.equal(ticketPerformance(sale, [{...show, ...change}]), null);
  }
  assert.equal(ticketPerformance(sale, [show, {...show, event_time:"14:00"}]), null);
});

test("change records for merged announcements resolve to one visible schedule entry", () => {
  const { initChanges, changeBadge, state } = frontend();
  const ev = {uid:"show", related:[{uid:"post"}]};
  initChanges([ev], [{uid:"post",kind:"补票",stamp:"2026-12-26 14:00"},{uid:"missing",kind:"新增"}]);
  assert.equal(state.changes.length,1);
  assert.equal(state.changes[0].event,ev);
  assert.match(changeBadge(ev), /补票/);
  initChanges([ev], []);
  assert.equal(changeBadge(ev),"");
});

test("artist works deduplicates feed and catalog entries and retains nested titles", () => {
  const { artistWorks } = frontend();
  const artist = {id:"a", works:[{title:"《片名》原声带",url:"https://example.org/album"}]};
  const fresh = {artist_id:"a",platform:"网易云",title:"新专辑《《片名》原声带》",url:"https://example.org/new"};
  const works = artistWorks(artist, [fresh, {...fresh, artist_id:"b", title:"其他"}]);
  assert.equal(works.length,1);
  assert.equal(works[0].title, "《片名》原声带");
  assert.equal(works[0].url,fresh.url);
  for (const id of ["0713","tianxiwei","maoxiaotong","yushuxin"]) assert.ok(artistWorks({id},[]).length);
});
test("a merged announcement keeps its primary ID, other artists and pre-existing bookmarks", () => {
  const app = frontend();
  const ev = {occurrence_key:"concert", title:"演出官宣", event_date:"2027-01-01"};
  const rows = app.groupAnnouncements([
    {...ev, uid:"shared", artist_id:"a", priority:3, group_name:"0713"},
    {...ev, uid:"concert", artist_id:"b", display_title:"跨年之夜", group_name:"个人艺人"},
  ]);
  assert.equal(rows.length,1);
  assert.equal(rows[0].uid,"concert");
  assert.equal(rows[0].priority,3);
  assert.equal(rows[0].group_name,"跨团");
  assert.deepEqual([...rows[0].artists],["a","b"]);
  assert.equal(app.eventTitle(rows[0]),"跨年之夜");
  app.state.saved.add("shared");
  assert.ok(app.isSaved(rows[0]));
});

test("bookmark undo targets the original record even if a sync changed its numeric id", () => {
  const app = frontend();
  let undo;
  app.showToast = (message,_,callback) => {undo = callback;};
  app.state.events = [{id:12,uid:"one"}];
  app.toggleBookmark("12");
  assert.ok(app.state.saved.has("one"));
  app.state.events = [{id:12,uid:"other"}, {id:88,uid:"one"}];
  undo();
  assert.equal(app.state.saved.size,0);
});

test("day swipes cross month, leap year, and year boundaries", () => {
  const {shiftDate} = frontend();
  assert.equal(shiftDate("2026-12-31",1),"2027-01-01");
  assert.equal(shiftDate("2024-03-01",-1),"2024-02-29");
  assert.equal(shiftDate("2026-03-01",-1),"2026-02-28");
});

test("history from a different deployment falls back to the same complete snapshot", async () => {
  const app = frontend();
  const data = {history_batch:"one",generated_at:"2026-12-28 12:00",changes:[],feeds:[],events:[]};
  const calls = [];
  app.jsonRequest = async path => {
    calls.push(path);
    if (path.includes("history.json")) return {history_batch:"two", events:[],feeds:[]};
    return {...data, events:[{uid:"event"}],feeds:[{uid:"item"},{uid:"old",artist_id:"lihao"}]};
  };
  Object.assign(app.state,{view:"home",historyBatch:"one",sync:{}});
  app.window = {requestIdleCallback(){}};
  app.requestIdleCallback = () => {};
  app.scheduleHistory(data);
  const result = await Promise.all([app.ensureHistory(),app.ensureHistory()]);
  assert.deepEqual(result,[true,true]);
  assert.deepEqual(calls,["./data/history.json?batch=one","./data/site-data.json"]);
  assert.deepEqual(app.state.feeds.map(x=>x.uid),["item"]);
  assert.equal(app.state.historyBatch,"");
});
