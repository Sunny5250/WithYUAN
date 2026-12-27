"use strict";

const $ = (id) => document.getElementById(id);
const STARRED_KEY = "withyuan_starred_artists_v2";
const LOCAL_EVENTS_KEY = "withyuan_local_events_v2";
const BOOKMARK_KEY = "withyuan_saved_events_v1";
const FORMER_SGQT_IDS = new Set([
  "jiangdunhao", "luzhuo", "ligengyun", "lihao", "zhaoyibo",
  "zhuoyuan", "zhaoxiaotong", "hehaonan", "chenshaoxi", "wangyiheng",
]);
const CATEGORIES = ["开票", "周边预售", "路演", "演出", "活动", "影视", "综艺", "音乐", "直播", "路透", "物料", "商务"];
const VIEWS = { home: "我的关注", profile: "艺人主页", schedule: "日程", tickets: "票务", feed: "动态", calendar: "日历", accounts: "账号", plan: "追演计划", year: "年度回顾" };
const now = new Date();

function storedList(key, fallback = []) {
  try {
    const value = JSON.parse(localStorage.getItem(key));
    return Array.isArray(value) ? value : fallback;
  } catch {
    return fallback;
  }
}

function followId(id) {
  return FORMER_SGQT_IDS.has(id) ? "sgqt" : id;
}

function loadFollows() {
  const ids = storedList(STARRED_KEY, ["zhangyuan", "suxing", "luhu", "sgqt"]);
  const follows = new Set(ids.map(followId));
  if (ids.some(id => FORMER_SGQT_IDS.has(id))) {
    try { localStorage.setItem(STARRED_KEY, JSON.stringify([...follows])); } catch {}
  }
  return follows;
}

function saveList(key, values) {
  try {
    localStorage.setItem(key, JSON.stringify([...values]));
    return true;
  } catch {
    showToast("保存失败，请检查浏览器存储权限和可用空间");
    return false;
  }
}

const initialFilters = {
  group: "全部", artist: "全部", starredOnly: false, query: "",
  category: "全部", timeRange: "upcoming", focusIndex: 0, scheduleDate: "",
  platform: "全部", feedCategory: "全部", feedUrgentOnly: false, feedLimit: 18,
  feedRole: "全部", feedStatus: "全部", ticketType: "全部",
  accPlatform: "全部", accRole: "全部", profileOnly: false, selectedDate: "",
};
const state = {
  ...initialFilters,
  isStatic: !["localhost", "127.0.0.1", "[::1]"].includes(location.hostname) || location.pathname.includes("/docs/"),
  view: "home", profileId: "", changes: [],
  starred: loadFollows(),
  savedArchive: [],
  saved: new Set(storedList(BOOKMARK_KEY)),
  artists: [], artistMap: new Map(), events: [], feeds: [], sync: {}, xhsStatus: {},
  calYear: now.getFullYear(), calMonth: now.getMonth(),
  miniYear: now.getFullYear(), miniMonth: now.getMonth(),
};

const paths = {
  heart: "M12 21 3.8 13A5.5 5.5 0 0 1 12 5.5 5.5 5.5 0 0 1 20.2 13Z",
  bell: "M5 10a7 7 0 1 1 14 0v3l2 4H3l2-4ZM10 20a2 2 0 0 0 4 0",
  list: "M9 6h12M9 12h12M9 18h12M3 6h1M3 12h1M3 18h1",
  radio: "M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M7.8 7.8a6 6 0 0 0 0 8.4M16.2 7.8a6 6 0 0 1 0 8.4M5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14",
  calendar: "M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM7.5 3v4M16.5 3v4M3 10h18",
  calendarPlus: "M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM7.5 3v4M16.5 3v4M3 10h18M12 13v5M9.5 15.5h5",
  users: "M2 20v-1a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v1M12.5 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0M16 4a3.5 3.5 0 0 1 0 6.6M18 14a5 5 0 0 1 4 5v1",
  search: "M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0M15 15l5.5 5.5",
  plus: "M12 5v14M5 12h14",
  settings: "M4 7h4m5 0h7M4 17h8m5 0h3M13 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M17 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0",
  refresh: "M20 8.5a8.5 8.5 0 1 0 .3 6M20 3v5.5h-5.5",
  star: "m12 3 3 6 6.6.9-4.8 4.7 1.1 6.5-5.9-3.2-5.9 3.2 1.1-6.5L2.4 10 9 9Z",
  bookmark: "M5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16l-7-4.5Z",
  x: "M6 6l12 12M18 6 6 18", check: "m4 12 5 5L20 6", chevronDown: "m6 9 6 6 6-6",
  left: "m15 6-6 6 6 6", right: "m9 6 6 6-6 6", arrowUpRight: "M5 19 19 5M6 5h13v13",
  pin: "M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Zm-4.5 0a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2",
  play: "M6 4v16l13-8Z",
  ticket: "M3 5h18v5a2 2 0 0 0 0 4v5H3v-5a2 2 0 0 0 0-4ZM15 5v2M15 11v2M15 17v2",
  sliders: "M3 5h18M6 12h12M9 19h6",
};

function icon(name) {
  return `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"
    stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
}

function esc(value) {
  return String(value ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function safeUrl(url) {
  const value = String(url || "").trim();
  if (!/^https?:\/\//i.test(value)) return "";
  try { return new URL(value).href; } catch { return ""; }
}

function proxyImg(url) {
  const image = safeUrl(url);
  if (!image || state.isStatic) return image;
  return `/api/img-proxy?url=${encodeURIComponent(image)}`;
}

function showToast(message, offerSync = false, undo = null) {
  const toast = showToast.node ??= $("toast");
  (document.querySelector("dialog:modal") || document.body).append(toast);
  $("toastText").textContent = message;
  $("syncAction").hidden = !offerSync;
  $("undoAction").hidden = !undo;
  $("undoAction").onclick = undo ? () => {
    $("undoAction").hidden = true;
    undo();
  } : null;
  toast.classList.add("is-visible");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => {
    toast.classList.remove("is-visible");
    $("syncAction").hidden = true;
    $("undoAction").onclick = null;
  }, offerSync ? 12000 : undo ? 5200 : 2600);
}

function isoDate(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function todayISO() { return isoDate(new Date()); }
function getWeekday(iso) { return "周" + "日一二三四五六"[new Date(iso + "T00:00:00").getDay()]; }
function groupBadgeClass(group) {
  return { "十个勤天": "badge-sgqt", "跨团": "badge-cross", "个人艺人": "badge-solo" }[group] || "";
}
function groupDot(group) {
  return group === "十个勤天" ? "green" : group === "个人艺人" ? "amber" : "";
}
function artistIds(item) { return item.artists?.length ? item.artists : [item.artist_id]; }

function formatArtistLabel(item, full = false) {
  const names = artistIds(item).map(id => state.artistMap.get(id)?.name || item.artist_name).filter(Boolean);
  return full || names.length <= 2 ? names.join(" · ") : `${names.slice(0, 2).join(" · ")} +${names.length - 2}`;
}

function matchesGlobalFilter(item, searchText) {
  const ids = [...new Set([...artistIds(item), item.artist_id].filter(Boolean))];
  if (state.group === "十个勤天" && !ids.includes("sgqt")) return false;
  if (state.starredOnly && !(typeof matchesFollowPreference === "function"
    ? matchesFollowPreference(item) : ids.some(id => state.starred.has(id)))) return false;
  if (state.artist !== "全部" && !ids.includes(state.artist)) return false;
  if (state.group !== "全部" && item.group_name !== state.group && !ids.some(id => state.artistMap.get(id)?.group === state.group)) return false;
  if (!state.query) return true;
  // Array.filter passes its index as argument two. Only explicit strings override the default.
  const fields = typeof searchText === "string" ? searchText : [
    item.display_title, item.title, item.description, ...(item.related || []).flatMap(e => [e.title, e.description, e.source_name]),
    item.city, item.venue, item.event_date, item.sale_status,
    item.source_name, item.source_platform, item.content, item.platform, item.author, item.tags, eventCategory(item),
    item.group_name, item.artist_name, ...ids.flatMap(id => {
      const a = state.artistMap.get(id);
      return a ? [a.name, ...(a.aliases || [])] : [];
    }),
  ].join(" ");
  const haystack = fields.toLowerCase();
  return state.query.toLowerCase().split(/\s+/).every(term => haystack.includes(term));
}

function emptyState(type) {
  return `<div class="empty-state"><span>没有匹配的${type}</span><button class="text-link" data-reset>清除筛选</button></div>`;
}

async function jsonRequest(url, init) {
  const res = await fetch(url, init);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

// Only probe an API on loopback. Once a server is detected a failed request must not change save destinations.
async function readData(recheck = false) {
  if (!state.isStatic) {
    const res = await fetch("/api/events");
    if (res.ok && res.headers.get("content-type")?.includes("application/json")) {
      const [events, feeds, artists, xhs] = await Promise.all([
        res.json(), jsonRequest("/api/feeds"), jsonRequest("/api/artists"),
        jsonRequest("/api/xhs/status").catch(() => state.xhsStatus),
      ]);
      state.xhsStatus = xhs;
      return { ...events, feeds: feeds.feeds, artists: artists.artists };
    }
    if (state.loaded || (res.status !== 404 && !res.ok)) throw new Error("API unavailable");
    state.isStatic = true;
  }
  const path = "./data/site-data.json";
  if (!recheck) return readCurrent();
  return jsonRequest(`${path}?check=${Date.now()}`, { cache: "no-store" });
}

// Published sync timestamps are in China Standard Time, regardless of the viewer's time zone.
function syncDelayed(stamp, time = Date.now()) {
  const synced = stamp && Date.parse(stamp.replace(" ", "T") + "+08:00");
  return !synced || time - synced > 45 * 60000;
}

function syncLabel(stamp) {
  return stamp ? `上次同步 ${stamp.slice(5, 16).replace("-", "/")}` : "暂无同步记录";
}

function renderSyncStamp() {
  const stamp = state.sync.synced_at;
  const delayed = state.isStatic && syncDelayed(stamp);
  for (const el of document.querySelectorAll(".sync-stamp")) {
    el.textContent = syncLabel(stamp);
    el.title = stamp ? `${delayed ? "同步延迟 · " : ""}${stamp}${state.isStatic ? " 北京时间" : ""}` : "";
    el.classList.toggle("is-delayed", delayed);
  }
  const action = state.isStatic ? "检查更新" : "立即同步";
  $("refreshBtn").title = action;
  $("refreshBtn").setAttribute("aria-label", action);
}

function applyData(data) {
  // Keep the group headers in the same order in the filters, account list and forms.
  const order = ["0713", "十个勤天", "个人艺人"];
  state.artists = data.artists.filter(a => !FORMER_SGQT_IDS.has(a.id))
    .sort((a, b) => order.indexOf(a.group) - order.indexOf(b.group));
  state.artistMap = new Map(state.artists.map(a => [a.id, a]));
  $("soloFilters").innerHTML = state.artists.filter(a => a.group === "个人艺人").map(a =>
    `<button class="pill" data-select-artist="${esc(a.id)}">${esc(a.name)}</button>`).join("");
  state.events = groupAnnouncements(data.events.filter(e => e.is_manual || !FORMER_SGQT_IDS.has(e.artist_id)));
  if (state.isStatic) state.events = state.events.concat(storedList(LOCAL_EVENTS_KEY));
  state.events.sort(compareEvents);
  state.feeds = data.feeds.filter(f => !FORMER_SGQT_IDS.has(f.artist_id));
  state.sync = data.sync || {};
  state.generated = data.generated_at;
  state.historyBatch = data.history_batch || "";
  initChanges(state.events, data.changes, state.sync.synced_at);
  initFeedState(state.feeds);
  $("settingsBtn").hidden = state.isStatic;
  $("localHint").hidden = !state.isStatic;
  $("addEventBtn").disabled = !state.artists.length;
  const options = [...new Set(state.artists.map(a => a.group))].map(group => `<optgroup label="${esc(group)}">
    ${state.artists.filter(a => a.group === group).map(a => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join("")}</optgroup>`).join("");
  if (!$("addModalBackdrop").open) $("addEventArtistSelect").innerHTML = options;
  if (!$("settingsModalBackdrop").open) $("newAccArtist").innerHTML = options;
  state.loaded = true;
  $("loading").hidden = true;
  $("views").hidden = false;
  render();
}

let checking = false;
let lastChecked = 0;

function busyReading() {
  return document.hidden || document.querySelector('dialog[open], input:focus, select:focus, .view:not([hidden]) :is(.feed-expand[aria-expanded="true"],details[open],.feed-video)');
}

async function loadData({ manual = false, background = false } = {}) {
  if (state.isStatic && checking) return false;
  checking = state.isStatic;
  try {
    const data = await readData(manual || background);
    if (!Array.isArray(data.events) || !Array.isArray(data.artists) || !Array.isArray(data.feeds)) throw new Error("Invalid data");
    if (state.isStatic && state.loaded) {
      if (background && busyReading()) return false;
      const current = state.sync.synced_at || "";
      const incoming = data.sync?.synced_at || "";
      // Never roll back a newer snapshot if a CDN edge still serves the previous one.
      if (incoming < current || (incoming === current && (data.generated_at || "") <= (state.generated || ""))) {
        renderSyncStamp();
        return true;
      }
    }
    applyData(data);
    if (data.history_batch) scheduleHistory(data);
    else if (!state.archiveChecked && state.saved.size) restoreBookmarks();
    return true;
  } catch (err) {
    if (background) return false;
    console.error(err);
    if (!state.loaded) {
      $("loading").hidden = false;
      $("loading").className = "empty-state";
      $("loading").innerHTML = '加载失败<button class="text-link" data-retry>重新加载</button>';
    } else {
      showToast("刷新失败，已保留当前内容");
    }
    return false;
  } finally {
    checking = false;
    lastChecked = Date.now();
  }
}

function checkForUpdates() {
  if (!state.isStatic || !state.loaded || document.hidden) return;
  renderSyncStamp();
  if (!checking && Date.now() - lastChecked >= 60000 && !busyReading()) loadData({ background: true });
}

function showCheckResult(previous) {
  const stamp = state.sync.synced_at;
  const delayed = syncDelayed(stamp);
  const result = delayed ? "同步延迟" : stamp !== previous ? "已更新" : "暂无更新";
  const site = location.hostname === "sunny5250.github.io" && location.pathname.startsWith("/WithYUAN/");
  showToast(`${result} · ${syncLabel(stamp)}`, delayed && site);
}

async function triggerRefresh(notes = false) {
  const button = $("refreshBtn");
  if (button.disabled || checking) return;
  button.disabled = true;
  state.refreshing = true;
  window.WithGlass?.shell(state);
  try {
    if (state.isStatic) {
      const previous = state.sync.synced_at;
      if (await loadData({ manual: true })) showCheckResult(previous);
      return;
    }
    let message = "已刷新";
    if (state.loaded) {
      const res = await jsonRequest(notes ? "/api/xhs/sync" : "/api/refresh", { method: "POST" });
      const sync = res.sync || {};
      const xhs = sync.sources?.xhs_browser;
      if (res.status === "busy") message = "同步正在进行";
      else if (notes) message = xhs?.ok ? `已同步 ${xhs.count} 条笔记` : "笔记同步失败，请检查登录状态";
      else if (!sync.sources_ok && sync.sources_total) message = "同步失败，请检查数据源";
      else message = `新增 ${sync.new_events || 0} 条日程，${sync.new_feeds || 0} 条动态`;
    }
    if (await loadData()) showToast(message);
  } catch {
    showToast("同步失败，请重试");
  } finally {
    state.refreshing = false;
    window.WithGlass?.shell(state);
    button.disabled = false;
  }
}

function triggerXhsSync() { return triggerRefresh(true); }

async function triggerXhsLogin() {
  showToast("请在小红书窗口扫码");
  try {
    const res = await jsonRequest("/api/xhs/login", { method: "POST" });
    if (res.logged_in) state.xhsStatus.logged_in = true;
    showToast(res.logged_in ? "登录成功" : "未完成登录，请重试");
    if (state.view === "feed") renderFeed();
  } catch { showToast("无法打开登录窗口"); }
}
function starButton(artist) {
  const marked = state.starred.has(artist.id);
  const label = `${marked ? "取消关注" : "关注"}${artist.name}`;
  return `<button class="icon-btn member-star" data-toggle-star="${esc(artist.id)}" aria-label="${esc(label)}"
    title="${esc(label)}" aria-pressed="${marked}">${icon("star")}</button>`;
}

function renderMembers() {
  const groups = [...new Set(state.artists.map(a => a.group))];
  groups.sort((a,b) => Number(b === state.group) - Number(a === state.group));
  const all = state.artist === "全部";
  const active = id => `aria-pressed="${state.artist === id}"`;
  const browsing = ["home", "profile"].includes(state.view);
  $("memberTitle").textContent = browsing ? "全部艺人" : "选择艺人";
  $("memberStrip").innerHTML = (browsing ? "" : `<button class="member-all" data-select-artist="全部" aria-pressed="${all}">
    全部成员${all ? icon("check") : ""}</button>`) + groups.map(group => {
    const list = state.artists.filter(a => a.group === group);
    return `<h3><span class="dot ${groupDot(group)}"></span>${esc(list[0].group_label)}</h3>
      <div class="member-grid">${list.map(a => `<div class="member-pair">
        <button ${browsing ? "data-profile" : "data-select-artist"}="${esc(a.id)}" ${active(a.id)}>${artistAvatar(a.id)}${esc(a.name)}</button>${starButton(a)}
      </div>`).join("")}</div>`;
  }).join("");
}

function render() {
  if (!state.loaded) return;
  if (typeof window === "undefined" || !window.WithGlass) document.querySelectorAll("[data-group]").forEach(b => b.setAttribute("aria-pressed", b.dataset.group === state.group));
  $("starredOnlyBtn").setAttribute("aria-pressed", state.starredOnly);
  $("soloFilters").hidden = state.group !== "个人艺人";
  for (const b of $("soloFilters").children) b.setAttribute("aria-pressed", state.artist === b.dataset.selectArtist);
  $("memberLabel").textContent = state.group === "个人艺人" ? "选择艺人" : state.artistMap.get(state.artist)?.name || "全部成员";
  $("chooseMember").setAttribute("aria-label", "选择艺人，当前" + (state.artistMap.get(state.artist)?.name || state.group));
  $("chooseMember").setAttribute("aria-pressed", state.artist !== "全部" && state.group !== "个人艺人");
  renderArtistContext();
  if (state.view === "plan" || state.view === "year") {
    for (const id of ["artistContext","rosterBar","soloFilters"]) $(id).hidden = true;
    if (!window.WithGlass) $("view-plan").innerHTML = '<p class="empty-state">追演计划加载失败，请刷新页面。</p>';
  }
  const renderView = { home: renderHome, profile: renderProfile, tickets: renderTickets,
    schedule: renderSchedule, feed: renderFeed, calendar: renderCalendar, accounts: renderAccounts };
  renderView[state.view]?.();
  renderSyncStamp();
  window.WithGlass?.update(state);
  rememberPage();
}

function updateFilters(changes) {
  Object.assign(state, { focusIndex: 0, feedLimit: 18, selectedDate: "", scheduleDate: "" }, changes);
  render();
}

function resetFilters() {
  state.rawQuery = null;
  window.WithGlass?.expand(false);
  $("searchInput").value = "";
  $("searchBox").classList.remove("expanded");
  $("mobileSearch").setAttribute("aria-expanded", "false");
  const d = new Date();
  Object.assign(state, initialFilters, { miniMonth: d.getMonth(), miniYear: d.getFullYear() });
}

function switchView() {
  const [route, id] = location.hash.slice(1).split("/");
  state.view = Object.hasOwn(VIEWS, route) ? route : "home";
  if (state.view === "profile") {
    state.profileId = followId(id);
    if (state.profileId !== id) history.replaceState(null, "", "#profile/sgqt");
  }
  const restored = enterPage();
  if (restored === null && state.view === "home") resetFilters();
  if (restored !== null && window.WithGlass) window.WithGlass.expand(!!state.query && window.innerWidth <= 720);
  document.title = `${VIEWS[state.view]} · WithYUAN`;
  for (const tab of document.querySelectorAll("[data-view]")) {
    const active = tab.dataset.view === state.view || state.view === "profile" && tab.dataset.view === "home";
    if (active) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  const pageId = "view-" + (state.view === "year" ? "plan" : state.view);
  for (const page of document.querySelectorAll(".view")) page.hidden = page.id !== pageId;
  $(pageId).animate?.([{opacity: .45, transform: "translateY(4px)"}, {opacity: 1, transform: "translateY(0)"}],
    {duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 180, easing: "ease-out"});
  $("searchInput").placeholder = state.view === "accounts" ? "搜索成员、账号、平台" : "搜索艺人、城市、活动";
  render();
  restoreScroll(restored);
}

function openModal(id) {
  $(id).showModal();
  $(id).scrollTop = 0;
}
function closeModal(id) { $(id).close(); }

function openLightbox(images, index = 0) {
  if (!images.length) return;
  let i = index;
  function change(delta) {
    i = (i + delta + images.length) % images.length;
    $("lightboxImg").src = proxyImg(images[i]);
    $("lightboxCounter").textContent = images.length > 1 ? `${i + 1} / ${images.length}` : "";
  }
  $("lightboxPrev").hidden = $("lightboxNext").hidden = images.length === 1;
  $("lightboxPrev").onclick = () => change(-1);
  $("lightboxNext").onclick = () => change(1);
  let start;
  $("lightbox").ontouchstart = e => { start = e.touches.length === 1 ? e.touches[0] : null; };
  $("lightbox").ontouchend = e => {
    if (!start || e.touches.length) return;
    const end = e.changedTouches[0];
    const dx = end.clientX - start.clientX;
    if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(end.clientY - start.clientY) * 1.5) change(dx > 0 ? -1 : 1);
    start = null;
  };
  $("lightbox").onkeydown = e => {
    if (e.key === "ArrowLeft") change(-1);
    if (e.key === "ArrowRight") change(1);
  };
  change(0);
  openModal("lightbox");
}

function openEventForm(feed) {
  const form = $("addEventForm");
  form.reset();
  form.querySelector("details").open = false;
  const fields = form.elements;
  const group = state.artists.find(a => a.group === state.group);
  const selected = state.artistMap.get(state.view === "profile" ? state.profileId : state.artist) || group || state.artists[0];
  fields.artist_id.value = feed?.artist_id || selected.id;
  fields.category.value = CATEGORIES.includes(feed?.category) ? eventCategory(feed) : "演出";
  fields.event_date.value = (state.view === "calendar" ? state.selectedDate : state.scheduleDate) || todayISO();
  if (feed) {
    fields.title.value = (feed.title || feed.content || "").slice(0, 64);
    if ([...fields.source_platform.options].some(opt => opt.value === feed.platform)) fields.source_platform.value = feed.platform;
    fields.source_url.value = safeUrl(feed.url);
    fields.cover_url.value = safeUrl(feed.cover_url);
    fields.description.value = feed.content || "";
  }
  openModal("addModalBackdrop");
}

async function addEvent(e) {
  e.preventDefault();
  const form = e.currentTarget;
  const data = Object.fromEntries(new FormData(form));
  data.title = data.title.trim();
  if (!data.title) {
    form.elements.title.focus();
    return showToast("请填写日程名称");
  }
  if (data.source_url && !safeUrl(data.source_url)) {
    form.querySelector("details").open = true;
    form.elements.source_url.focus();
    return showToast("请填写有效的网页链接");
  }
  const button = form.querySelector("[type=submit]");
  button.disabled = true;
  try {
    if (state.isStatic) {
      const artist = state.artistMap.get(data.artist_id);
      const id = `local-${Date.now()}`;
      const ev = { ...data, id, uid: id, group_name: artist.group, artist_name: artist.name, artists: [artist.id],
        priority: ["开票", "周边预售"].includes(data.category) ? 2 : ["路演", "演出", "活动"].includes(data.category) ? 1 : 0,
        source_name: "个人记录", is_manual: 1 };
      if (!saveList(LOCAL_EVENTS_KEY, [...storedList(LOCAL_EVENTS_KEY), ev])) return;
      state.events.push(ev);
      state.events.sort(compareEvents);
    } else {
      await jsonRequest("/api/events", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
    }
    closeModal("addModalBackdrop");
    if (!state.isStatic && !(await loadData())) return;
    // Show the saved day even if the original filters excluded it.
    resetFilters();
    state.selectedDate = data.event_date;
    state.calYear = Number(data.event_date.slice(0, 4));
    state.calMonth = Number(data.event_date.slice(5, 7)) - 1;
    if (location.hash === "#calendar") switchView();
    else location.hash = "calendar";
    showToast("日程已保存");
  } catch { showToast("未能保存日程，请重试"); }
  finally { button.disabled = false; }
}

async function deleteEvent(button) {
  if (!button.dataset.confirm) {
    button.dataset.confirm = "yes";
    button.textContent = "确认删除";
    return;
  }
  const id = button.dataset.deleteEvent;
  button.disabled = true;
  try {
    const keep = e => String(e.id) !== id;
    if (state.isStatic) {
      if (!saveList(LOCAL_EVENTS_KEY, storedList(LOCAL_EVENTS_KEY).filter(keep))) return;
    } else {
      await jsonRequest(`/api/events/${encodeURIComponent(id)}`, { method: "DELETE" });
    }
    const removed = state.events.find(event => !keep(event));
    if (removed && state.saved.delete(savedKey(removed))) saveList(BOOKMARK_KEY, state.saved);
    state.events = state.events.filter(keep);
    closeModal("eventDrawer");
    render();
    showToast("日程已删除");
  } catch { showToast("删除失败，请重试"); }
  finally { button.disabled = false; }
}

function chooseGroup(group) {
  updateFilters({ group, artist: group === "十个勤天" ? "sgqt" : "全部", starredOnly: false, ticketType: "全部" });
}

function searchFor(value) {
  if (["profile","plan","year"].includes(state.view)) {
    location.hash = "schedule";
    Object.assign(state, initialFilters);
  }
  updateFilters({ query: value.trim(), rawQuery: value });
  if (window.scrollY > 80) window.scrollTo(0, 0);
}

function bindEvents() {
  document.querySelectorAll("i[data-icon]").forEach(el => el.outerHTML = icon(el.dataset.icon));
  $("addCategory").innerHTML = CATEGORIES.map(c => `<option>${c}</option>`).join("");
  if ($("shortcut")) $("shortcut").textContent = /mac/i.test(navigator.platform) ? "⌘ K" : "Ctrl K";
  window.addEventListener("hashchange", switchView);
  $("brandLink").addEventListener("click", () => {
    resetFilters();
    if (location.hash === "#home") switchView();
  });
  if (!window.WithGlass) $("groupFilters").addEventListener("click", e => {
    const tab = e.target.closest("[data-group]");
    if (tab) chooseGroup(tab.dataset.group);
  });
  $("starredOnlyBtn").onclick = () => updateFilters({ starredOnly: !state.starredOnly, artist: "全部" });
  $("chooseMember").onclick = $("manageStars").onclick = () => {
    renderMembers();
    openModal("memberDialog");
  };

  function toggleSearch(open) {
    if (window.WithGlass) return window.WithGlass.expand(open);
    $("searchBox").classList.toggle("expanded", open);
    $("mobileSearch").setAttribute("aria-expanded", open);
    if (open) $("searchInput").focus();
  }
  if (!window.WithGlass) $("mobileSearch").onclick = () => {
    const open = $("searchBox").classList.contains("expanded");
    if (open) {
      $("searchInput").value = "";
      updateFilters({ query: "" });
    }
    toggleSearch(!open);
  };
  if (!window.WithGlass) $("searchInput").oninput = e => searchFor(e.target.value);
  document.addEventListener("keydown", e => {
    if (document.querySelector("dialog[open]")) return;
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      toggleSearch(true);
      $("searchInput").select();
    }
    if (e.key === "Escape" && (document.activeElement === $("searchInput") || $("searchBox").classList.contains("expanded"))) {
      e.preventDefault();
      $("searchInput").value = "";
      toggleSearch(false);
      updateFilters({ query: "", rawQuery: null });
    }
  });
  if (!window.WithGlass) {
    $("refreshBtn").onclick = () => triggerRefresh();
    $("addEventBtn").onclick = () => openEventForm();
  }
  $("addEventForm").onsubmit = addEvent;
  $("addEventForm").addEventListener("invalid", e => {
    const details = e.target.closest("details");
    if (details) details.open = true;
  }, true);

  document.querySelectorAll("dialog").forEach(dialog => {
    dialog.addEventListener("close", () => {
      if (dialog.contains($("toast"))) document.body.append($("toast"));
    });
    dialog.addEventListener("click", e => {
      if (e.target !== dialog) return;
      const box = dialog.getBoundingClientRect();
      if (dialog.id === "lightbox" || e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom) dialog.close();
    });
  });
  document.addEventListener("click", e => {
    const button = e.target.closest("button");
    if (!button) return;
    const d = button.dataset;
    if (d.closeModal) return closeModal(d.closeModal);
    if ("retry" in d) return triggerRefresh();
    if ("reset" in d) {
      resetFilters();
      return render();
    }
    if (d.toggleStar) {
      if (!state.artistMap.has(d.toggleStar)) return;
      const next = new Set(state.starred);
      if (next.has(d.toggleStar)) next.delete(d.toggleStar);
      else next.add(d.toggleStar);
      if (!saveList(STARRED_KEY, next)) return;
      state.starred = next;
      if (!next.size) state.starredOnly = false;
      if ($("memberDialog").open) {
        renderMembers();
        document.querySelector(`#memberStrip [data-toggle-star="${CSS.escape(d.toggleStar)}"]`)?.focus({ preventScroll: true });
      }
      render();
      if (!$("memberDialog").open) {
        const name = state.artistMap.get(d.toggleStar)?.name || "";
        showToast((next.has(d.toggleStar) ? "已关注 " : "已取消关注 ") + name);
      }
    }
    if (d.selectArtist) {
      const ent = state.artistMap.get(d.selectArtist);
      const clear = button.closest("#soloFilters") && state.artist === d.selectArtist;
      closeModal("memberDialog");
      const group = ent?.group || (state.group === "十个勤天" ? "全部" : state.group);
      updateFilters({ artist: clear ? "全部" : d.selectArtist, group, starredOnly: false, ticketType: "全部" });
    }
    if (d.jumpArtistView) {
      resetFilters();
      state.artist = d.jumpArtistId;
      state.group = state.artistMap.get(state.artist).group;
      if (state.view === d.jumpArtistView) switchView();
      else location.hash = d.jumpArtistView;
    }
    if (d.promoteFeed) openEventForm(state.feeds.find(f => String(f.id) === d.promoteFeed));
    if (d.openEvent) openEventDrawer(d.openEvent);
    if (d.deleteEvent) deleteEvent(button);
    if (d.saveEvent) toggleBookmark(d.saveEvent);
    if (d.icsEvent) openReminder(d.icsEvent);
  });
}

document.addEventListener("DOMContentLoaded", () => {
  window.WithGlass?.init(state);
  bindPageHistory();
  bindEvents();
  bindSchedule();
  bindCalendar();
  bindFeed();
  bindAccounts();
  bindTickets();
  bindHub();
  bindSettings();
  switchView();
  loadData();
  setInterval(checkForUpdates, 5 * 60000);
  document.addEventListener("visibilitychange", checkForUpdates);
  window.addEventListener("pageshow", checkForUpdates);
});
