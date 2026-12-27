// Maoyan dates describe performances. The separate sale_status is the ticket availability.
function eventCategory(ev) {
  return (ev.source_platform || ev.platform) === "猫眼" && ev.category === "开票" ? "演出" : ev.category;
}

function eventTitle(ev) {
  if (ev.saleReminder) return ev.title;
  if (ev.display_title) return ev.display_title;
  const raw = (ev.title || "").trim();
  if (ev.source_platform !== "微博" || ev.is_manual || !ev.uid?.startsWith("ev-")) return raw;
  const text = ev.description || raw;
  // A repost may contain a shortened link inside the first pair of book-title brackets.
  const work = [...text.matchAll(/《([^《》]{1,40})》/g)].find(m => !/https?:\/\//i.test(m[1]));
  const topics = [...text.matchAll(/#([^#]{4,32})#/g)].map(m => m[1])
    .filter(topic => !/\[超话\]|https?:\/\//i.test(topic));
  const comment = text.match(/(?:酷狗|网易云|QQ)(?:音乐)?(?:歌曲)?评论区/);
  if (comment && text.includes("空降")) return `${work?.[0] || ""}${comment[0]}互动`;
  const popUp = text.match(/快闪地址[：:]\s*([^\s，。]{3,35})/);
  if (popUp) return `${popUp[1]} · 快闪活动`;
  if (work && ["综艺", "影视", "活动", "演出"].includes(ev.category)) return work[0];
  const promo = text.match(/【([^\s【】]{2,25})\s*(?:新增)?宣发节奏】/);
  if (promo) return `${promo[1]} · 宣发安排`;
  const topic = topics.find(t => topics.includes(t + "阵容官宣")) || topics[0];
  if (topic && raw.length > 28) return topic;
  const announcement = raw.match(/内容[：:]\s*([^\s（(。！#：:]{2,24})/);
  if (announcement) return announcement[1].trim();
  const cleaned = raw.replace(/(?:《)?https?:\/\/[^\s》]+》?/gi, "").trim();
  const first = cleaned.split(/[。！？]/)[0];
  return (first.length >= 10 ? first : cleaned) || `${ev.artist_name} · ${ev.category}`;
}

// An untimed repost can refer to a ticket listing, but not to a specific session
// when there are two shows that day. Match a complete, distinctive hashtag only.
function listingReposts(events) {
  const listings = events.filter(e => !e.is_manual && e.uid && eventCategory(e) === "演出" &&
    (e.ticket_url || ["猫眼", "大麦"].includes(e.source_platform)) && e.title?.trim().length >= 8);
  const related = new Map();
  for (const ev of events) {
    if (ev.source_platform !== "微博" || !ev.uid?.startsWith("ev-") || ev.category !== "演出" ||
        ev.event_time || ev.is_manual || ev.ticket_url || ev.action_url || ev.sale_at || ev.sale_status || ev.price_info) continue;
    const tags = new Set([...(ev.description || ev.title || "").matchAll(/#([^#]{8,80})#/g)].map(m => m[1].trim()));
    if (!tags.size) continue;
    const matches = listings.filter(e => e.event_date === ev.event_date && tags.has(e.title.trim()) &&
      artistIds(ev).every(id => id && artistIds(e).includes(id)));
    if (matches.length !== 1) continue;
    const show = matches[0];
    if (["city", "venue", "end_date"].some(key => ev[key] && ev[key] !== show[key])) continue;
    if (!related.has(show)) related.set(show, []);
    related.get(show).push(ev);
  }
  return related;
}

// Combine reposts for display only. Keep the original records, links and saved UIDs available.
function groupAnnouncements(events) {
  const seen = new Map();
  const result = [];
  const groups = new Map();
  for (const ev of events) {
    if (!ev.occurrence_key || ev.is_manual) continue;
    if (!groups.has(ev.occurrence_key)) groups.set(ev.occurrence_key, []);
    groups.get(ev.occurrence_key).push(ev);
  }
  for (const [key, rows] of groups) {
    const primary = rows.find(row => row.uid === key) || rows[0];
    result.push({ ...primary, related: rows.filter(row => row !== primary),
      artists: [...new Set(rows.flatMap(artistIds))],
      group_name: rows.some(row => row.group_name !== primary.group_name) ? "跨团" : primary.group_name,
      priority: Math.max(...rows.map(row => row.priority || 0)),
      is_featured: rows.some(row => row.is_featured) });
  }
  if (groups.size) events = events.filter(e => !e.occurrence_key || e.is_manual);
  const related = listingReposts(events);
  const merged = new Set([...related.values()].flat());
  for (const ev of events) {
    if (merged.has(ev)) continue;
    if (related.has(ev)) {
      result.push({ ...ev, related: related.get(ev) });
      continue;
    }
    const eligible = ev.source_platform === "微博" && ev.uid?.startsWith("ev-") && ev.event_time &&
      ["演出", "活动", "综艺", "影视", "物料", "商务", "音乐", "直播"].includes(ev.category) &&
      !ev.is_manual && !ev.ticket_url && !ev.action_url && !ev.sale_status && !ev.price_info;
    if (!eligible) {
      result.push(ev);
      continue;
    }
    const title = eventTitle(ev);
    const broadcast = /晚会|卫视.*(?:盛典|演唱会)/.test(title) && title.length >= 7;
    const participants = broadcast ? "" : [...artistIds(ev)].sort().join(",");
    const key = JSON.stringify([ev.event_date, ev.event_time, eventEnd(ev), ev.city, ev.venue, participants, title]);
    const first = seen.get(key);
    if (first && title.length >= 5) {
      first.related.push(ev);
      first.artists = [...new Set([...artistIds(first), ...artistIds(ev)])];
      if (first.group_name !== ev.group_name) first.group_name = "跨团";
      first.priority = Math.max(first.priority || 0, ev.priority || 0);
      if (ev.is_featured) first.is_featured = ev.is_featured;
      if (ev.category === "演出") first.category = ev.category;
    } else {
      const item = { ...ev, related: [] };
      if (title.endsWith("评论区互动") || title.endsWith("· 快闪活动")) item.category = "活动";
      seen.set(key, item);
      result.push(item);
    }
  }
  return result;
}

function compareEvents(a, b) {
  return a.event_date.localeCompare(b.event_date) || (a.event_time || "00:00").localeCompare(b.event_time || "00:00")
    || (b.priority || 0) - (a.priority || 0);
}

function venueLabel(ev) {
  const place = ev.venue || "";
  if (ev.city && place.startsWith(ev.city)) return place.replace(/^(.{2,8})\s*\|\s*/, "");
  return [ev.city, place].filter(Boolean).join(" · ");
}

function shortDate(iso) { return iso.slice(5).replace("-", "."); }

function eventDates(ev) {
  const end = eventEnd(ev);
  const start = `${ev.event_date} ${getWeekday(ev.event_date)} ${ev.event_time || ""}`.trim();
  return end > ev.event_date ? `${start} 至 ${end}` : start;
}

function eventAction(ev) {
  if (/取消|延期|停售/.test(ev.sale_status || "")) return null;
  const url = safeUrl(ev.ticket_url) || safeUrl(ev.action_url);
  if (!url || eventEnd(ev) < todayISO()) return null;
  const ticketing = safeUrl(ev.ticket_url) || /(^|\.)maoyan\.com$|(^|\.)damai\.cn$/.test(new URL(url).hostname);
  const label = ticketing ? (ev.sale_status === "售票中" ? "去购票" : "查看票务") :
    ev.category === "周边预售" && url !== safeUrl(ev.source_url) ? "查看预售" : "查看原文";
  return { url, label };
}

function actionLink(action, cls) {
  return `<a class="${cls}" href="${esc(action.url)}" target="_blank" rel="noopener noreferrer">${action.label}${icon("arrowUpRight")}</a>`;
}

function savedKey(ev) { return ev.uid || String(ev.id); }
function isSaved(ev) { return state.saved.has(savedKey(ev)) || !!ev.related?.some(item => state.saved.has(savedKey(item))); }

// Keep previously bookmarked solo dates accessible only under 我的收藏.
// No saved IDs are sent to the server. Archived rows never enter the live calendar.
async function restoreBookmarks() {
  state.archiveChecked = true;
  const missing = new Set(state.saved);
  for (const ev of state.events) {
    for (const row of [ev, ...(ev.related || [])]) missing.delete(savedKey(row));
  }
  if (!missing.size) return;
  try {
    const previous = await jsonRequest("./data/previous-events.json");
    state.savedArchive = previous.filter(e => missing.has(e.uid)).map(e => ({
      ...e, id: "archive-" + e.uid, archived: true, sale_status: "", action_url: "", ticket_url: "",
    }));
  } catch {
    state.archiveChecked = false;
    return;
  }
  if (state.view === "schedule" && state.timeRange === "saved") renderSchedule();
}

function findScheduleEvent(id) {
  return state.events.find(e => String(e.id) === String(id)) || state.savedArchive.find(e => e.id === id);
}

function bookmarkButton(ev, text = false) {
  const label = isSaved(ev) ? "取消收藏" : "收藏";
  return `<button data-save-event="${esc(ev.id)}" class="${text ? "btn-ghost" : "icon-btn"} bookmark"
    aria-pressed="${isSaved(ev)}" title="${label}" aria-label="${label} ${esc(eventTitle(ev))}">
    ${icon("bookmark")}${text ? label : ""}</button>`;
}

function toggleBookmark(id, canUndo = true) {
  const ev = findScheduleEvent(id);
  if (!ev) return;
  const next = new Set(state.saved);
  const remove = isSaved(ev);
  for (const row of [ev, ...(ev.related || [])]) {
    if (remove) next.delete(savedKey(row));
    else next.add(savedKey(row));
  }
  if (!saveList(BOOKMARK_KEY, next)) return;
  state.saved = next;
  document.querySelectorAll(`[data-save-event="${CSS.escape(id)}"]`).forEach(button => {
    const focused = document.activeElement === button;
    const parent = button.parentElement;
    button.outerHTML = bookmarkButton(ev, button.classList.contains("btn-ghost"));
    if (focused) parent.querySelector(".bookmark")?.focus({ preventScroll: true });
  });
  if (state.view === "schedule" && state.timeRange === "saved") renderSchedule();
  if (typeof window !== "undefined") window.dispatchEvent(new Event("withyuan:bookmarks"));
  const undo = () => {
    const current = [...state.events,...state.savedArchive].find(row => savedKey(row) === savedKey(ev));
    if (current) toggleBookmark(String(current.id), false);
  };
  if (canUndo) showToast(isSaved(ev) ? "已收藏日程" : "已取消收藏", false, undo);
  else showToast("已撤销");
}

function verificationTag(ev) {
  if (!ev.verification || ev.is_manual || ev.archived) return "";
  return `<span class="verification ${ev.verification === "官宣" ? "official" : "pending"}" title="${esc(ev.verification_reason)}">${esc(ev.verification)}</span>`;
}

function isHighlight(ev) {
  return ev.is_featured || ev.priority >= 2 || ev.category === "路演";
}

function spotlight(events, home = false) {
  if (!home && (state.query || state.timeRange !== "upcoming" || state.scheduleDate || events.length < 2)) return "";
  const picks = events.filter(ev => isHighlight(ev) && !/取消|延期/.test(ev.sale_status || ""))
    .sort((a, b) => Number(!!b.is_featured) - Number(!!a.is_featured) || b.priority - a.priority || compareEvents(a, b));
  if (!picks.length) return "";
  state.focusIndex = (state.focusIndex + picks.length) % picks.length;
  const ev = picks[state.focusIndex];
  if (home) state.focusEvent = ev;
  const active = ev.event_date < todayISO();
  const days = Math.round((Date.parse(ev.event_date) - Date.parse(todayISO())) / 86400000);
  const countdown = active ? "进行中" : days === 0 ? "今天" : days === 1 ? "明天" : `还有 ${days} 天`;
  const date = shortDate(ev.event_date);
  const place = venueLabel(ev);
  const action = eventAction(ev);
  const id = esc(ev.id);
  return `<article class="ticket ${ev.group_name === "十个勤天" ? "ticket-green" : ""}" aria-label="近期重点">
    <div class="ticket-main">
      <div class="ticket-eyebrow">${icon("ticket")}近期重点<span></span>${esc(formatArtistLabel(ev))}
        ${ev.sale_status ? `<span></span>${esc(ev.sale_status)}` : ""}</div>
      <h1><button data-open-event="${id}">${esc(eventTitle(ev))}</button></h1>
      <div class="ticket-meta">
        <span>${icon("clock")}${date} ${getWeekday(ev.event_date)} ${esc(ev.event_time)}${eventEnd(ev) !== ev.event_date ? " – " + shortDate(eventEnd(ev)) : ""}</span>
        ${place ? `<span>${icon("pin")}${esc(place)}</span>` : ""}
      </div>
      <div class="ticket-actions">
        ${action ? actionLink(action, "btn-gold") : `<button class="btn-gold" data-open-event="${id}">查看详情${icon("right")}</button>`}
        <button class="btn-outline" data-ics-event="${id}">${icon("calendarPlus")}加入日历</button>
      </div>
    </div>
    <div class="ticket-stub">
      <span class="countdown">${countdown}</span>
      <strong>${date}</strong>
      <div class="soundwave" aria-hidden="true"></div>
      ${picks.length > 1 ? `<div class="page-turn">
        <button class="icon-btn" aria-label="上一条重点" data-focus-step="-1">${icon("left")}</button>
        <span>${state.focusIndex + 1} / ${picks.length}</span>
        <button class="icon-btn" aria-label="下一条重点" data-focus-step="1">${icon("right")}</button>
      </div>` : ""}
    </div>
  </article>`;
}

function eventRow(ev, today) {
  const iso = ev.event_date;
  const past = eventEnd(ev) < today;
  const category = eventCategory(ev);
  const action = eventAction(ev);
  const day = iso === today ? "今天" : iso < today && !past ? "进行中" : getWeekday(iso);
  const status = past ? "" : ev.sale_status;
  const end = eventEnd(ev);
  const details = [
    ev.event_time, end !== iso ? `至 ${shortDate(end)}` : "", venueLabel(ev), ev.price_info
  ].filter(Boolean);
  return `<article class="event-row ${iso === today ? "today" : ""}">
    <button class="event-main" data-open-event="${esc(ev.id)}">
      <span class="row-date"><strong>${shortDate(iso)}</strong><span>${day}</span></span>
      <span class="event-info">
        <span class="event-tags">${changeBadge(ev)}
          <span class="artist-badge ${groupBadgeClass(ev.group_name)}">${esc(formatArtistLabel(ev))}</span>
          <span>${esc(category)}</span>
          ${verificationTag(ev)}
          ${status ? `<span class="status ${status === "售票中" ? "selling" : ""}">${esc(status)}</span>` : ""}
          ${ev.is_manual ? "<span>个人记录</span>" : ""}
          ${ev.archived ? "<span>已存档</span>" : ""}
        </span>
        <span class="event-title">${esc(eventTitle(ev))}</span>
        ${details.length ? `<span class="event-meta">${details.map(esc).join(" · ")}</span>` : ""}
      </span>
    </button>
    <div class="row-actions">
      ${action ? actionLink(action, "text-link quick-link") : ""}
      ${/取消|延期/.test(status || "") ? "" : `<button class="icon-btn quick-ics" title="设置提醒" aria-label="设置提醒 ${esc(eventTitle(ev))}" data-ics-event="${esc(ev.id)}">${icon("bell")}</button>`}
      ${bookmarkButton(ev)}
    </div>
  </article>`;
}

function renderMiniCalendar(events) {
  const { miniYear: y, miniMonth: m } = state;
  const offset = (new Date(y, m, 1).getDay() + 6) % 7;
  const length = new Date(y, m + 1, 0).getDate();
  const today = todayISO();
  const cells = Array.from({ length }, (_, i) => {
    const iso = isoDate(new Date(y, m, i + 1));
    const list = events.filter(e => e.event_date <= iso && eventEnd(e) >= iso);
    const colors = [...new Set(list.map(e => groupDot(e.group_name)))];
    return `<button data-day="${iso}" aria-label="${m + 1}月${i + 1}日，${list.length} 条日程"
      aria-pressed="${state.scheduleDate === iso}" ${today === iso ? 'aria-current="date"' : ""}
      ${!i ? `style="grid-column: ${offset + 1}"` : ""}>
      ${i + 1}<span class="mini-dots">${colors.map(c => `<span class="dot ${c}"></span>`).join("")}</span></button>`;
  });
  $("miniCalendar").innerHTML = `<div class="section-header">
    <h2>${y}年${m + 1}月</h2>
    <div class="mini-nav">
      <button class="text-link" data-mini="0">今天</button>
      <button class="icon-btn" data-mini="-1" aria-label="上个月">${icon("left")}</button>
      <button class="icon-btn" data-mini="1" aria-label="下个月">${icon("right")}</button>
    </div>
    </div><div class="mini-grid">${[..."一二三四五六日"].map(day => `<span>${day}</span>`).join("")}${cells.join("")}</div>`;
}

function renderSchedule() {
  if (typeof rememberPage === "function") rememberPage();
  const { category, timeRange, scheduleDate } = state;
  const today = todayISO();
  const source = timeRange === "saved" ? state.events.concat(state.savedArchive).sort(compareEvents) : state.events;
  const events = source.filter(matchesGlobalFilter).filter(ev =>
    category === "全部" || (category === "重点" ? isHighlight(ev) : category === "票务" ? isTicket(ev) :
      category === "有变化" ? ev.changes?.length : eventCategory(ev) === category)
  );
  const visible = events.filter(ev => {
    if (timeRange === "saved" && !isSaved(ev)) return false;
    if (scheduleDate) return ev.event_date <= scheduleDate && eventEnd(ev) >= scheduleDate;
    return timeRange !== "upcoming" || eventEnd(ev) >= today;
  });
  if (timeRange !== "upcoming") {
    visible.sort((a, b) => {
      const pastA = eventEnd(a) < today, pastB = eventEnd(b) < today;
      if (pastA !== pastB) return pastA ? 1 : -1;
      return pastA ? -compareEvents(a, b) : compareEvents(a, b);
    });
  }
  $("spotlightMount").innerHTML = spotlight(visible);
  $("eventCount").textContent = visible.length;
  $("scheduleHeading").textContent = state.query ? "搜索结果" : "日程一览";
  if (typeof window === "undefined" || !window.WithGlass) for (const button of document.querySelectorAll("[data-range]")) button.setAttribute("aria-pressed", timeRange === button.dataset.range);
  for (const button of document.querySelectorAll("[data-cat]")) button.setAttribute("aria-pressed", category === button.dataset.cat);
  const other = $("scheduleFilters");
  other.value = [...other.options].some(o => o.value === category) ? category : "";
  other.parentElement.classList.toggle("is-active", !!other.value);

  const clearDate = scheduleDate ? `<button class="date-filter" data-day="${scheduleDate}">${scheduleDate} ${getWeekday(scheduleDate)}${icon("x")}</button>` : "";
  let lastMonth = "";
  const items = visible.map(ev => {
    const month = ev.event_date.slice(0, 7);
    const start = month !== lastMonth && !scheduleDate;
    lastMonth = month;
    return (start ? `<h3 class="month-heading">${month.slice(0, 4)}年${Number(month.slice(5))}月</h3>` : "") + eventRow(ev, today);
  });
  const empty = !events.length && !source.length ? `<div class="empty-state">还没有日程</div>` :
    timeRange === "saved" && !state.saved.size ? `<div class="empty-state">还没有收藏的日程<button class="text-link" data-reset>浏览日程</button></div>` :
    timeRange === "upcoming" && !scheduleDate && events.length ?
      `<div class="empty-state">暂无近期日程<button class="text-link" data-range="all">查看全部 ${events.length} 条</button></div>` : emptyState("日程");
  const hasUpdates = !items.length && category === "全部" && state.artist !== "全部" && !state.query && !scheduleDate && timeRange === "upcoming" &&
    state.feeds.some(matchesGlobalFilter);
  const noUpcoming = hasUpdates ? `<div class="empty-state">暂无近期日程
    <button class="text-link" data-jump-artist-view="feed" data-jump-artist-id="${esc(state.artist)}">查看${esc(state.artistMap.get(state.artist)?.name)}的动态${icon("right")}</button>
    ${events.length ? '<button class="text-link" data-range="all">查看过往日程</button>' : ""}</div>` : empty;
  const exportSaved = timeRange === "saved" && visible.length
    ? `<button class="text-link export-saved">${icon("calendarPlus")}导出收藏的 ${visible.length} 条日程</button>` : "";
  $("scheduleTimeline").innerHTML = clearDate + exportSaved + (items.join("") || noUpcoming);
  if (exportSaved) {
    $("scheduleTimeline").querySelector(".export-saved").onclick = () => openExportDialog(visible, "WithYUAN-Saved.ics");
  }
  renderMiniCalendar(timeRange === "saved" ? events.filter(isSaved) : events);
  $("favoriteMembers").innerHTML = state.artists.filter(a => state.starred.has(a.id)).map(a =>
    `<button data-profile="${esc(a.id)}">
      ${artistAvatar(a.id)}${esc(a.name)}
    </button>`).join("") || `<button data-manage>关注艺人</button>`;
}

function changeInfo(change) {
  const source = change.source_uid && state.events.find(row => row.uid === change.source_uid);
  const url = safeUrl(source?.source_url);
  const link = url ? actionLink({url, label:"开票公告"}, "text-link") : "";
  return `<div class="change-info"><b>${esc(change.kind)}</b> ${esc(changeText(change))}
    <small>${esc(change.stamp)} ${link}</small></div>`;
}

function openEventDrawer(id) {
  const ev = findScheduleEvent(id);
  if (!ev) return;
  $("drawerCategory").textContent = [eventCategory(ev), ev.sale_status].filter(Boolean).join(" · ");
  const action = eventAction(ev);
  const source = safeUrl(ev.source_url);
  const cover = safeUrl(ev.cover_url);
  const canDelete = ev.is_manual && (!state.isStatic || id.startsWith("local-"));
  const rows = [
    [eventCategory(ev) === "开票" ? "开票" : "时间", eventDates(ev)], ["地点", venueLabel(ev)],
    ["票价", ev.price_info], ["来源", [...new Set([ev.source_platform, ev.source_name])].filter(Boolean).join(" · ")],
    [ev.verification, ev.verification_reason],
  ].filter(([, value]) => value);
  $("drawerBody").innerHTML = `<h2 id="drawerTitle">${esc(eventTitle(ev))}</h2>
    <div class="drawer-artists">${itemArtists(ev).map(id => state.artistMap.get(id)).filter(Boolean).map(profileButton).join("")}</div>
    ${(ev.changes || []).slice(0, 4).map(changeInfo).join("")}
    <dl>${rows.map(([label, value]) => `<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>
    <div class="drawer-actions">
      ${window.openPlanEditor && ["演出","开票","路演","活动"].includes(eventCategory(ev)) ?
        `<button class="btn-primary" data-plan-event>${icon("ticket")}${window.WithGlass.hasPlan(state, ev) ? "编辑追演" : "加入追演"}</button>` : ""}
      ${action ? actionLink(action, "btn-primary") : ""}
      ${/取消|延期|停办/.test(ev.sale_status) ? "" : `<button class="${action ? "btn-ghost" : "btn-primary"}" data-ics-event="${esc(id)}">${icon("calendarPlus")}加入日历</button>`}
      ${bookmarkButton(ev, true)}
      ${source && source !== action?.url ? actionLink({ url: source, label: "原文" }, "text-link") : ""}
    </div>
    ${cover ? `<button class="drawer-cover" aria-label="查看大图"><img src="${esc(proxyImg(cover))}" referrerpolicy="no-referrer" alt=""/></button>` : ""}
    ${ev.description && ev.description !== eventTitle(ev) ? `<p>${esc(ev.description)}</p>` : ""}
    ${(ev.related || []).filter(row => safeUrl(row.source_url) && row.source_url !== ev.source_url)
      .map(row => actionLink({ url: safeUrl(row.source_url), label: esc(row.source_name || "相关原文") }, "text-link related-source")).join("")}
    ${canDelete ? `<button class="btn-danger" data-delete-event="${esc(id)}">删除日程</button>` : ""}`;
  const plan = $("drawerBody").querySelector("[data-plan-event]");
  if (plan) plan.onclick = () => {
    closeModal("eventDrawer");
    window.openPlanEditor(state, ev);
  };
  if (cover) {
    const img = $("drawerBody").querySelector(".drawer-cover");
    img.onclick = () => openLightbox([cover]);
    img.firstChild.onerror = () => img.remove();
  }
  openModal("eventDrawer");
}

function bindSchedule() {
  const top = ["全部", "重点", "演出", "票务", "有变化", "影视"];
  $("categoryFilters").innerHTML = top.map(c => `<button class="pill" data-cat="${c}">${c}</button>`).join("");
  $("scheduleFilters").innerHTML = '<option value="">更多</option>' +
    CATEGORIES.filter(c => !top.includes(c)).map(c => `<option>${c}</option>`).join("");
  $("scheduleFilters").onchange = e => updateFilters({ category: e.target.value || "全部" });
  $("view-schedule").addEventListener("click", e => {
    const button = e.target.closest("button");
    if (!button) return;
    const d = button.dataset;
    if (d.range && !button.closest(".glass-options")) updateFilters({ timeRange: d.range });
    if (d.cat) updateFilters({ category: d.cat });
    if (d.focusStep) {
      state.focusIndex += Number(d.focusStep);
      renderSchedule();
      $("view-schedule").querySelector(`[data-focus-step="${d.focusStep}"]`)?.focus({ preventScroll: true });
    }
    if (d.mini && d.mini !== "0") {
      state.scheduleDate = "";
      const month = new Date(state.miniYear, state.miniMonth + Number(d.mini), 1);
      state.miniYear = month.getFullYear();
      state.miniMonth = month.getMonth();
      renderSchedule();
    }
    if (d.day || d.mini === "0") {
      const day = d.day || todayISO();
      if (day < todayISO() && state.timeRange === "upcoming") state.timeRange = "all";
      state.scheduleDate = d.day && state.scheduleDate === day ? "" : day;
      state.miniYear = Number(day.slice(0, 4));
      state.miniMonth = Number(day.slice(5, 7)) - 1;
      render();
    }
  });
}
