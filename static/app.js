const state = {
  isStatic: false,
  view: "schedule",
  category: "全部",
  timeRange: "upcoming",
  platform: "全部",
  feedCategory: "全部",
  query: "",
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

const WEEKDAYS = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
const LOCAL_EVENTS_KEY = "withyuan_local_events_v1";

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

/* CLIENT-SIDE ICS GENERATION (WORKS ON GITHUB PAGES & LOCAL) */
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
    "PRODID:-//WithYUAN//Zhang Yuan Schedule//CN",
    "CALSCALE:GREGORIAN",
    "X-WR-CALNAME:张远行程 · WithYUAN",
  ];
  for (const ev of events) {
    const d = (ev.event_date || "").replace(/-/g, "");
    if (d.length !== 8) continue;
    const t = (ev.event_time || "").replace(/:/g, "");
    lines.push("BEGIN:VEVENT");
    lines.push(`UID:${ev.uid || ev.id}@withyuan`);
    lines.push(`DTSTAMP:${nowStamp}`);
    if (t.length === 4) {
      lines.push(`DTSTART;TZID=Asia/Shanghai:${d}T${t}00`);
    } else {
      lines.push(`DTSTART;VALUE=DATE:${d}`);
    }
    lines.push(`SUMMARY:${icsEscape(ev.title || "张远行程")}`);
    const loc = [ev.city, ev.venue].filter(Boolean).join(" · ");
    if (loc) lines.push(`LOCATION:${icsEscape(loc)}`);
    const desc = [
      ev.description || "",
      ev.price_info ? `票价：${ev.price_info}` : "",
      ev.source_url ? `来源：${ev.source_url}` : "",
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
      const [evRes, fdRes, xhsRes] = await Promise.all([
        evResp.json(),
        fetch(`/api/feeds?q=${encQ}`).then((r) => r.json()),
        fetch("/api/xhs/status").then((r) => r.json()).catch(() => state.xhsStatus),
      ]);
      state.events = evRes.events || [];
      state.feeds = fdRes.feeds || [];
      state.sync = evRes.sync || fdRes.sync || {};
      state.xhsStatus = xhsRes || state.xhsStatus;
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
  const mergedEvents = [...(data.events || []), ...getLocalStoredEvents()];
  mergedEvents.sort((a, b) => (a.event_date || "").localeCompare(b.event_date || ""));

  let events = mergedEvents;
  let feeds = data.feeds || [];
  if (q) {
    events = events.filter((e) =>
      `${e.title} ${e.city} ${e.venue} ${e.description}`.toLowerCase().includes(q)
    );
    feeds = feeds.filter((f) =>
      `${f.title} ${f.content} ${f.author} ${f.tags}`.toLowerCase().includes(q)
    );
  }

  state.events = events;
  state.feeds = feeds;
  state.sync = data.sync || { synced_at: data.generated_at || "" };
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
      await triggerRefresh();
    } else {
      showToast("未检测到登录状态，可重试扫码");
    }
  } catch {
    showToast("打开登录窗口失败");
  }
}

/* RENDER: SCHEDULE */
function renderSchedule() {
  const today = todayISO();
  const upcoming = state.events.filter((e) => e.event_date >= today);

  const spotlightEv =
    upcoming.find((e) => e.is_featured) ||
    upcoming.find((e) => e.category === "演出") ||
    upcoming[0];

  const spotlightMount = document.getElementById("spotlightMount");
  if (spotlightEv && !state.query) {
    const [y, m, d] = spotlightEv.event_date.split("-");
    const meta = [spotlightEv.event_time, spotlightEv.venue].filter(Boolean).join(" · ");
    spotlightMount.innerHTML = `
      <article class="spotlight" data-open-event="${spotlightEv.id}">
        <div class="spotlight-date">
          <span class="spotlight-md">${m}.${d}</span>
          <span class="spotlight-year">${y} · ${getWeekday(spotlightEv.event_date)}</span>
        </div>
        <div class="spotlight-main">
          <div class="spotlight-top">
            <span class="countdown-pill">${formatCountdown(spotlightEv.event_date)}</span>
            ${spotlightEv.city ? `<span class="spotlight-city">${esc(spotlightEv.city)}</span>` : ""}
          </div>
          <h1 class="spotlight-title">${esc(spotlightEv.title)}</h1>
          ${meta ? `<div class="spotlight-meta">${esc(meta)}</div>` : ""}
        </div>
        <div class="spotlight-actions" onclick="event.stopPropagation()">
          <button class="btn-light" data-ics-event="${spotlightEv.id}">加入日历</button>
          ${
            spotlightEv.ticket_url
              ? `<a class="btn-light-ghost" href="${esc(spotlightEv.ticket_url)}" target="_blank" rel="noopener">官方购票</a>`
              : `<button class="btn-light-ghost" data-open-event="${spotlightEv.id}">查看详情</button>`
          }
        </div>
      </article>
    `;
  } else {
    spotlightMount.innerHTML = "";
  }

  const ticketNoticeMount = document.getElementById("ticketNoticeMount");
  const nextTicket = upcoming.find(
    (e) => e.category === "开票" && (!spotlightEv || e.id !== spotlightEv.id)
  );
  if (nextTicket && !state.query) {
    const [, m, d] = nextTicket.event_date.split("-");
    ticketNoticeMount.innerHTML = `
      <div class="ticket-strip" data-open-event="${nextTicket.id}">
        <div class="ticket-strip-left">
          <span class="ticket-badge">开票提醒</span>
          <span class="ticket-strip-text">${esc(nextTicket.title)}</span>
        </div>
        <span class="ticket-strip-time">${m}.${d} ${esc(nextTicket.event_time)} · ${formatCountdown(nextTicket.event_date)}</span>
      </div>
    `;
  } else {
    ticketNoticeMount.innerHTML = "";
  }

  let filtered = state.events.slice();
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
    timeline.innerHTML = `<div class="empty-state">暂无匹配日程</div>`;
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
            const metaParts = [ev.city, ev.venue, ev.event_time].filter(Boolean);
            return `
              <div class="event-row ${isPast ? "is-past" : ""}" data-open-event="${ev.id}">
                <div class="event-date-col">
                  <span class="event-md">${mo}.${da}</span>
                  <span class="event-subdate">${getWeekday(ev.event_date)}</span>
                </div>
                <div class="event-info-col">
                  <div class="event-title-line">
                    <span class="event-title">${esc(ev.title)}</span>
                    <span class="cat-tag cat-${esc(ev.category)}">${esc(ev.category)}</span>
                    ${ev.media_type && ev.media_type !== "图文" && ev.media_type !== "演出" ? `<span class="media-pill">${esc(ev.media_type)}</span>` : ""}
                  </div>
                  ${metaParts.length ? `<div class="event-meta-line">${metaParts.map(esc).join(" · ")}</div>` : ""}
                </div>
                <div class="event-right-col" onclick="event.stopPropagation()">
                  <span class="source-label">
                    <span class="dot dot-${esc(ev.source_platform)}"></span>
                    ${esc(ev.source_platform)}
                  </span>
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

  let items = state.feeds.slice();
  if (state.platform !== "全部") {
    items = items.filter((f) => f.platform === state.platform);
  }
  if (state.feedCategory !== "全部") {
    items = items.filter((f) => f.category === state.feedCategory);
  }

  const mount = document.getElementById("feedMasonry");
  if (!items.length) {
    if (!state.isStatic && state.platform === "小红书" && !state.xhsStatus.logged_in) {
      mount.innerHTML = `
        <div class="xhs-connect-box">
          <p>${state.xhsStatus.playwright_installed ? "登录后即可自动同步小红书行程、路透、物料与周边笔记" : "双击目录中的 setup_browser.command 一键开启本机浏览器抓取"}</p>
          ${state.xhsStatus.playwright_installed ? `<button class="btn-primary" id="inlineXhsLoginBtn">扫码登录小红书</button>` : ""}
        </div>
      `;
      return;
    }
    mount.innerHTML = `<div class="empty-state">暂无匹配动态</div>`;
    return;
  }

  mount.innerHTML = items
    .map((f) => {
      const mediaHtml = buildMediaBlock(f);
      const showBody = f.content && f.content !== f.title;
      return `
        <article class="feed-card">
          ${mediaHtml}
          <div class="feed-inner">
            <div class="feed-head">
              <span class="feed-author">
                <span class="dot dot-${esc(f.platform)}"></span>
                ${esc(f.author || f.platform)}
              </span>
              <span class="feed-time">${esc(f.published_at)}</span>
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
                ${f.url ? `<a class="text-link" href="${esc(f.url)}" target="_blank" rel="noopener">原文 ↗</a>` : ""}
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

  const firstDay = new Date(year, month, 1);
  const startOffset = (firstDay.getDay() + 6) % 7;
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const today = todayISO();

  const byDate = new Map();
  for (const ev of state.events) {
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
    const dots = dayEvents.slice(0, 3).map(() => `<span class="cal-dot"></span>`).join("");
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
    list = state.events.filter((e) => e.event_date.startsWith(ym));
  }

  if (!list.length) {
    sideList.innerHTML = `<div class="empty-state" style="padding:28px 0">当日暂无日程</div>`;
    return;
  }

  sideList.innerHTML = list
    .map(
      (ev) => `
      <div class="aside-item" data-open-event="${ev.id}">
        <div class="aside-item-date">${ev.event_date} ${esc(ev.event_time)}</div>
        <div class="aside-item-title">${esc(ev.title)}</div>
        <div class="aside-item-meta">${[ev.city, ev.venue].filter(Boolean).map(esc).join(" · ")}</div>
      </div>
    `
    )
    .join("");
}

function renderAll() {
  renderSchedule();
  renderFeed();
  renderCalendar();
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
    ["日期", `${ev.event_date}（${getWeekday(ev.event_date)}）${ev.event_time ? " " + ev.event_time : ""}`],
    ev.city ? ["城市", ev.city] : null,
    ev.venue ? ["地点", ev.venue] : null,
    ev.price_info ? ["票价", ev.price_info] : null,
    ev.source_name ? ["来源", ev.source_name] : null,
  ].filter(Boolean);

  document.getElementById("drawerBody").innerHTML = `
    ${ev.cover_url ? `<img class="drawer-cover" src="${esc(proxyImg(ev.cover_url))}" alt="" referrerpolicy="no-referrer" data-lightbox-single="${esc(ev.cover_url)}" />` : ""}
    <h2 class="drawer-title">${esc(ev.title)}</h2>
    <div class="detail-list">
      ${rows.map(([k, v]) => `<div class="detail-row"><span class="detail-key">${esc(k)}</span><span class="detail-val">${esc(v)}</span></div>`).join("")}
    </div>
    ${ev.description ? `<p class="drawer-desc">${esc(ev.description)}</p>` : ""}
    <div class="drawer-actions">
      <button class="btn-primary" data-ics-event="${ev.id}">加入日历 (.ics)</button>
      ${ev.ticket_url ? `<a class="btn-ghost" href="${esc(ev.ticket_url)}" target="_blank" rel="noopener">官方购票</a>` : ""}
      ${ev.source_url ? `<a class="btn-ghost" href="${esc(ev.source_url)}" target="_blank" rel="noopener">查看原文</a>` : ""}
      ${ev.is_manual ? `<button class="btn-danger" data-delete-event="${ev.id}">删除</button>` : ""}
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
  form.weibo_studio.checked = Boolean(cfg.sources?.weibo_studio);
  form.weibo_daidai.checked = Boolean(cfg.sources?.weibo_daidai);
  form.weibo_fans.checked = Boolean(cfg.sources?.weibo_fans);
  form.xhs_browser.checked = Boolean(cfg.sources?.xhs_browser);
  form.xhs_keywords.value = (cfg.xhs_keywords || []).join("\n");
  form.rsshub_urls.value = (cfg.rsshub_urls || []).join("\n");
  form.refresh_interval_minutes.value = cfg.refresh_interval_minutes || 15;

  const st = cfg.xhs_browser_status || {};
  const loginBtn = document.getElementById("xhsLoginBtn");
  if (!st.playwright_installed) {
    loginBtn.textContent = "未安装环境";
  } else if (st.logged_in) {
    loginBtn.textContent = "已登录 · 重新扫码";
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
  form.title.value = (fd.title || fd.content).slice(0, 44);
  form.event_date.value = (fd.published_at || todayISO()).slice(0, 10);
  if (fd.category && Array.from(form.category.options).some((o) => o.value === fd.category)) {
    form.category.value = fd.category;
  }
  form.source_platform.value = ["小红书", "微博", "票务"].includes(fd.platform) ? fd.platform : "手动记录";
  form.source_url.value = fd.url || "";
  form.cover_url.value = fd.cover_url || "";
  form.description.value = fd.content || "";
  openModal("addModalBackdrop");
}

/* BINDINGS */
function bindEvents() {
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.view = btn.dataset.view;
      document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("is-active", b === btn));
      document.querySelectorAll(".view").forEach((v) => v.classList.toggle("is-active", v.id === `view-${state.view}`));
    });
  });

  document.getElementById("brandLink").addEventListener("click", (e) => {
    e.preventDefault();
    document.querySelector('.nav-tab[data-view="schedule"]').click();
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
    openModal("addModalBackdrop");
  });
  document.getElementById("settingsBtn").addEventListener("click", openSettingsModal);
  document.getElementById("xhsLoginBtn").addEventListener("click", triggerXhsLogin);

  // Intercept export-all .ics links for client-side download on GitHub Pages
  document.querySelectorAll('a[href="/api/calendar.ics"]').forEach((link) => {
    link.addEventListener("click", (e) => {
      e.preventDefault();
      downloadICS(state.events, "WithYUAN-Schedule.ics");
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
    if (state.isStatic) {
      const list = getLocalStoredEvents();
      list.push({
        ...data,
        id: `local-${Date.now()}`,
        uid: `local-${Date.now()}`,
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
    const payload = {
      sources: {
        weibo_studio: f.weibo_studio.checked,
        weibo_daidai: f.weibo_daidai.checked,
        weibo_fans: f.weibo_fans.checked,
        xhs_browser: f.xhs_browser.checked,
      },
      xhs_keywords: f.xhs_keywords.value.split("\n").map((s) => s.trim()).filter(Boolean),
      rsshub_urls: f.rsshub_urls.value.split("\n").map((s) => s.trim()).filter(Boolean),
      refresh_interval_minutes: Number(f.refresh_interval_minutes.value) || 15,
    };
    await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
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
