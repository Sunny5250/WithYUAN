// Stable identity colours also give missing or blocked portraits a distinct monogram.
const artistColors = {
  "0713": "#304d72", zhangyuan: "#305b9b", suxing: "#9e5140", luhu: "#28685f",
  chenchusheng: "#8a5a2e", wangyuexin: "#815178", wangzhengliang: "#436890",
  sgqt: "#52743d", jiangdunhao: "#8e5b33", luzhuo: "#7c5391", ligengyun: "#2b666a",
  lihao: "#916128", zhaoyibo: "#365b7b", zhuoyuan: "#227370", zhaoxiaotong: "#466a4b",
  hehaonan: "#ac4d48", chenshaoxi: "#55638a", wangyiheng: "#3a7048",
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
  const text = id === "0713" ? "07" : artist.name.slice(-1);
  const portrait = safeUrl(artist.avatar_url);
  const src = /\.music\.126\.net\//.test(portrait) && !portrait.includes("?") ? portrait + "?param=240y240" : portrait;
  return `<span class="portrait" style="--accent:${artistColor(id)}" aria-hidden="true">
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
  $("soloFilters").hidden = personal || state.group !== "个人艺人";
  $("starredOnlyBtn").hidden = !!artist;
  $("artistContext").hidden = !artist;
  $("artistContext").innerHTML = artist ? `<div class="selected-artist">
    <button class="person-link" data-profile="${esc(artist.id)}">${artistAvatar(artist.id)}
      <strong>${esc(artist.name)}</strong><span>个人主页${icon("right")}</span></button>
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
  return `<section class="hub-section"><div class="section-header"><h2>票务</h2>${jumpButton("tickets", "全部票务", id)}</div>
    <div class="hub-panel">${sales.slice(0, 4).map(ev => {
      const action = ticketAction(ev);
      return `<div class="ticket-mini"><button data-open-event="${esc(ev.id)}">
        <span>${esc(formatArtistLabel(ev))} · ${esc(ticketWhen(ev) || shortDate(ev.event_date) + " 演出")}</span>
        <b>${esc(ticketTitle(ev))}</b></button>
        ${action ? `<a href="${esc(action.url)}" target="_blank" rel="noopener noreferrer">${esc(ticketLabel(ev))}${icon("arrowUpRight")}</a>` :
          `<button data-open-event="${esc(ev.id)}">${esc(ticketLabel(ev))}</button>`}</div>`;
    }).join("")}</div></section>`;
}

function hubAgenda(events, id = "") {
  const today = todayISO();
  const list = events.filter(ev => eventEnd(ev) >= today);
  const current = list.filter(ev => ev.event_date <= today);
  const showing = current.length && !id ? current : list.slice(0, 4);
  return `<section class="hub-section"><div class="section-header">
    <h2>${current.length && !id ? `今天 <small>${shortDate(today)} ${getWeekday(today)}</small>` : "近期日程"}</h2>${jumpButton("schedule", "全部日程", id)}</div>
    <div class="hub-panel">${showing.map(ev => eventRow(ev, today)).join("") || '<p class="brief-empty">暂无近期日程</p>'}</div></section>`;
}

function hubNews(posts, id = "") {
  const items = getSocialItems(posts);
  if (!items.length) return "";
  const fresh = items.filter(isNewFeed).length;
  return `<section class="hub-section hub-news"><div class="section-header">
    <h2>最新动态${fresh ? `<span class="new-label">${fresh} 条新动态</span>` : ""}</h2>${jumpButton("feed", "查看全部", id)}</div>
    <div class="news-grid">${items.slice(0, 4).map(socialCard).join("")}</div></section>`;
}

function hubHeader(title, tools) {
  return `<div class="hub-header"><h1>${title}</h1><span class="sync-stamp"></span><div class="hub-tools">${tools}</div></div>`;
}

function renderHome() {
  const stars = state.artists.filter(a => state.starred.has(a.id));
  const searching = !!state.query;
  const artists = searching ? state.artists.filter(a => matchesGlobalFilter({artist_id:a.id})) : stars;
  const belongs = item => searching ? matchesGlobalFilter(item) : itemArtists(item).some(id => state.starred.has(id));
  const events = state.events.filter(e => belongs(e) || !searching && isSaved(e));
  const posts = state.feeds.filter(belongs);
  const manage = `<button class="text-link" data-manage>${icon("users")}全部艺人</button>`;
  const saved = `<button class="text-link" data-hub-view="saved">${icon("bookmark")}我的收藏</button>`;
  const accounts = `<a class="text-link account-shortcut" href="#accounts">${icon("users")}账号</a>`;
  const today = todayISO();
  const upcoming = events.filter(e => eventEnd(e) >= today);
  const tools = `${saved}${accounts}<button class="text-link" data-hub-subscribe="all">${icon("calendarPlus")}订阅日历</button>`;
  const roster = `<div class="home-roster">${artists.map(profileButton).join("")}
    ${!searching ? `<button data-manage class="person-link add-follow"><span>${icon("plus")}</span><span>全部艺人</span></button>` : ""}</div>`;
  const noMatch = searching && !artists.length && !events.length && !posts.length;
  const empty = !searching && !stars.length && !events.length;
  $("view-home").innerHTML = `${hubHeader(searching ? "搜索结果" : "我的关注", tools)}
    ${artists.length || !searching && !empty ? roster : ""}
    ${noMatch ? emptyState("内容") : empty ? `<div class="hub-empty">${manage}<h2>关注艺人，随时查看新动态</h2>
      <div class="home-roster">${state.artists.filter(a => a.group === "个人艺人").map(profileButton).join("")}</div></div>` :
      `${searching ? "" : spotlight(upcoming, true)}
      <div class="hub-grid">
        ${hubAgenda(events)}
        <aside>${hubTickets(events)}${updatesPanel(events)}
          ${!ticketItems(events).length ? `<section class="hub-section"><div class="section-header"><h2>快捷入口</h2></div><div class="hub-panel hub-shortcuts">${manage}${jumpButton("tickets","票务中心","all")}${jumpButton("accounts","账号导航","all")}</div></section>` : ""}
        </aside>${hubNews(posts)}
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

function worksPanel(artist, posts) {
  const works = artistWorks(artist, posts);
  if (!works.length) return "";
  return `<section class="hub-section"><div class="section-header"><h2>作品</h2></div>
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
  const mine = item => itemArtists(item).includes(id);
  const events = state.events.filter(mine);
  const posts = state.feeds.filter(mine);
  const links = artist.accounts.filter(a => a.is_verified_profile && a.enabled !== false && safeUrl(a.url)).slice(0, 5);
  const returnLink = `<button class="text-link" data-back>${icon("left")}返回</button>`;
  const profile = `<div class="profile-banner" style="--accent:${artistColor(id)}">${artistAvatar(id)}
    <div><small>${esc(artist.group_label)}</small><h1>${esc(artist.name)}</h1>
      <div class="profile-actions">${followsButton(artist)}
      <button class="btn-outline" data-hub-subscribe="${esc(id)}">${icon("calendarPlus")}订阅日历</button></div>
    </div></div>`;
  const accounts = `<section class="hub-section"><div class="section-header"><h2>账号</h2>${jumpButton("accounts", "全部账号", id)}</div>
    <div class="hub-panel">${links.map(a => `<a class="profile-account" href="${esc(safeUrl(a.url))}" target="_blank" rel="noopener noreferrer">
     <b>${esc(a.platform)}</b><span>${esc(a.name)}</span>${icon("arrowUpRight")}</a>`).join("") || jumpButton("accounts","查看平台入口",id)}</div></section>`;
  $("view-profile").innerHTML = `<div class="profile-back">${returnLink}<span class="sync-stamp"></span></div>
    ${profile}<div class="hub-grid">${hubAgenda(events, id)}
      <aside>${hubTickets(events, id)}${updatesPanel(events)}${worksPanel(artist, posts)}${accounts}</aside>${hubNews(posts,id)}
    </div>`;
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
      location.hash = target === "saved" ? "schedule" : target;
    }
  });
  $("view-home").addEventListener("click", e => {
    const btn = e.target.closest("[data-focus-step]");
    if (!btn) return;
    state.focusIndex += Number(btn.dataset.focusStep);
    renderHome();
    renderSyncStamp();
    $("view-home").querySelector(`[data-focus-step="${btn.dataset.focusStep}"]`)?.focus({ preventScroll: true });
  });
}
