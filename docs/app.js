const DEFAULT_STARRED = ["zhangyuan", "suxing", "luhu"];
const STARRED_KEY = "withyuan_starred_artists_v2";
const LOCAL_EVENTS_KEY = "withyuan_local_events_v2";
const WEEKDAYS = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];

function loadStarred() {
  try {
    const raw = localStorage.getItem(STARRED_KEY);
    if (!raw) return new Set(DEFAULT_STARRED);
    const arr = JSON.parse(raw);
    return new Set(Array.isArray(arr) ? arr : DEFAULT_STARRED);
  } catch {
    return new Set(DEFAULT_STARRED);
  }
}

function saveStarred(setObj) {
  try {
    localStorage.setItem(STARRED_KEY, JSON.stringify(Array.from(setObj)));
  } catch {}
}

const state = {
  isStatic: false,
  view: "schedule",
  group: "全部",
  artist: "全部",
  starredOnly: false,
  starred: loadStarred(),
  category: "全部",
  timeRange: "upcoming",
  platform: "全部",
  feedCategory: "全部",
  feedUrgentOnly: false,
  accPlatform: "全部",
  accRole: "全部",
  radarExpanded: false,
  query: "",
  artists: [],
  artistMap: new Map(),
  events: [],
  feeds: [],
  sync: {},
  xhsStatus: { playwright_installed: false, logged_in: false },
  calYear: new Date().getFullYear(),
  calMonth: new Date().getMonth(),
  selectedDate: "",
  lightboxImages: [],
  lightboxIndex: 0,
};

function todayISO() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function daysBetween(targetISO) {
  const [y, m, d] = targetISO.split("-").map(Number);
  const now = new Date();
  const a = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const b = new Date(y, m - 1, d);
  return Math.round((b - a) / 86400000);
}

function formatCountdown(iso) {
  const diff = daysBetween(iso);
  if (diff === 0) return "今天";
  if (diff === 1) return "明天";
  if (diff > 1) return `${diff} 天后`;
  return `${Math.abs(diff)} 天前`;
}

function getWeekday(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return WEEKDAYS[new Date(y, m - 1, d).getDay()] || "";
}

function esc(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function safeUrl(url) {
  const s = String(url || "").trim();
  return /^https?:\/\//i.test(s) ? s : "";
}

function proxyImg(url) {
  if (!url) return "";
  if (url.startsWith("/") || url.startsWith("./")) return url;
  if (state.isStatic) return url;
  return `/api/img-proxy?url=${encodeURIComponent(url)}`;
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("is-visible");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.remove("is-visible"), 2800);
}

function groupBadgeClass(groupName) {
  if (groupName === "十个勤天") return "badge-sgqt";
  if (groupName === "跨团") return "badge-cross";
  return "";
}

function formatArtistLabel(item) {
  const ids = Array.isArray(item.artists) && item.artists.length ? item.artists : item.artist_id ? [item.artist_id] : [];
  if (ids.length <= 1) return item.artist_name || "张远";
  const names = ids
    .map((id) => (state.artistMap.get(id) ? state.artistMap.get(id).name : id))
    .filter(Boolean);
  if (names.length <= 2) return names.join(" · ");
  return `${names.slice(0, 2).join(" · ")} +${names.length - 2}`;
}

function matchesGlobalFilter(item) {
  const ids = Array.isArray(item.artists) && item.artists.length ? item.artists : item.artist_id ? [item.artist_id] : [];

  if (state.starredOnly) {
    if (!ids.some((id) => state.starred.has(id)) && !state.starred.has(item.artist_id)) {
      return false;
    }
  }
  if (state.artist !== "全部") {
    if (item.artist_id !== state.artist && !ids.includes(state.artist)) {
      return false;
    }
  }
  if (state.group !== "全部") {
    if (item.group_name === state.group) return true;
    if (item.group_name === "跨团") {
      return ids.some((id) => state.artistMap.get(id)?.group === state.group);
    }
    return false;
  }
  return true;
}

/* CLIENT-SIDE ICS GENERATION */
function icsEscape(val) {
  return String(val || "")
    .replace(/\\/g, "\\\\")
    .replace(/\n/g, "\\n")
    .replace(/,/g, "\\,")
    .replace(/;/g, "\\;");
}

function downloadICS(events, filename = "WithYUAN-Schedule.ics") {
  const nowStamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15) + "Z";
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//WithYUAN//0713 x SGQT Schedule//CN",
    "CALSCALE:GREGORIAN",
    "X-WR-CALNAME:WithYUAN · 0713 × 十个勤天行程",
  ];
  for (const ev of events) {
    const d = (ev.event_date || "").replace(/-/g, "");
    if (d.length !== 8) continue;
    const t = (ev.event_time || "").replace(/:/g, "");
    const prefix = ev.artist_name ? `[${ev.artist_name}] ` : "";
    lines.push("BEGIN:VEVENT");
    lines.push(`UID:${ev.uid || ev.id}@withyuan`);
    lines.push(`DTSTAMP:${nowStamp}`);
    if (t.length === 4) {
      lines.push(`DTSTART;TZID=Asia/Shanghai:${d}T${t}00`);
    } else {
      lines.push(`DTSTART;VALUE=DATE:${d}`);
    }
    lines.push(`SUMMARY:${icsEscape(prefix + (ev.title || "行程"))}`);
    const loc = [ev.city, ev.venue].filter(Boolean).join(" · ");
    if (loc) lines.push(`LOCATION:${icsEscape(loc)}`);
    const desc = [
      ev.description || "",
      ev.price_info ? `票价：${ev.price_info}` : "",
      ev.action_url || ev.source_url ? `链接：${ev.action_url || ev.source_url}` : "",
    ]
      .filter(Boolean)
      .join(" ");
    if (desc) lines.push(`DESCRIPTION:${icsEscape(desc)}`);
    lines.push("END:VEVENT");
  }
  lines.push("END:VCALENDAR");

  const blob = new Blob([lines.join("\r\n") + "\r\n"], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function getLocalStoredEvents() {
  try {
    return JSON.parse(localStorage.getItem(LOCAL_EVENTS_KEY) || "[]");
  } catch {
    return [];
  }
}

function saveLocalStoredEvents(list) {
  localStorage.setItem(LOCAL_EVENTS_KEY, JSON.stringify(list));
}

function populateArtistSelects() {
  const addSel = document.getElementById("addEventArtistSelect");
  const newAccSel = document.getElementById("newAccArtist");
  const g0713 = state.artists.filter((a) => a.group === "0713");
  const gSgqt = state.artists.filter((a) => a.group === "十个勤天");
  const optionsHtml = `
    <optgroup label="0713 再就业男团">
      ${g0713.map((a) => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join("")}
    </optgroup>
    <optgroup label="十个勤天">
      ${gSgqt.map((a) => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join("")}
    </optgroup>
  `;
  if (addSel) addSel.innerHTML = optionsHtml;
  if (newAccSel) newAccSel.innerHTML = optionsHtml;
}

/* API / STATIC DUAL-MODE LOADER */
async function loadData() {
  const q = state.query.trim().toLowerCase();

  if (!state.isStatic) {
    try {
      const encQ = encodeURIComponent(state.query.trim());
      const evResp = await fetch(`/api/events?q=${encQ}`);
      if (!evResp.ok) throw new Error("not_api");
      const ct = evResp.headers.get("content-type") || "";
      if (!ct.includes("application/json")) throw new Error("not_json");
      const [evRes, fdRes, artRes, xhsRes] = await Promise.all([
        evResp.json(),
        fetch(`/api/feeds?q=${encQ}`).then((r) => r.json()),
        fetch("/api/artists").then((r) => r.json()),
        fetch("/api/xhs/status").then((r) => r.json()).catch(() => state.xhsStatus),
      ]);
      state.artists = artRes.artists || [];
      state.artistMap = new Map(state.artists.map((a) => [a.id, a]));
      state.events = evRes.events || [];
      state.feeds = fdRes.feeds || [];
      state.sync = evRes.sync || fdRes.sync || artRes.sync || {};
      state.xhsStatus = xhsRes || state.xhsStatus;
      populateArtistSelects();
      renderAll();
      return;
    } catch {
      state.isStatic = true;
      const settingsBtn = document.getElementById("settingsBtn");
      if (settingsBtn) settingsBtn.style.display = "none";
    }
  }

  // Static mode (GitHub Pages)
  const data = await fetch(`./data/site-data.json?t=${Date.now()}`).then((r) => r.json());
  state.artists = data.artists || [];
  state.artistMap = new Map(state.artists.map((a) => [a.id, a]));

  const mergedEvents = [...(data.events || []), ...getLocalStoredEvents()];
  mergedEvents.sort((a, b) => (a.event_date || "").localeCompare(b.event_date || ""));

  let events = mergedEvents;
  let feeds = data.feeds || [];
  if (q) {
    events = events.filter((e) =>
      `${e.title} ${e.artist_name} ${e.city} ${e.venue} ${e.description}`.toLowerCase().includes(q)
    );
    feeds = feeds.filter((f) =>
      `${f.title} ${f.artist_name} ${f.content} ${f.author} ${f.tags}`.toLowerCase().includes(q)
    );
  }

  state.events = events;
  state.feeds = feeds;
  state.sync = data.sync || { synced_at: data.generated_at || "" };
  populateArtistSelects();
  renderAll();
}

async function triggerRefresh() {
  const btn = document.getElementById("refreshBtn");
  btn.classList.add("is-spinning");
  try {
    if (state.isStatic) {
      await loadData();
      showToast("已加载最新同步数据");
      return;
    }
    const res = await fetch("/api/refresh", { method: "POST" }).then((r) => r.json());
    if (res.status === "busy") {
      showToast("同步正在进行中，请稍候...");
      return;
    }
    await loadData();
    const s = res.sync || {};
    const added = (s.new_events || 0) + (s.new_feeds || 0);
    showToast(added > 0 ? `已同步 ${added} 条新内容` : "已是最新");
  } catch {
    showToast("同步失败，请稍后重试");
  } finally {
    btn.classList.remove("is-spinning");
  }
}

async function triggerXhsSync() {
  showToast("正在使用本机浏览器安全同步小红书（上限 12 页）...");
  try {
    const res = await fetch("/api/xhs/sync", { method: "POST" }).then((r) => r.json());
    if (res.status === "busy") {
      showToast("另一项同步正在进行中，请稍候...");
      return;
    }
    await loadData();
    const xhsRep = res.sync?.sources?.xhs_browser || {};
    if (xhsRep.error) {
      showToast(xhsRep.error);
    } else {
      showToast(`小红书已同步 ${xhsRep.count || 0} 条笔记`);
    }
  } catch {
    showToast("小红书同步失败");
  }
}

async function triggerXhsLogin() {
  showToast("正在打开小红书登录窗口...");
  try {
    const res = await fetch("/api/xhs/login", { method: "POST" }).then((r) => r.json());
    if (!res.ok) {
      showToast(res.error || "请先双击 setup_browser.command 安装浏览器环境");
      return;
    }
    if (res.logged_in) {
      showToast("小红书登录成功，正在同步...");
      await triggerXhsSync();
    } else {
      showToast("未检测到登录状态，可重试扫码");
    }
  } catch {
    showToast("打开登录窗口失败");
  }
}

/* RENDER: GLOBAL ROSTER RIBBON */
function renderRosterBar() {
  const today = todayISO();
  const urgentArtists = new Set();
  for (const ev of state.events) {
    if (ev.event_date >= today && (ev.priority || 0) >= 2) {
      for (const id of ev.artists || [ev.artist_id]) {
        urgentArtists.add(id);
      }
    }
  }

  document.querySelectorAll("#groupFilters .group-tab").forEach((b) => {
    b.classList.toggle("is-active", b.dataset.group === state.group);
  });
  document.getElementById("starredOnlyBtn").classList.toggle("is-active", state.starredOnly);

  const stampTop = document.getElementById("syncStampTop");
  if (stampTop) {
    const s = state.sync || {};
    stampTop.textContent = s.synced_at
      ? `更新于 ${s.synced_at}${s.sources_ok ? ` · ${s.sources_ok} 源在线` : ""}`
      : "";
  }

  let members = state.artists.slice();
  if (state.group !== "全部") {
    members = members.filter((a) => a.group === state.group);
  }
  if (state.starredOnly) {
    members = members.filter((a) => state.starred.has(a.id));
  }

  // Sort starred members first within their group/all list (preserving group entity first when viewing a single group)
  members.sort((a, b) => {
    if (state.group !== "全部" && a.is_group !== b.is_group) return a.is_group ? -1 : 1;
    const sa = state.starred.has(a.id) ? 0 : 1;
    const sb = state.starred.has(b.id) ? 0 : 1;
    if (sa !== sb) return sa - sb;
    if (a.group !== b.group) return a.group === "0713" ? -1 : 1;
    return (a.sort_order || 0) - (b.sort_order || 0);
  });

  const strip = document.getElementById("memberStrip");
  const allChip = `<button class="member-chip ${state.artist === "全部" ? "is-active" : ""}" data-select-artist="全部">全部成员</button>`;
  const chipsHtml = members
    .map((a) => {
      const isActive = state.artist === a.id;
      const isStarred = state.starred.has(a.id);
      const hasAlert = urgentArtists.has(a.id);
      const grpCls = a.group === "十个勤天" ? "chip-sgqt" : "";
      return `
        <button class="member-chip ${grpCls} ${isActive ? "is-active" : ""}" data-select-artist="${esc(a.id)}">
          <span class="member-star ${isStarred ? "is-starred" : ""}" data-toggle-star="${esc(a.id)}" title="收藏置顶">${isStarred ? "★" : "☆"}</span>
          <span>${esc(a.name)}</span>
          ${hasAlert ? `<span class="member-alert-dot" title="有近期开票/预售"></span>` : ""}
        </button>
      `;
    })
    .join("");

  strip.innerHTML = allChip + chipsHtml;
}

/* RENDER: SCHEDULE + HIGH-PRIORITY RADAR */
function renderSchedule() {
  const today = todayISO();
  const scopedEvents = state.events.filter(matchesGlobalFilter);
  const upcoming = scopedEvents.filter((e) => e.event_date >= today);

  // 1. High-Priority Intelligence Radar (开票 / 周边预售 / 路演 / 近期重点演出)
  const radarCandidates = upcoming
    .filter((e) => (e.priority || 0) >= 1 || ["开票", "周边预售", "路演", "演出"].includes(e.category))
    .sort((a, b) => {
      const pa = (a.priority || 0) >= 2 ? 0 : 1;
      const pb = (b.priority || 0) >= 2 ? 0 : 1;
      if (pa !== pb) return pa - pb;
      return (a.event_date || "").localeCompare(b.event_date || "");
    });

  const radarMount = document.getElementById("radarMount");
  if (radarCandidates.length && !state.query) {
    const showLimit = state.radarExpanded ? 12 : 4;
    const shown = radarCandidates.slice(0, showLimit);
    const hasMore = radarCandidates.length > 4;
    radarMount.innerHTML = `
      <section class="radar-panel" aria-label="重点情报雷达">
        <div class="radar-head">
          <div class="radar-title-wrap">
            <span class="radar-pulse"></span>
            <h2 class="radar-heading">重点情报雷达</h2>
            <span class="radar-sub">开票 · 周边预售 · 路演 · 近期演出（共 ${radarCandidates.length} 条）</span>
          </div>
          ${
            hasMore
              ? `<button class="text-link" id="radarExpandBtn">${state.radarExpanded ? "收起" : `展开全部 (${radarCandidates.length})`}</button>`
              : ""
          }
        </div>
        <div class="radar-grid">
          ${shown
            .map((ev) => {
              const [, m, d] = ev.event_date.split("-");
              const isUrgent = (ev.priority || 0) >= 2;
              const actionUrl = safeUrl(ev.action_url || ev.ticket_url);
              const btnLabel = ev.category === "周边预售" ? "去预售 ↗" : actionUrl ? "去购票 ↗" : "看详情";
              return `
                <article class="radar-card ${isUrgent ? "is-urgent" : ""}" data-open-event="${ev.id}">
                  <div class="radar-card-main">
                    <div class="radar-card-top">
                      <span class="cat-tag cat-${esc(ev.category)}">${esc(ev.category)}</span>
                      <span class="artist-badge ${groupBadgeClass(ev.group_name)}">${esc(formatArtistLabel(ev))}</span>
                      ${ev.sale_status ? `<span class="sale-badge">${esc(ev.sale_status)}</span>` : ""}
                    </div>
                    <div class="radar-card-title">${esc(ev.title)}</div>
                    <div class="radar-card-meta">${m}.${d} ${esc(ev.event_time)} ${ev.city ? "· " + esc(ev.city) : ""} ${ev.price_info ? "· " + esc(ev.price_info) : ""}</div>
                  </div>
                  <div class="radar-card-action">
                    <span class="radar-countdown">${formatCountdown(ev.event_date)}</span>
                    ${
                      actionUrl
                        ? `<a class="radar-btn" href="${esc(actionUrl)}" target="_blank" rel="noopener">${btnLabel}</a>`
                        : `<button class="radar-btn" data-open-event="${ev.id}">${btnLabel}</button>`
                    }
                  </div>
                </article>
              `;
            })
            .join("")}
        </div>
      </section>
    `;
  } else {
    radarMount.innerHTML = "";
  }

  // 2. Spotlight
  const spotlightEv =
    upcoming.find((e) => e.is_featured) ||
    upcoming.find((e) => e.category === "演出" || e.category === "开票") ||
    upcoming[0];

  const spotlightMount = document.getElementById("spotlightMount");
  if (spotlightEv && !state.query) {
    const [y, m, d] = spotlightEv.event_date.split("-");
    const meta = [spotlightEv.event_time, spotlightEv.venue, spotlightEv.price_info].filter(Boolean).join(" · ");
    const sgqtCls = spotlightEv.group_name === "十个勤天" ? "is-sgqt" : "";
    const actUrl = safeUrl(spotlightEv.action_url || spotlightEv.ticket_url);
    spotlightMount.innerHTML = `
      <article class="spotlight ${sgqtCls}" data-open-event="${spotlightEv.id}">
        <div class="spotlight-date">
          <span class="spotlight-md">${m}.${d}</span>
          <span class="spotlight-year">${y} · ${getWeekday(spotlightEv.event_date)}</span>
        </div>
        <div class="spotlight-main">
          <div class="spotlight-top">
            <span class="countdown-pill">${formatCountdown(spotlightEv.event_date)}</span>
            <span class="spotlight-artist-pill">${esc(formatArtistLabel(spotlightEv))}</span>
            ${spotlightEv.city ? `<span class="spotlight-city">${esc(spotlightEv.city)}</span>` : ""}
            ${spotlightEv.sale_status ? `<span class="spotlight-artist-pill">${esc(spotlightEv.sale_status)}</span>` : ""}
          </div>
          <h1 class="spotlight-title">${esc(spotlightEv.title)}</h1>
          ${meta ? `<div class="spotlight-meta">${esc(meta)}</div>` : ""}
        </div>
        <div class="spotlight-actions">
          <button class="btn-light" data-ics-event="${spotlightEv.id}">加入日历</button>
          ${
            actUrl
              ? `<a class="btn-light-ghost" href="${esc(actUrl)}" target="_blank" rel="noopener">直达购票 ↗</a>`
              : `<button class="btn-light-ghost" data-open-event="${spotlightEv.id}">查看详情</button>`
          }
        </div>
      </article>
    `;
  } else {
    spotlightMount.innerHTML = "";
  }

  // 3. Timeline
  let filtered = scopedEvents.slice();
  if (state.category !== "全部") {
    filtered = filtered.filter((e) => e.category === state.category);
  }
  if (state.timeRange === "upcoming") {
    filtered = filtered.filter((e) => e.event_date >= today);
  } else {
    filtered.sort((a, b) => b.event_date.localeCompare(a.event_date));
  }

  const timeline = document.getElementById("scheduleTimeline");
  if (!filtered.length) {
    timeline.innerHTML = `<div class="empty-state">当前筛选条件下暂无匹配日程</div>`;
    return;
  }

  const groups = new Map();
  for (const ev of filtered) {
    const key = ev.event_date.slice(0, 7);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(ev);
  }

  let html = "";
  for (const [ym, items] of groups.entries()) {
    const [y, m] = ym.split("-");
    html += `<div class="month-group">
      <h2 class="month-heading">${y} · ${parseInt(m, 10)}月</h2>
      <div class="event-list">
        ${items
          .map((ev) => {
            const [, mo, da] = ev.event_date.split("-");
            const isPast = ev.event_date < today;
            const metaParts = [ev.city, ev.venue, ev.event_time, ev.price_info].filter(Boolean);
            const actUrl = safeUrl(ev.action_url || ev.ticket_url);
            return `
              <div class="event-row ${isPast ? "is-past" : ""}" data-open-event="${ev.id}">
                <div class="event-date-col">
                  <span class="event-md">${mo}.${da}</span>
                  <span class="event-subdate">${getWeekday(ev.event_date)}</span>
                </div>
                <div class="event-info-col">
                  <div class="event-title-line">
                    <span class="artist-badge ${groupBadgeClass(ev.group_name)}">${esc(formatArtistLabel(ev))}</span>
                    <span class="event-title">${esc(ev.title)}</span>
                    <span class="cat-tag cat-${esc(ev.category)}">${esc(ev.category)}</span>
                    ${ev.sale_status ? `<span class="sale-badge">${esc(ev.sale_status)}</span>` : ""}
                  </div>
                  ${metaParts.length ? `<div class="event-meta-line">${metaParts.map(esc).join(" · ")}</div>` : ""}
                </div>
                <div class="event-right-col">
                  <span class="source-label">
                    <span class="dot dot-${esc(ev.source_platform)}"></span>
                    ${esc(ev.source_platform)}
                  </span>
                  ${actUrl && !isPast ? `<a class="action-quick" href="${esc(actUrl)}" target="_blank" rel="noopener">直达 ↗</a>` : ""}
                  <button class="ics-quick" data-ics-event="${ev.id}">日历</button>
                </div>
              </div>
            `;
          })
          .join("")}
      </div>
    </div>`;
  }
  timeline.innerHTML = html;
}

/* RENDER: RICH MEDIA FEED */
function buildMediaBlock(feed) {
  const imgs = Array.isArray(feed.images) && feed.images.length
    ? feed.images
    : feed.cover_url
    ? [feed.cover_url]
    : [];
  if (!imgs.length) return "";

  const isVideo = feed.media_type === "视频";
  const playBadge = isVideo
    ? `<span class="media-play-badge" aria-label="视频"><svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg></span>`
    : "";

  if (imgs.length === 1) {
    return `
      <div class="media-cover-wrap" data-lightbox-feed="${feed.id}" data-lightbox-idx="0">
        <img class="media-cover-img" src="${esc(proxyImg(imgs[0]))}" alt="${esc(feed.title)}" loading="lazy" referrerpolicy="no-referrer" onerror="this.closest('.media-cover-wrap').style.display='none'" />
        ${playBadge}
      </div>
    `;
  }

  const showImgs = imgs.slice(0, imgs.length === 2 || imgs.length === 4 ? imgs.length : 6);
  const gridCls = showImgs.length <= 4 && showImgs.length % 2 === 0 ? "media-grid-2" : "media-grid-3";
  const extra = imgs.length - showImgs.length;

  return `
    <div class="media-grid ${gridCls}">
      ${showImgs
        .map(
          (u, idx) => `
        <div class="media-tile" data-lightbox-feed="${feed.id}" data-lightbox-idx="${idx}">
          <img src="${esc(proxyImg(u))}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.parentElement.style.display='none'" />
          ${idx === showImgs.length - 1 && extra > 0 ? `<span class="media-more">+${extra}</span>` : ""}
        </div>
      `
        )
        .join("")}
    </div>
  `;
}

function renderFeed() {
  const stamp = document.getElementById("syncStamp");
  stamp.textContent = state.sync.synced_at ? `更新于 ${state.sync.synced_at}` : "";

  let items = state.feeds.filter(matchesGlobalFilter);
  if (state.platform !== "全部") {
    items = items.filter((f) => f.platform === state.platform);
  }
  if (state.feedCategory !== "全部") {
    items = items.filter((f) => f.category === state.feedCategory);
  }
  if (state.feedUrgentOnly) {
    items = items.filter((f) => (f.priority || 0) >= 1);
  }

  const mount = document.getElementById("feedMasonry");
  if (!items.length) {
    if (!state.isStatic && state.platform === "小红书" && !state.xhsStatus.logged_in) {
      mount.innerHTML = `
        <div class="xhs-connect-box">
          <p>${state.xhsStatus.playwright_installed ? "登录后可按需安全同步小红书开票、路演与周边预售笔记（单次上限 12 页）" : "双击目录中的 setup_browser.command 一键开启本机小红书安全抓取"}</p>
          ${state.xhsStatus.playwright_installed ? `<button class="btn-primary" id="inlineXhsLoginBtn">扫码登录小红书</button>` : ""}
        </div>
      `;
      return;
    }
    mount.innerHTML = `<div class="empty-state">当前筛选条件下暂无匹配动态</div>`;
    return;
  }

  mount.innerHTML = items
    .map((f) => {
      const mediaHtml = buildMediaBlock(f);
      const showBody = f.content && f.content !== f.title;
      const hiCls = (f.priority || 0) >= 2 ? "is-priority-high" : "";
      return `
        <article class="feed-card ${hiCls}">
          ${mediaHtml}
          <div class="feed-inner">
            <div class="feed-head">
              <div class="feed-head-left">
                <span class="artist-badge ${groupBadgeClass(f.group_name)}">${esc(formatArtistLabel(f))}</span>
                <span class="feed-author">
                  <span class="dot dot-${esc(f.platform)}"></span>
                  ${esc(f.author || f.platform)}
                </span>
                ${f.account_role ? `<span class="role-chip">${esc(f.account_role)}</span>` : ""}
              </div>
              <span class="feed-time">${esc((f.published_at || "").slice(5, 16))}</span>
            </div>
            ${f.title ? `<h3 class="feed-title">${esc(f.title)}</h3>` : ""}
            ${showBody ? `<p class="feed-body">${esc(f.content)}</p>` : ""}
            <div class="feed-foot">
              <div class="feed-meta-left">
                ${f.category ? `<span class="cat-tag cat-${esc(f.category)}">${esc(f.category)}</span>` : ""}
                ${f.likes ? `<span class="feed-likes">♡ ${esc(f.likes)}</span>` : ""}
              </div>
              <div class="feed-actions">
                <button class="text-link" data-promote-feed="${f.id}">转日程</button>
                ${safeUrl(f.url) ? `<a class="text-link" href="${esc(safeUrl(f.url))}" target="_blank" rel="noopener">原文 ↗</a>` : ""}
              </div>
            </div>
          </div>
        </article>
      `;
    })
    .join("");
}

/* RENDER: CALENDAR */
function renderCalendar() {
  const year = state.calYear;
  const month = state.calMonth;
  document.getElementById("calendarMonthLabel").textContent = `${year}年${month + 1}月`;

  const scopedEvents = state.events.filter(matchesGlobalFilter);
  const firstDay = new Date(year, month, 1);
  const startOffset = (firstDay.getDay() + 6) % 7;
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const today = todayISO();

  const byDate = new Map();
  for (const ev of scopedEvents) {
    if (!byDate.has(ev.event_date)) byDate.set(ev.event_date, []);
    byDate.get(ev.event_date).push(ev);
  }

  let cells = "";
  for (let i = 0; i < startOffset; i++) {
    cells += `<div class="cal-cell is-empty"></div>`;
  }
  for (let d = 1; d <= daysInMonth; d++) {
    const iso = `${year}-${String(month + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    const dayEvents = byDate.get(iso) || [];
    const cls = ["cal-cell", iso === today ? "is-today" : "", iso === state.selectedDate ? "is-selected" : ""]
      .filter(Boolean)
      .join(" ");
    const dots = dayEvents
      .slice(0, 3)
      .map((ev) => {
        const dotCls =
          (ev.priority || 0) >= 2 ? "dot-urgent" : ev.group_name === "十个勤天" ? "dot-sgqt" : "";
        return `<span class="cal-dot ${dotCls}"></span>`;
      })
      .join("");
    cells += `<button class="${cls}" data-cal-date="${iso}"><span>${d}</span><span class="cal-dots">${dots}</span></button>`;
  }
  document.getElementById("calendarGrid").innerHTML = cells;

  const sideTitle = document.getElementById("calendarSideTitle");
  const sideList = document.getElementById("calendarSideList");
  let list = [];
  if (state.selectedDate) {
    sideTitle.textContent = `${state.selectedDate} · ${getWeekday(state.selectedDate)}`;
    list = byDate.get(state.selectedDate) || [];
  } else {
    const ym = `${year}-${String(month + 1).padStart(2, "0")}`;
    sideTitle.textContent = `${month + 1}月日程`;
    list = scopedEvents.filter((e) => e.event_date.startsWith(ym));
  }

  if (!list.length) {
    sideList.innerHTML = `<div class="empty-state" style="padding:28px 0">当日暂无日程</div>`;
    return;
  }

  sideList.innerHTML = list
    .map(
      (ev) => `
      <div class="aside-item" data-open-event="${ev.id}">
        <div class="aside-item-date">
          <span class="artist-badge ${groupBadgeClass(ev.group_name)}">${esc(formatArtistLabel(ev))}</span>
          <span>${ev.event_date} ${esc(ev.event_time)}</span>
        </div>
        <div class="aside-item-title">${esc(ev.title)}</div>
        <div class="aside-item-meta">${[ev.city, ev.venue, ev.sale_status].filter(Boolean).map(esc).join(" · ")}</div>
      </div>
    `
    )
    .join("");
}

/* RENDER: ACCOUNTS MATRIX */
function renderAccounts() {
  const totalEntities = state.artists.length;
  let totalAccounts = 0;
  let autoAccounts = 0;
  let verifiedProfiles = 0;

  for (const ent of state.artists) {
    for (const acc of ent.accounts || []) {
      totalAccounts += 1;
      if (acc.sync_mode === "cloud_auto") autoAccounts += 1;
      if (acc.is_verified_profile) verifiedProfiles += 1;
    }
  }

  document.getElementById("accountsHero").innerHTML = `
    <div>
      <h2 class="accounts-hero-title">全平台官方账号矩阵</h2>
      <p class="accounts-hero-desc">
        <span class="sync-dot sync-dot-auto" style="display:inline-block;margin-right:4px"></span>云端每 30 分钟免登录自动同步 ·
        <span class="sync-dot sync-dot-local" style="display:inline-block;margin:0 4px 0 8px"></span>本机浏览器抓取 ·
        <span class="sync-dot sync-dot-direct" style="display:inline-block;margin:0 4px 0 8px"></span>官方主页/检索直达
      </p>
    </div>
    <div class="accounts-stats">
      <div class="stat-item"><span class="stat-num">${totalEntities}</span><span class="stat-label">关注主体</span></div>
      <div class="stat-item"><span class="stat-num">${totalAccounts}</span><span class="stat-label">收录账号入口</span></div>
      <div class="stat-item"><span class="stat-num">${autoAccounts}</span><span class="stat-label">云端自动同步</span></div>
      <div class="stat-item"><span class="stat-num">${verifiedProfiles}</span><span class="stat-label">已核验精准源</span></div>
    </div>
  `;

  let list = state.artists.slice();
  if (state.group !== "全部") {
    list = list.filter((a) => a.group === state.group);
  }
  if (state.artist !== "全部") {
    list = list.filter((a) => a.id === state.artist);
  }
  if (state.starredOnly) {
    list = list.filter((a) => state.starred.has(a.id));
  }
  const q = state.query.trim().toLowerCase();
  if (q) {
    list = list.filter(
      (a) =>
        a.name.toLowerCase().includes(q) ||
        (a.accounts || []).some((acc) => `${acc.name} ${acc.platform} ${acc.role} ${acc.handle}`.toLowerCase().includes(q))
    );
  }

  const syncSources = (state.sync && state.sync.sources) || {};
  const maoyanByArtist = new Map();
  for (const ev of state.events) {
    if (ev.source_platform === "猫眼") {
      const ids = Array.isArray(ev.artists) && ev.artists.length ? ev.artists : [ev.artist_id];
      for (const id of ids) {
        maoyanByArtist.set(id, (maoyanByArtist.get(id) || 0) + 1);
      }
    }
  }

  const withFilteredAccounts = list
    .map((ent) => {
      let accs = ent.accounts || [];
      if (state.accPlatform !== "全部") {
        accs = accs.filter((x) => x.platform === state.accPlatform);
      }
      if (state.accRole !== "全部") {
        accs = accs.filter((x) => x.role === state.accRole);
      }
      return { ent, accs };
    })
    .filter((row) => row.accs.length > 0);

  const sections = [
    { key: "0713", label: "0713 再就业男团", items: withFilteredAccounts.filter((r) => r.ent.group === "0713") },
    { key: "十个勤天", label: "十个勤天", items: withFilteredAccounts.filter((r) => r.ent.group === "十个勤天") },
  ].filter((sec) => sec.items.length > 0);

  const mount = document.getElementById("accountsMount");
  if (!sections.length) {
    mount.innerHTML = `<div class="empty-state">当前筛选条件下暂无匹配账号</div>`;
    return;
  }

  mount.innerHTML = sections
    .map(
      (sec) => `
      <div>
        <h3 class="acc-group-heading">
          <span class="gdot ${sec.key === "十个勤天" ? "gdot-sgqt" : "gdot-0713"}"></span>
          ${esc(sec.label)}（${sec.items.length}）
        </h3>
        <div class="accounts-grid">
          ${sec.items
            .map(({ ent, accs }) => {
              const isStarred = state.starred.has(ent.id);
              return `
                <article class="artist-account-card">
                  <div class="artist-account-head">
                    <div class="artist-account-name-wrap">
                      <button class="member-star ${isStarred ? "is-starred" : ""}" data-toggle-star="${esc(ent.id)}" title="收藏置顶">${isStarred ? "★" : "☆"}</button>
                      <h4 class="artist-account-name">${esc(ent.name)}</h4>
                      <span class="artist-badge ${groupBadgeClass(ent.group)}">${ent.is_group ? "团体" : esc(ent.group)}</span>
                    </div>
                    <div class="artist-account-links">
                      <button class="text-link" data-jump-artist-view="schedule" data-jump-artist-id="${esc(ent.id)}">日程</button>
                      <button class="text-link" data-jump-artist-view="feed" data-jump-artist-id="${esc(ent.id)}">动态</button>
                    </div>
                  </div>
                  <div class="acc-chips">
                    ${accs
                      .map((acc) => {
                        const dotCls =
                          acc.sync_mode === "cloud_auto"
                            ? "sync-dot-auto"
                            : acc.sync_mode === "local_browser" || acc.sync_mode === "cookie_optional"
                            ? "sync-dot-local"
                            : "sync-dot-direct";
                        let liveCount = 0;
                        if (acc.platform === "猫眼") {
                          liveCount = maoyanByArtist.get(ent.id) || 0;
                        } else {
                          const srcKey = acc.platform === "网易云" ? `ncm-${ent.id}` : acc.id;
                          const rep = syncSources[srcKey];
                          if (rep && rep.ok && rep.count > 0) liveCount = rep.count;
                        }
                        const countBadge =
                          acc.sync_mode === "cloud_auto" && liveCount > 0
                            ? `<span class="acc-count">${liveCount}</span>`
                            : "";
                        const statusTitle =
                          acc.sync_mode === "cloud_auto"
                            ? "云端自动同步"
                            : acc.sync_mode === "local_browser"
                            ? "本机浏览器抓取"
                            : "官方直达";
                        const href = safeUrl(acc.url) || "#";
                        return `
                          <a class="acc-chip" href="${esc(href)}" target="_blank" rel="noopener" title="${statusTitle} · ${esc(acc.handle || acc.name)}">
                            <span class="sync-dot ${dotCls}"></span>
                            <span class="acc-chip-platform">${esc(acc.platform)}</span>
                            <span class="acc-chip-name">${esc(acc.name)}</span>
                            <span class="acc-chip-role">${esc(acc.role)}</span>
                            ${countBadge}
                          </a>
                        `;
                      })
                      .join("")}
                  </div>
                </article>
              `;
            })
            .join("")}
        </div>
      </div>
    `
    )
    .join("");
}

function renderAll() {
  renderRosterBar();
  renderSchedule();
  renderFeed();
  renderCalendar();
  renderAccounts();
}

/* LIGHTBOX */
function openLightbox(images, index = 0) {
  if (!images || !images.length) return;
  state.lightboxImages = images;
  state.lightboxIndex = index;
  updateLightbox();
  document.getElementById("lightbox").hidden = false;
}

function updateLightbox() {
  const imgs = state.lightboxImages;
  const idx = state.lightboxIndex;
  const imgEl = document.getElementById("lightboxImg");
  imgEl.referrerPolicy = "no-referrer";
  imgEl.src = proxyImg(imgs[idx]);
  document.getElementById("lightboxCounter").textContent = imgs.length > 1 ? `${idx + 1} / ${imgs.length}` : "";
  document.getElementById("lightboxPrev").style.display = imgs.length > 1 ? "flex" : "none";
  document.getElementById("lightboxNext").style.display = imgs.length > 1 ? "flex" : "none";
}

function closeLightbox() {
  document.getElementById("lightbox").hidden = true;
}

/* DRAWER */
function openEventDrawer(eventId) {
  const ev = state.events.find((e) => String(e.id) === String(eventId));
  if (!ev) return;

  document.getElementById("drawerCategory").textContent = `${ev.category} · ${ev.source_platform}`;
  const rows = [
    ["主体", formatArtistLabel(ev)],
    ["日期", `${ev.event_date}（${getWeekday(ev.event_date)}）${ev.event_time ? " " + ev.event_time : ""}`],
    ev.sale_status ? ["状态", ev.sale_status] : null,
    ev.city ? ["城市", ev.city] : null,
    ev.venue ? ["地点", ev.venue] : null,
    ev.price_info ? ["票价", ev.price_info] : null,
    ev.source_name ? ["来源", ev.source_name] : null,
  ].filter(Boolean);

  const actUrl = safeUrl(ev.action_url || ev.ticket_url);
  const srcUrl = safeUrl(ev.source_url);
  const canDelete = Boolean(ev.is_manual) && (!state.isStatic || String(ev.id).startsWith("local-"));
  document.getElementById("drawerBody").innerHTML = `
    ${ev.cover_url ? `<img class="drawer-cover" src="${esc(proxyImg(ev.cover_url))}" alt="" referrerpolicy="no-referrer" data-lightbox-single="${esc(ev.cover_url)}" />` : ""}
    <div>
      <span class="artist-badge ${groupBadgeClass(ev.group_name)}">${esc(formatArtistLabel(ev))}</span>
      ${ev.sale_status ? `<span class="sale-badge" style="margin-left:6px">${esc(ev.sale_status)}</span>` : ""}
    </div>
    <h2 class="drawer-title">${esc(ev.title)}</h2>
    <div class="detail-list">
      ${rows.map(([k, v]) => `<div class="detail-row"><span class="detail-key">${esc(k)}</span><span class="detail-val">${esc(v)}</span></div>`).join("")}
    </div>
    ${ev.description ? `<p class="drawer-desc">${esc(ev.description)}</p>` : ""}
    <div class="drawer-actions">
      <button class="btn-primary" data-ics-event="${ev.id}">加入日历 (.ics)</button>
      ${actUrl ? `<a class="btn-ghost" href="${esc(actUrl)}" target="_blank" rel="noopener">直达购票 / 预售 ↗</a>` : ""}
      ${srcUrl && srcUrl !== actUrl ? `<a class="btn-ghost" href="${esc(srcUrl)}" target="_blank" rel="noopener">查看原文 ↗</a>` : ""}
      ${canDelete ? `<button class="btn-danger" data-delete-event="${ev.id}">删除</button>` : ""}
    </div>
  `;

  document.getElementById("drawerOverlay").hidden = false;
  const drawer = document.getElementById("eventDrawer");
  drawer.classList.add("is-open");
  drawer.setAttribute("aria-hidden", "false");
}

function closeDrawer() {
  document.getElementById("drawerOverlay").hidden = true;
  const drawer = document.getElementById("eventDrawer");
  drawer.classList.remove("is-open");
  drawer.setAttribute("aria-hidden", "true");
}

/* MODALS */
function openModal(id) {
  document.getElementById(id).hidden = false;
}

function closeModal(id) {
  document.getElementById(id).hidden = true;
}

async function openSettingsModal() {
  if (state.isStatic) return;
  const cfg = await fetch("/api/settings").then((r) => r.json());
  const form = document.getElementById("settingsForm");
  form.weibo_sina.checked = cfg.sources?.weibo_sina !== false;
  form.maoyan.checked = cfg.sources?.maoyan !== false;
  form.netease.checked = cfg.sources?.netease !== false;
  form.news_rss.checked = cfg.sources?.news_rss !== false;
  form.xhs_browser.checked = cfg.sources?.xhs_browser !== false;
  form.weibo_cookie.value = "";
  form.weibo_cookie.placeholder = cfg.has_weibo_cookie ? "已配置本地微博 Cookie（留空保持不变）" : "可选：留空则仅使用免登录镜像";
  form.rsshub_urls.value = (cfg.rsshub_urls || []).join("\n");
  form.refresh_interval_minutes.value = cfg.refresh_interval_minutes || 15;
  form.xhs_max_pages.value = cfg.xhs_max_pages || 12;

  const grid = document.getElementById("settingsArtistToggles");
  grid.innerHTML = state.artists
    .map(
      (a) => `
      <label class="artist-toggle-item">
        <input type="checkbox" data-artist-enabled="${esc(a.id)}" ${a.enabled !== false ? "checked" : ""} />
        <span>${esc(a.name)}</span>
      </label>
    `
    )
    .join("");

  document.getElementById("newAccName").value = "";
  document.getElementById("newAccUrl").value = "";

  const st = cfg.xhs_browser_status || {};
  const loginBtn = document.getElementById("xhsLoginBtn");
  if (!st.playwright_installed) {
    loginBtn.textContent = "未安装环境";
  } else if (st.logged_in) {
    loginBtn.textContent = "已登录 · 重扫";
  } else {
    loginBtn.textContent = "扫码登录";
  }
  openModal("settingsModalBackdrop");
}

function promoteFeedToEvent(feedId) {
  const fd = state.feeds.find((f) => String(f.id) === String(feedId));
  if (!fd) return;
  const form = document.getElementById("addEventForm");
  form.reset();
  if (fd.artist_id && form.artist_id) {
    form.artist_id.value = fd.artist_id;
  }
  form.title.value = (fd.title || fd.content).slice(0, 48);
  form.event_date.value = (fd.published_at || todayISO()).slice(0, 10);
  if (fd.category && Array.from(form.category.options).some((o) => o.value === fd.category)) {
    form.category.value = fd.category;
  }
  form.source_platform.value = ["微博", "小红书", "猫眼", "票务"].includes(fd.platform) ? fd.platform : "手动记录";
  form.source_url.value = fd.url || "";
  form.cover_url.value = fd.cover_url || "";
  form.description.value = fd.content || "";
  openModal("addModalBackdrop");
}

function switchView(viewName) {
  state.view = viewName;
  document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("is-active", b.dataset.view === viewName));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("is-active", v.id === `view-${viewName}`));
}

/* BINDINGS */
function bindEvents() {
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.getElementById("brandLink").addEventListener("click", (e) => {
    e.preventDefault();
    state.group = "全部";
    state.artist = "全部";
    state.starredOnly = false;
    switchView("schedule");
    renderAll();
  });

  document.getElementById("groupFilters").addEventListener("click", (e) => {
    const btn = e.target.closest(".group-tab");
    if (!btn) return;
    state.group = btn.dataset.group;
    state.artist = "全部";
    state.selectedDate = "";
    renderAll();
  });

  document.getElementById("starredOnlyBtn").addEventListener("click", () => {
    state.starredOnly = !state.starredOnly;
    if (state.starredOnly && state.artist !== "全部" && !state.starred.has(state.artist)) {
      state.artist = "全部";
    }
    renderAll();
  });

  document.getElementById("categoryFilters").addEventListener("click", (e) => {
    const btn = e.target.closest(".pill");
    if (!btn) return;
    state.category = btn.dataset.cat;
    document.querySelectorAll("#categoryFilters .pill").forEach((b) => b.classList.toggle("is-active", b === btn));
    renderSchedule();
  });

  document.getElementById("timeRangeToggle").addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    state.timeRange = btn.dataset.range;
    document.querySelectorAll("#timeRangeToggle .seg-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
    renderSchedule();
  });

  document.getElementById("platformFilters").addEventListener("click", (e) => {
    const btn = e.target.closest(".pill");
    if (!btn) return;
    state.platform = btn.dataset.platform;
    document.querySelectorAll("#platformFilters .pill").forEach((b) => b.classList.toggle("is-active", b === btn));
    renderFeed();
  });

  document.getElementById("feedCategoryFilters").addEventListener("click", (e) => {
    const btn = e.target.closest(".pill-sm");
    if (!btn) return;
    state.feedCategory = btn.dataset.fcat;
    document.querySelectorAll("#feedCategoryFilters .pill-sm").forEach((b) => b.classList.toggle("is-active", b === btn));
    renderFeed();
  });

  document.getElementById("feedUrgentBtn").addEventListener("click", (e) => {
    state.feedUrgentOnly = !state.feedUrgentOnly;
    e.currentTarget.classList.toggle("is-active", state.feedUrgentOnly);
    renderFeed();
  });

  document.getElementById("accPlatformFilters").addEventListener("click", (e) => {
    const btn = e.target.closest(".pill");
    if (!btn) return;
    state.accPlatform = btn.dataset.accPlatform;
    document.querySelectorAll("#accPlatformFilters .pill").forEach((b) => b.classList.toggle("is-active", b === btn));
    renderAccounts();
  });

  document.getElementById("accRoleFilters").addEventListener("click", (e) => {
    const btn = e.target.closest(".pill-sm");
    if (!btn) return;
    state.accRole = btn.dataset.accRole;
    document.querySelectorAll("#accRoleFilters .pill-sm").forEach((b) => b.classList.toggle("is-active", b === btn));
    renderAccounts();
  });

  let searchTimer;
  document.getElementById("searchInput").addEventListener("input", (e) => {
    state.query = e.target.value;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadData, 180);
  });

  document.getElementById("refreshBtn").addEventListener("click", triggerRefresh);
  document.getElementById("addEventBtn").addEventListener("click", () => {
    const form = document.getElementById("addEventForm");
    form.reset();
    form.event_date.value = todayISO();
    if (state.artist !== "全部" && form.artist_id) {
      form.artist_id.value = state.artist;
    }
    openModal("addModalBackdrop");
  });
  document.getElementById("settingsBtn").addEventListener("click", openSettingsModal);
  document.getElementById("xhsLoginBtn").addEventListener("click", triggerXhsLogin);
  document.getElementById("xhsSyncNowBtn").addEventListener("click", triggerXhsSync);

  document.getElementById("exportFilteredIcsBtn").addEventListener("click", () => {
    const scoped = state.events.filter(matchesGlobalFilter);
    downloadICS(scoped, `WithYUAN-${state.artist !== "全部" ? state.artist : state.group}.ics`);
  });

  document.querySelectorAll('a[href="/api/calendar.ics"]').forEach((link) => {
    link.addEventListener("click", (e) => {
      e.preventDefault();
      downloadICS(state.events, "WithYUAN-All-Schedule.ics");
    });
  });

  document.getElementById("calPrevBtn").addEventListener("click", () => {
    state.calMonth -= 1;
    if (state.calMonth < 0) { state.calMonth = 11; state.calYear -= 1; }
    state.selectedDate = "";
    renderCalendar();
  });

  document.getElementById("calNextBtn").addEventListener("click", () => {
    state.calMonth += 1;
    if (state.calMonth > 11) { state.calMonth = 0; state.calYear += 1; }
    state.selectedDate = "";
    renderCalendar();
  });

  document.getElementById("calTodayBtn").addEventListener("click", () => {
    const now = new Date();
    state.calYear = now.getFullYear();
    state.calMonth = now.getMonth();
    state.selectedDate = "";
    renderCalendar();
  });

  document.getElementById("lightboxClose").addEventListener("click", closeLightbox);
  document.getElementById("lightboxPrev").addEventListener("click", () => {
    state.lightboxIndex = (state.lightboxIndex - 1 + state.lightboxImages.length) % state.lightboxImages.length;
    updateLightbox();
  });
  document.getElementById("lightboxNext").addEventListener("click", () => {
    state.lightboxIndex = (state.lightboxIndex + 1) % state.lightboxImages.length;
    updateLightbox();
  });
  document.getElementById("lightbox").addEventListener("click", (e) => {
    if (e.target.id === "lightbox") closeLightbox();
  });

  document.addEventListener("click", async (e) => {
    const starBtn = e.target.closest("[data-toggle-star]");
    if (starBtn) {
      e.stopPropagation();
      const aid = starBtn.dataset.toggleStar;
      if (state.starred.has(aid)) state.starred.delete(aid);
      else state.starred.add(aid);
      saveStarred(state.starred);
      renderAll();
      return;
    }

    const selectArt = e.target.closest("[data-select-artist]");
    if (selectArt) {
      state.artist = selectArt.dataset.selectArtist;
      state.selectedDate = "";
      renderAll();
      return;
    }

    const jumpBtn = e.target.closest("[data-jump-artist-view]");
    if (jumpBtn) {
      state.artist = jumpBtn.dataset.jumpArtistId;
      switchView(jumpBtn.dataset.jumpArtistView);
      renderAll();
      return;
    }

    if (e.target.id === "radarExpandBtn") {
      state.radarExpanded = !state.radarExpanded;
      renderSchedule();
      return;
    }

    if (e.target.id === "inlineXhsLoginBtn") {
      triggerXhsLogin();
      return;
    }

    const icsBtn = e.target.closest("[data-ics-event]");
    if (icsBtn) {
      const ev = state.events.find((x) => String(x.id) === String(icsBtn.dataset.icsEvent));
      if (ev) downloadICS([ev], `WithYUAN-${ev.event_date}.ics`);
      return;
    }

    const lbFeed = e.target.closest("[data-lightbox-feed]");
    if (lbFeed) {
      const fd = state.feeds.find((f) => String(f.id) === String(lbFeed.dataset.lightboxFeed));
      const imgs = fd && fd.images && fd.images.length ? fd.images : fd && fd.cover_url ? [fd.cover_url] : [];
      openLightbox(imgs, Number(lbFeed.dataset.lightboxIdx) || 0);
      return;
    }

    const lbSingle = e.target.closest("[data-lightbox-single]");
    if (lbSingle) {
      openLightbox([lbSingle.dataset.lightboxSingle], 0);
      return;
    }

    if (e.target.closest("a[href]")) return;

    const openEv = e.target.closest("[data-open-event]");
    if (openEv) {
      openEventDrawer(openEv.dataset.openEvent);
      return;
    }

    const promoteBtn = e.target.closest("[data-promote-feed]");
    if (promoteBtn) {
      promoteFeedToEvent(promoteBtn.dataset.promoteFeed);
      return;
    }

    const calBtn = e.target.closest("[data-cal-date]");
    if (calBtn) {
      const date = calBtn.dataset.calDate;
      state.selectedDate = state.selectedDate === date ? "" : date;
      renderCalendar();
      return;
    }

    const delBtn = e.target.closest("[data-delete-event]");
    if (delBtn) {
      const id = delBtn.dataset.deleteEvent;
      if (state.isStatic) {
        const list = getLocalStoredEvents().filter((x) => String(x.id) !== String(id));
        saveLocalStoredEvents(list);
      } else {
        await fetch(`/api/events/${id}`, { method: "DELETE" });
      }
      closeDrawer();
      await loadData();
      showToast("已删除日程");
      return;
    }

    const closeBtn = e.target.closest("[data-close-modal]");
    if (closeBtn) {
      closeModal(closeBtn.dataset.closeModal);
    }
  });

  document.getElementById("drawerOverlay").addEventListener("click", closeDrawer);
  document.getElementById("drawerCloseBtn").addEventListener("click", closeDrawer);

  document.querySelectorAll(".modal-backdrop").forEach((bg) => {
    bg.addEventListener("click", (e) => {
      if (e.target === bg) closeModal(bg.id);
    });
  });

  document.getElementById("addEventForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target).entries());
    const ent = state.artistMap.get(data.artist_id) || { id: "zhangyuan", name: "张远", group: "0713" };
    if (state.isStatic) {
      const list = getLocalStoredEvents();
      list.push({
        ...data,
        id: `local-${Date.now()}`,
        uid: `local-${Date.now()}`,
        group_name: ent.group,
        artist_id: ent.id,
        artist_name: ent.name,
        artists: [ent.id],
        priority: ["开票", "周边预售"].includes(data.category) ? 2 : ["路演", "演出", "活动"].includes(data.category) ? 1 : 0,
        action_url: data.source_url || "",
        source_name: "个人记录",
        is_manual: 1,
      });
      saveLocalStoredEvents(list);
      closeModal("addModalBackdrop");
      await loadData();
      showToast("已保存到本地浏览器");
      return;
    }
    const res = await fetch("/api/events", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (res.ok) {
      closeModal("addModalBackdrop");
      await loadData();
      showToast("已添加到日程");
    }
  });

  document.getElementById("settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    const settingsPayload = {
      sources: {
        weibo_sina: f.weibo_sina.checked,
        maoyan: f.maoyan.checked,
        netease: f.netease.checked,
        news_rss: f.news_rss.checked,
        xhs_browser: f.xhs_browser.checked,
      },
      rsshub_urls: f.rsshub_urls.value.split("\n").map((s) => s.trim()).filter(Boolean),
      refresh_interval_minutes: Number(f.refresh_interval_minutes.value) || 15,
      xhs_max_pages: Number(f.xhs_max_pages.value) || 12,
    };
    if (f.weibo_cookie.value.trim()) {
      settingsPayload.weibo_cookie = f.weibo_cookie.value.trim();
    }

    const enabledMap = {};
    document.querySelectorAll("[data-artist-enabled]").forEach((cb) => {
      enabledMap[cb.dataset.artistEnabled] = cb.checked;
    });

    const accountUpdates = [];
    const newName = document.getElementById("newAccName").value.trim();
    const newUrl = document.getElementById("newAccUrl").value.trim();
    if (newName && newUrl) {
      const plat = document.getElementById("newAccPlatform").value;
      const isXhsProfile = plat === "小红书" && newUrl.includes("/user/profile/");
      accountUpdates.push({
        artist_id: document.getElementById("newAccArtist").value,
        platform: plat,
        role: document.getElementById("newAccRole").value,
        name: newName,
        url: newUrl,
        sync_mode: isXhsProfile ? "local_browser" : "direct_link",
        is_verified_profile: true,
      });
    }

    const [r1, r2] = await Promise.all([
      fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(settingsPayload),
      }),
      fetch("/api/artists/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled_map: enabledMap, account_updates: accountUpdates }),
      }),
    ]);

    if (!r1.ok || !r2.ok) {
      showToast("保存设置失败，请检查输入链接格式");
      return;
    }

    closeModal("settingsModalBackdrop");
    await triggerRefresh();
  });

  document.addEventListener("keydown", (e) => {
    const lb = document.getElementById("lightbox");
    if (!lb.hidden) {
      if (e.key === "Escape") closeLightbox();
      else if (e.key === "ArrowLeft") document.getElementById("lightboxPrev").click();
      else if (e.key === "ArrowRight") document.getElementById("lightboxNext").click();
      return;
    }
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      document.getElementById("searchInput").focus();
    } else if (e.key === "Escape") {
      closeDrawer();
      closeModal("addModalBackdrop");
      closeModal("settingsModalBackdrop");
    }
  });
}

bindEvents();
loadData();
