// Stable identity colours also give missing or blocked portraits a distinct monogram.
const artistColors = {
  "0713": "#304d72", zhangyuan: "#305b9b", suxing: "#9e5140", luhu: "#28685f",
  chenchusheng: "#8a5a2e", wangyuexin: "#815178", wangzhengliang: "#436890",
  sgqt: "#52743d",
  huangzihongfan: "#986019", yushuxin: "#a44472", tianxiwei: "#7b528e", maoxiaotong: "#226979",
};
const screenWorks = {
  "0713": [["快乐再出发", "综艺 · 芒果TV", "https://www.mgtv.com/h/457910.html"]],
  tianxiwei: [["卿卿日常", "饰 李薇 · 爱奇艺", "https://www.iqiyi.com/a_2cjqc7pbz6d.html"]],
  maoxiaotong: [["云襄传", "饰 舒亚男 · 爱奇艺", "https://www.iqiyi.com/a_19tfhh9m4mt.html"]],
  yushuxin: [["苍兰诀", "饰 小兰花 · 爱奇艺", "https://www.iqiyi.com/a_fxzcys7jh5.html"]],
};

function artistColor(id) {
  return Object.hasOwn(artistColors, id) ? artistColors[id] : "#365c80";
}

function artistAvatar(id) {
  const artist = state.artistMap.get(id);
  if (!artist) return "";
  const text = id === "0713" ? id : artist.name.slice(-1);
  const portrait = safeUrl(artist.avatar_url);
  const src = /\.music\.126\.net\//.test(portrait) && !portrait.includes("?") ? portrait + "?param=240y240" : portrait;
  return `<span class="portrait${text.length > 1 ? " portrait-wide" : ""}" style="--accent:${artistColor(id)}" aria-hidden="true">
    ${esc(text)}${src ? `<img alt="" src="${esc(proxyImg(src))}" loading="lazy" decoding="async" referrerpolicy="no-referrer">` : ""}
  </span>`;
}

function profileButton(artist) {
  return `<button class="person-link" data-profile="${esc(artist.id)}">${artistAvatar(artist.id)}<span>${esc(artist.name)}</span></button>`;
}

function followsButton(artist) {
  const on = state.starred.has(artist.id);
  return `<button class="follow-btn" aria-pressed="${on}" data-toggle-star="${esc(artist.id)}" aria-label="${on ? "取消关注" : "关注"}${esc(artist.name)}">
    ${icon("star")}${on ? "已关注" : "关注"}</button>`;
}

function renderArtistContext() {
  const personal = ["profile", "home"].includes(state.view);
  const artist = !personal && state.artistMap.get(state.artist);
  $("rosterBar").hidden = personal;
  $("chooseMember").hidden = state.group === "十个勤天";
  $("soloFilters").hidden = personal || state.group !== "个人艺人";
  $("starredOnlyBtn").hidden = !!artist;
  $("artistContext").hidden = !artist;
  $("artistContext").innerHTML = artist ? `<div class="selected-artist">
    <button class="person-link" data-profile="${esc(artist.id)}">${artistAvatar(artist.id)}
      <strong>${esc(artist.name)}</strong><span>${artist.is_group ? "团体主页" : "个人主页"}${icon("right")}</span></button>
    ${followsButton(artist)}<button class="icon-btn" data-select-artist="全部" aria-label="清除艺人选择">${icon("x")}</button>
    </div>` : "";
}

function itemArtists(item) {
  return [...new Set([item.artist_id, ...artistIds(item)].filter(Boolean))];
}

function initChanges(events, history, stamp) {
  const index = new Map();
  for (const event of events) {
    event.changes = [];
    for (const row of [event, ...(event.related || [])]) {
      if (row.uid) index.set(row.uid, event);
    }
  }
  // Local servers have no deployment history. Compare persisted public fields on this device.
  if (!Array.isArray(history)) {
    const key = "withyuan_local_event_history_v1";
    const [previous, records = []] = storedList(key);
    const rows = events.filter(ev => !ev.is_manual && ev.uid);
    const snapshot = Object.fromEntries(rows.map(ev => [ev.uid, [eventDates(ev), ev.sale_status]]));
    const changes = [];
    if (previous && stamp) for (const ev of rows) {
      const old = previous[ev.uid];
      const [when, status] = snapshot[ev.uid];
      const kind = !old ? "新增" : old[0] !== when ? "改期" : status && old[1] !== status ?
        ({"已取消":"取消", "已改期":"改期", "已延期":"延期", "补票":"补票", "二次开票":"二次开票"})[status] || "票务变化" : "";
      if (kind) changes.push({ uid: ev.uid, stamp, kind, previous: old?.[kind === "改期" ? 0 : 1], value: kind === "改期" || !old ? when : status });
    }
    history = [...changes, ...records].filter(row => Date.now() - Date.parse(row.stamp.replace(" ", "T") + "+08:00") < 14 * 86400000).slice(0, 180);
    if (!state.isStatic) saveList(key, [snapshot, history]);
  }
  state.changes = [];
  for (const row of history) {
    const event = index.get(row.uid);
    if (!event || event.changes.some(x => x.stamp === row.stamp && x.kind === row.kind)) continue;
    event.changes.push(row);
    state.changes.push({ event, row });
  }
}

function changeBadge(ev) {
  const first = ev.changes?.[0];
  if (!first || first.kind === ev.sale_status) return "";
  return `<span class="change-tag" title="${esc(first.stamp)}">${esc(first.kind)}</span>`;
}

function changeText(change) {
  const { previous, value } = change;
  return [previous, value].filter(Boolean).join(" → ");
}

function updateRows(entries) {
  return entries.map(({ event, row }) => `<button class="update-line" data-open-event="${esc(event.id)}">
    <span class="change-tag">${esc(row.kind)}</span>
    <span><b>${esc(formatArtistLabel(event))} · ${esc(eventTitle(event))}</b>
      <small>${esc(changeText(row))}</small></span><time>${esc(row.stamp.slice(5, 10))}</time>
    </button>`).join("");
}

function updatesPanel(events) {
  const active = new Set(events);
  const changes = state.changes.filter(pair => active.has(pair.event));
  if (!changes.length) return "";
  return `<section class="hub-section"><div class="section-header"><h2>行程变化<span class="count">${changes.length}</span></h2>
    <small>近 14 天</small></div><div class="hub-panel">${updateRows(changes.slice(0, 4))}
    ${changes.length > 4 ? `<details><summary>再看 ${changes.length - 4} 条</summary>${updateRows(changes.slice(4))}</details>` : ""}</div></section>`;
}

function jumpButton(view, label, artist = "") {
  return `<button class="text-link" data-hub-view="${view}" data-scope="${esc(artist)}">${label}${icon("right")}</button>`;
}

function hubTickets(events, id = "") {
  const sales = ticketItems(events);
  if (!sales.length) return "";
  return `<section class="hub-section"><div class="section-header"><h2>票务</h2>${id ? "" : jumpButton("tickets", "全部票务")}</div>
    <div class="hub-panel">${sales.slice(0, 4).map(ev => {
      const action = ticketAction(ev);
      return `<div class="ticket-mini"><button data-open-event="${esc(ev.id)}">
        <span>${esc(formatArtistLabel(ev))} · ${esc(ticketWhen(ev) || shortDate(ev.event_date) + " 演出")}</span>
        <b>${esc(ticketTitle(ev))}</b></button>
        ${action ? `<a href="${esc(action.url)}" target="_blank" rel="noopener noreferrer">${esc(ticketLabel(ev))}${icon("arrowUpRight")}</a>` :
          `<button data-open-event="${esc(ev.id)}">${esc(ticketLabel(ev))}</button>`}</div>`;
    }).join("")}</div></section>`;
}

function agendaEntries(events, id = "") {
  const today = todayISO();
  const list = events.filter(ev => eventEnd(ev) >= today);
  const current = list.filter(ev => ev.event_date <= today);
  return current.length && !id ? current : list.slice(0, 4);
}

function hubAgenda(events, id = "") {
  const today = todayISO();
  const showing = agendaEntries(events, id);
  return `<section class="hub-section"><div class="section-header">
    <h2>${!id && showing[0]?.event_date <= today ? `今天 <small>${shortDate(today)} ${getWeekday(today)}</small>` : "近期日程"}</h2>${jumpButton("schedule", "全部日程", id)}</div>
    <div class="hub-panel">${showing.map(ev => eventRow(ev, today)).join("") || '<p class="brief-empty">暂无近期日程</p>'}</div></section>`;
}

function hubNews(items, id = "") {
  if (!items.length) return "";
  const fresh = items.filter(isNewFeed).length;
  const focus = id && artistFocus(id);
  const recent = focus === "actor" ? items.slice(0, 8).sort((a, b) =>
    Number(!!profileEmphasis(b, focus)) - Number(!!profileEmphasis(a, focus))) : items;
  return `<section class="hub-section hub-news"><div class="section-header">
    <h2>最新动态${fresh ? `<span class="new-label">${fresh} 条新动态</span>` : ""}</h2>${jumpButton("feed", "查看全部", id)}</div>
    <div class="news-grid">${recent.slice(0, 4).map(post => {
      const status = profileEmphasis(post, focus);
      return status ? `<div class="screen-news"><span class="change-tag">${status}</span>${socialCard(post)}</div>` : socialCard(post);
    }).join("")}</div></section>`;
}

function hubHeader(title, tools) {
  return `<div class="hub-header"><h1>${title}</h1><span class="sync-stamp"></span><div class="hub-tools">${tools}</div></div>`;
}

const BRIEF_VISIT_KEY = "withyuan_brief_visit_v1";

function rememberBriefVisit() {
  // The visit is on this device. A server change is new only if it came after
  // the last snapshot the person actually saw, even when synchronization lagged.
  if (!state.previousVisit) {
    const [visited, snapshot] = storedList(BRIEF_VISIT_KEY);
    state.previousVisit = { visited, snapshot };
  }
  const stamp = state.sync?.synced_at || state.generated;
  if (!stamp) return;
  try {
    localStorage.setItem(BRIEF_VISIT_KEY, JSON.stringify([Date.now(), stamp]));
  } catch { /* The current visit still has its in-memory baseline. */ }
}

function mutedEvents() {
  const muted = new Set();
  if (feedActivity.hidden.size) for (const post of state.feeds) {
    if (feedActivity.hidden.has(feedKey(post))) muted.add(postEvent(post));
  }
  return muted;
}

function homeContent() {
  const searching = !!state.query;
  const belongs = searching ? matchesGlobalFilter : matchesFollowPreference;
  const posts = state.feeds.filter(belongs);
  const muted = searching ? new Set() : mutedEvents();
  const events = state.events.filter(e => (!searching && isSaved(e)) || (!muted.has(e) && belongs(e)));
  return { events, posts };
}

function briefSummary(events, posts, today = todayISO(), now = Date.now()) {
  const previous = state.previousVisit?.snapshot;
  const relevant = new Set(events);
  const current = events.filter(e => eventEnd(e) >= today && !/取消|延期/.test(e.sale_status));
  const todayEvents = current.filter(e => e.event_date <= today);
  const soon = current.filter(e => e.event_date > today && Date.parse(e.event_date) - Date.parse(today) <= 7 * 86400000);
  const openings = ticketItems(current).filter(e => ticketGroup(e, now) === "即将开票");
  const changes = !previous ? [] : state.changes.filter(({ event, row }) => relevant.has(event) && row.stamp > previous);
  const fresh = posts.filter(isNewFeed);
  const urgent = pair => /补票|二次开票|开售|取消|改期|延期/.test(pair.row.kind) || isSaved(pair.event);
  const summaries = [];
  if (todayEvents.length) summaries.push("今天 " + todayEvents.length + " 项");
  if (openings.length) summaries.push(openings.length + " 场待开票");
  if (changes.length) summaries.push(changes.length + " 条变动");
  if (fresh.length) summaries.push(fresh.length + " 条新动态");
  if (!summaries.length && soon.length) summaries.push("近 7 天 " + soon.length + " 项");

  const rows = [];
  const shown = new Set();
  const addEvent = (event, label, note, kind) => {
    if (shown.has(event)) return;
    shown.add(event);
    rows.push({ event, label, note, kind, title: eventTitle(event), artist: formatArtistLabel(event) });
  };
  function addChange({event, row}) {
    const detail = changeText(row).replace(/\d{4}-(\d\d)-(\d\d)/g, "$1.$2");
    addEvent(event, row.kind, detail, "change");
  }
  function addPost(post) {
    const event = postEvent(post);
    if (event && (shown.has(event) || event === state.focusEvent)) return;
    const title = (post.title || post.content || post.author || "").replace(/https?:\/\/\S+|\[超话\]|\u200b/g, "").trim();
    if (!title) return;
    rows.push({ post, event, title, label: isNewFeed(post) ? "新动态" : post.category || "动态",
      artist: formatArtistLabel(post), note: relativeFeedTime(post.published_at), kind: "post" });
    if (event) shown.add(event);
  }
  const active = changes.filter(pair => eventEnd(pair.event) >= today || isSaved(pair.event));
  active.filter(urgent).forEach(addChange);
  for (const sale of openings.filter(e => saleTime(e))) addEvent(sale, "开票", ticketWhen(sale), "sale");
  for (const event of todayEvents) addEvent(event, "今天", event.event_time || "全天", "date");
  const routine = active.filter(pair => !urgent(pair));
  routine.slice(0, 1).forEach(addChange);
  fresh.slice(0, 1).forEach(addPost);
  for (const sale of openings.filter(e => !saleTime(e))) addEvent(sale, "待开票", ticketWhen(sale), "sale");
  routine.slice(1).forEach(addChange);
  fresh.slice(1, 12).forEach(addPost);
  changes.filter(pair => eventEnd(pair.event) < today && !isSaved(pair.event)).forEach(addChange);
  // A first visit can be quiet. Lead with the next real date and a few public posts.
  if (rows.length < 3 && soon.length) {
    const next = soon.find(e => !shown.has(e) && e !== state.focusEvent);
    if (next) addEvent(next, shortDate(next.event_date), next.event_time, "date");
  }
  if (rows.length < 3) {
    for (const post of posts) {
      if (rows.length >= 3) break;
      if (!isNewFeed(post)) addPost(post);
    }
  }
  return { rows, summaries, hasUpdates: !!(changes.length || fresh.length),
    moreNews: fresh.length > 12 };
}

function briefRow({post, event, label, title, artist, note, kind}) {
  const url = post && !event && safeUrl(post.url);
  const tag = url ? "a" : "button";
  const destination = event ? `data-open-event="${esc(event.id)}"`
    : url ? `href="${esc(url)}" target="_blank" rel="noopener noreferrer"`
    : `data-hub-view="feed" data-scope="${esc(post.artist_id)}"`;
  const mark = post ? `data-brief-post="${esc(JSON.stringify(postKeys(post)))}"` : "";
  const timing = post?.published_at
    ? `<time data-published="${esc(post.published_at)}" title="${esc(post.published_at)}">${esc(note)}</time>`
    : esc(note);
  return `<${tag} class="brief-row" ${destination} ${mark}>
    <span class="brief-badge brief-${kind}">${esc(label)}</span>
    <span class="brief-text"><span><b>${esc(artist)}</b>
      ${event?.verification === "待确认" ? "<small>待确认</small>" : ""}<small>${timing}</small></span>
      <span class="brief-title">${esc(title)}</span>
    </span>${icon(url ? "arrowUpRight" : "right")}
  </${tag}>`;
}

function dailyBrief({ rows, summaries, hasUpdates, moreNews }) {
  if (!rows.length) return "";
  const today = todayISO();
  const date = shortDate(today) + " " + getWeekday(today);
  const label = summaries.map(summary => `<span>${esc(summary)}</span>`).join(" ") || "近期动态";
  const visit = hasUpdates && state.previousVisit?.visited
    ? '<small class="brief-since">上次访问以来</small>' : "";
  const expanded = !!state.briefExpanded;
  return `<section class="daily-brief hub-panel" aria-label="每日速览">
    <button class="brief-toggle" aria-expanded="${expanded}" aria-controls="briefRows">
      <strong>每日速览</strong><span class="brief-day">${date}</span>${visit}
      <span class="brief-counts" title="${esc(summaries.join(" · "))}">${label}</span>${icon("chevronDown")}
    </button>
    <div class="brief-rows" id="briefRows">
      ${rows.map(briefRow).join("")}
      ${moreNews ? jumpButton("fresh", "查看全部新动态") : ""}
    </div>
  </section>`;
}

function refreshDailyBrief() {
  const current = $("view-home").querySelector(".daily-brief");
  if (!current) return;
  const { events, posts } = homeContent();
  const fresh = document.createElement("template");
  fresh.innerHTML = dailyBrief(briefSummary(events, getSocialItems(posts)));
  if (!fresh.content.firstElementChild) return render();
  // Preserve the Glisse surface when marking one item read.
  for (const selector of [".brief-toggle", ".brief-rows"]) {
    current.querySelector(selector).replaceWith(fresh.content.querySelector(selector));
  }
}

// The spotlight includes a direct ticket action. A brief, on the other hand,
// only opens the date, so retain a purchase link in the ticket section.
function homeSections(events, posts, summary) {
  const lead = state.focusEvent;
  const highlights = summary.rows.slice(0, 3);
  const paired = new Set(highlights.map(row => row.event).filter(Boolean));
  const dated = new Set(highlights.filter(row => row.kind === "date").map(row => row.event));
  const sales = ticketItems(events.filter(e => e !== lead)).slice(0, 4);
  const agenda = agendaEntries(events.filter(e => e !== lead && !dated.has(e) && !sales.includes(e)));
  const updates = new Set(highlights.filter(row => row.kind === "change").map(row => row.event));
  const changes = events.filter(e => !updates.has(e) || e.changes?.length > 1);
  const covered = new Set([lead, ...agenda, ...sales, ...paired].filter(Boolean));
  const inBrief = new Set(highlights.map(row => row.post));
  const news = posts.filter(post => {
    if (inBrief.has(post)) return false;
    return !isCoveredListing(post, covered);
  });
  return { agenda, sales, changes, news };
}

// A linked post can add an artist's own words. Only suppress plain listings.
function isCoveredListing(post, covered) {
  return ["猫眼", "大麦", "票务"].includes(post.platform) && covered.has(postEvent(post));
}

function renderHome() {
  const stars = state.artists.filter(a => state.starred.has(a.id));
  const searching = !!state.query;
  const artists = searching ? state.artists.filter(a => matchesGlobalFilter({artist_id:a.id})) : stars;
  const { events, posts } = homeContent();
  const news = getSocialItems(posts);
  const manage = `<button class="text-link" data-manage>${icon("users")}全部艺人</button>`;
  const saved = `<button class="text-link" aria-label="我的收藏" data-hub-view="saved">${icon("bookmark")}<span><span class="tool-detail">我的</span>收藏</span></button>`;
  const accounts = `<a class="text-link account-shortcut" href="#accounts">${icon("users")}账号</a>`;
  const today = todayISO();
  const upcoming = events.filter(e => eventEnd(e) >= today);
  const tools = `<a class="text-link plan-link" href="#plan">${icon("ticket")}追演计划</a>${saved}${accounts}<button class="text-link" aria-label="订阅日历" data-hub-subscribe="all">${icon("calendarPlus")}<span>订阅<span class="tool-detail">日历</span></span></button>`;
  const roster = `<div class="home-roster">${artists.map(profileButton).join("")}
    ${!searching ? `<button data-manage class="person-link add-follow"><span>${icon("plus")}</span><span>全部艺人</span></button>` : ""}</div>`;
  const noMatch = searching && !artists.length && !events.length && !news.length;
  state.focusEvent = null;
  const feature = searching ? "" : spotlight(upcoming, true);
  const summary = searching ? null : briefSummary(events, news);
  const brief = summary ? dailyBrief(summary) : "";
  const sections = summary ? homeSections(events, news, summary) : { agenda: events, sales: events, changes: events, news };
  const overview = brief && feature ? `<div class="brief-line">${brief}${feature}</div>` : brief || feature;
  const empty = !searching && !stars.length && !events.length;
  const schedule = sections.agenda.length ? hubAgenda(sections.agenda) : "";
  const updates = hubNews(sections.news);
  const tickets = hubTickets(sections.sales);
  const shortcuts = !tickets ? `<section class="hub-section"><div class="section-header"><h2>快捷入口</h2></div>
    <div class="hub-panel hub-shortcuts">${manage}${jumpButton("schedule","全部日程")}${jumpButton("tickets","票务中心","all")}${jumpButton("accounts","账号导航","all")}</div></section>` : "";
  $("view-home").innerHTML = `${hubHeader(searching ? "搜索结果" : "我的关注", tools)}
    ${artists.length || !searching && !empty ? roster : ""}
    ${noMatch ? emptyState("内容") : empty ? `<div class="hub-empty">${manage}<h2>关注艺人，随时查看新动态</h2>
      <div class="home-roster">${state.artists.filter(a => a.group === "个人艺人").map(profileButton).join("")}</div></div>` :
      `${overview}
      <div class="hub-grid">
        ${schedule || updates}
        <aside>${tickets}${updatesPanel(sections.changes)}${shortcuts}</aside>
        ${schedule ? updates : ""}
      </div>`}`;
}

function artistWorks(artist, posts) {
  const items = (screenWorks[artist.id] || []).map(([title, detail, url]) => ({title, url, detail}));
  for (const post of posts) {
    if (!["网易云", "Apple Music"].includes(post.platform) || post.artist_id !== artist.id) continue;
    const title = post.title?.match(/《(.*)》/)?.[1] || post.title;
    items.push({ ...post, title, published_at: post.published_at?.slice(0, 10) });
  }
  items.push(...(artist.works || []));
  const seen = new Set();
  return items.filter(w => {
    if (!w.title || !safeUrl(w.url) || seen.has(w.title)) return false;
    seen.add(w.title);
    return true;
  }).slice(0, 5);
}

function profileTopicList(id) {
  const choices = {
    group: [["variety", "团综"], ["activity", "活动"], ["music", "作品"], ["goods", "周边"]],
    actor: [["screen", "影视"], ["activity", "线下"], ["business", "商务"], ["variety", "综艺"]],
    musical: [["stage", "现场"], ["theatre", "音乐剧"], ["music", "新歌"], ["variety", "综艺"]],
    singer: [["stage", "演出"], ["festival", "音乐节"], ["music", "音乐"], ["variety", "综艺"]],
  };
  return choices[artistFocus(id)].map(([value, label]) => ({ value, label }));
}

function inProfileTopic(item, topic, focus) {
  if (topic === "all") return true;
  const tags = itemTopics(item);
  if (topic === "festival") return /音乐节/.test([item.title, item.content, item.description].join(" "));
  if (topic === "activity" && (focus === "actor" || focus === "group")) {
    return tags.has("activity") || tags.has("stage") || focus === "group" && tags.has("live");
  }
  return tags.has(topic);
}

function profileEmphasis(post, focus) {
  // Only source wording can distinguish an airing title from a forthcoming one.
  if (focus !== "actor" || !officialFeed(post) || !itemTopics(post).has("screen")) return "";
  const text = [post.title, post.content].join(" ");
  if (/正在热播|正在播出|热播中|更新至第|正在上映/.test(text)) return "播出动态";
  if (/即将开播|开播预告|即将上映|待播|首播定档/.test(text)) return "待播预告";
  return "";
}

function profileChannels(artist, events, posts, works) {
  const focus = artistFocus(artist.id);
  const topics = profileTopicList(artist.id).filter(({ value }) =>
    events.some(e => inProfileTopic(e, value, focus)) ||
    posts.some(f => inProfileTopic(f, value, focus)) ||
    works.some(w => workMatchesTopic(w, value)));
  return [{ value: "all", label: "全部" }, ...topics];
}

function workMatchesTopic(work, topic) {
  if (topic === "all") return true;
  const key = work.detail ? (work.detail.startsWith("饰 ") ? "screen" : "variety") : "music";
  return key === topic;
}

function worksPanel(works, focus) {
  if (!works.length) return "";
  const title = focus === "group" ? "团体作品"
    : works.every(w => !w.detail) ? "音乐作品" : works.every(w => w.detail?.startsWith("饰 ")) ? "影视作品" : "代表作品";
  return `<section class="hub-section"><div class="section-header"><h2>${title}</h2></div>
    <div class="hub-panel">${works.map(w => `<a href="${esc(safeUrl(w.url))}" class="work-link" target="_blank" rel="noopener noreferrer">
      ${safeUrl(w.cover_url) ? `<img src="${esc(proxyImg(w.cover_url))}" loading="lazy" referrerpolicy="no-referrer" alt="">` : ""}
      <span><b>${esc(w.title)}</b><small>${esc(w.detail || [w.platform, w.published_at].filter(Boolean).join(" · "))}</small></span>
      ${icon("arrowUpRight")}</a>`).join("")}</div></section>`;
}

function renderProfile() {
  const artist = state.artistMap.get(state.profileId);
  if (!artist) {
    $("view-profile").innerHTML = '<div class="empty-state">找不到这位艺人<a href="#home" class="text-link">返回我的关注</a></div>';
    return;
  }
  const id = artist.id;
  const focus = artistFocus(id);
  const mine = item => itemArtists(item).includes(id);
  const muted = mutedEvents();
  const events = state.events.filter(e => mine(e) && (!muted.has(e) || isSaved(e)));
  const posts = getSocialItems(state.feeds.filter(mine));
  const works = artistWorks(artist, posts);
  const topics = profileChannels(artist, events, posts, works);
  const links = artist.accounts.filter(a => a.is_verified_profile && a.enabled !== false && safeUrl(a.url)).slice(0, 5);
  const returnLink = `<button class="text-link" data-back>${icon("left")}返回</button>`;
  const profile = `<div class="profile-banner" style="--accent:${artistColor(id)}">${artistAvatar(id)}
    <div><small>${esc(artist.group_label)}</small><h1>${esc(artist.name)}</h1>
      <div class="profile-actions">${followsButton(artist)}
      <button class="btn-outline" data-hub-subscribe="${esc(id)}">${icon("calendarPlus")}订阅日历</button>
      <button class="btn-outline profile-preferences" data-preferences="${esc(id)}" title="关注偏好" aria-label="关注偏好">
        ${icon("sliders")}<span>关注偏好</span></button></div>
    </div></div>`;
  const accounts = `<section class="hub-section"><div class="section-header"><h2>账号</h2>${jumpButton("accounts", "全部账号", id)}</div>
    <div class="hub-panel">${links.map(a => `<a class="profile-account" href="${esc(safeUrl(a.url))}" target="_blank" rel="noopener noreferrer">
     <b>${esc(a.platform)}</b><span>${esc(a.name)}</span>${icon("arrowUpRight")}</a>`).join("") || jumpButton("accounts","查看平台入口",id)}</div></section>`;
  $("view-profile").innerHTML = `<div class="profile-back">${returnLink}<span class="sync-stamp"></span></div>
    ${profile}<div class="profile-channel-bar">
      <div id="profileTopics" ${topics.length < 2 ? "hidden" : ""}></div>
      <div class="profile-links">
        ${ticketItems(events).length ? jumpButton("tickets", "全部票务", id) : ""}
        ${events.some(e => eventEnd(e) < todayISO()) ? jumpButton("past", "日程记录", id) : ""}
      </div>
    </div>
    <div id="profileContent" class="hub-grid"></div>`;
  const host = $("profileTopics");
  function selectTopic(value) {
    state.profileChannel = { id, value };
    const matches = item => inProfileTopic(item, value, focus);
    const filtered = events.filter(matches);
    const dates = agendaEntries(filtered, id);
    const covered = new Set(dates);
    const news = posts.filter(post => matches(post) && !isCoveredListing(post, covered));
    const selectedWorks = worksPanel(works.filter(w => workMatchesTopic(w, value)), focus);
    const upcoming = dates.length > 0;
    const agenda = upcoming ? hubAgenda(filtered, id) : "";
    const past = !upcoming && !news.length && !selectedWorks && filtered.length
      ? `<section class="hub-section"><div class="section-header"><h2>过往日程</h2></div>
        <div class="hub-panel">${filtered.slice(-4).reverse().map(e => eventRow(e, todayISO())).join("")}</div></section>` : "";
    const content = $("profileContent");
    const insights = hubNews(news, id);
    const primary = agenda || insights || selectedWorks || past;
    const extra = primary === insights ? "" : insights;
    const discography = primary === selectedWorks ? "" : selectedWorks;
    const shows = hubTickets(filtered.filter(e => !covered.has(e) || saleTime(e)), id);
    const right = focus === "actor" || !agenda ? discography + shows : shows + discography;
    content.innerHTML = `${primary}<aside>${updatesPanel(filtered)}${right}${accounts}</aside>${extra}`;
    if (window.WithGlass?.segments) {
      window.WithGlass.segments(host, topics, value, selectTopic, "频道", "topic");
    } else {
      host.innerHTML = topics.map(t => `<button class="pill" aria-pressed="${value === t.value}"
        data-topic="${t.value}">${t.label}</button>`).join("");
      host.onclick = e => {
        const channel = e.target.closest("[data-topic]");
        if (channel) selectTopic(channel.dataset.topic);
      };
    }
  }
  const selected = state.profileChannel;
  selectTopic(selected?.id === id && topics.some(t => t.value === selected.value) ? selected.value : "all");
}

function showProfile(id) {
  if (!state.artistMap.has(id)) return;
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  const route = `#profile/${encodeURIComponent(id)}`;
  if (location.hash === route) return;
  state.returnTo = location.hash || "#home";
  location.hash = route;
}

function bindHub() {
  document.addEventListener("error", e => {
    if (e.target.matches?.(".portrait img,.work-link img,.ticket-poster")) e.target.remove();
  }, true);
  document.addEventListener("click", ev => {
    const button = ev.target.closest("button");
    if (!button) return;
    const d = button.dataset;
    if (d.profile) return showProfile(d.profile);
    if (d.preferences) return window.openPreferences?.(state.artistMap.get(d.preferences));
    if (d.hubSubscribe) return openSubscription(d.hubSubscribe);
    if ("back" in d) {
      if (state.returnTo) history.back();
      else location.hash = "home";
      return;
    }
    if (d.remind) return openReminder(d.remind, "sale" in d ? "sale" : "");
    if ("manage" in d && !$("memberDialog").open) return $("chooseMember").click();
    if (d.hubView) {
      const target = d.hubView;
      const query = state.query;
      const fromHome = state.view === "home";
      resetFilters();
      if (target === "saved") state.timeRange = "saved";
      else if (d.scope && d.scope !== "all") {
        state.artist = d.scope;
        state.group = state.artistMap.get(d.scope).group;
      } else if (fromHome && !d.scope) {
        if (!query) state.starredOnly = state.starred.size > 0;
        else state.query = $("searchInput").value = query;
      }
      if (target === "past") state.timeRange = "all";
      if (target === "fresh") state.feedStatus = "新增";
      location.hash = ["past", "saved"].includes(target) ? "schedule" : target === "fresh" ? "feed" : target;
    }
  });
  $("view-home").addEventListener("click", e => {
    const toggle = e.target.closest(".brief-toggle");
    if (toggle) {
      state.briefExpanded = !state.briefExpanded;
      toggle.setAttribute("aria-expanded", state.briefExpanded);
      return;
    }
    const row = e.target.closest("[data-brief-post]");
    if (row) {
      const keys = JSON.parse(row.dataset.briefPost);
      const card = [...$("view-home").querySelectorAll(".feed-card")].find(el => el.dataset.postKeys === row.dataset.briefPost);
      // Let the link's default action run before replacing the brief.
      setTimeout(() => {
        if (card) markFeedCard(card, keys, true);
        else if (updateFeedHistory("read", keys, true)) refreshDailyBrief();
      }, 0);
    }

    const btn = e.target.closest("[data-focus-step]");
    if (!btn) return;
    state.focusIndex += Number(btn.dataset.focusStep);
    render();
    $("view-home").querySelector(`[data-focus-step="${btn.dataset.focusStep}"]`)?.focus({ preventScroll: true });
  });
}
