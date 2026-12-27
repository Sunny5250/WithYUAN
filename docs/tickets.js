// Tickets use the source's sale status. A show's start is never a sale deadline.
function isTicket(ev) {
  return eventCategory(ev) === "开票" || !!ev.ticket_url || !!ev.sale_at ||
    (eventCategory(ev) !== "周边预售" && /开票|售票|售罄|缺货|补票|已审批|预售|已售|停售|已取消|已延期/.test(ev.sale_status || ""));
}

function saleTime(ev) {
  if (/取消|延期|停售|售罄/.test(ev.sale_status || "")) return "";
  const time = ev.sale_at || (eventCategory(ev) === "开票" && ev.event_time ? `${ev.event_date} ${ev.event_time}` : "");
  if (!/^\d{4}-\d\d-\d\d [0-2]\d:[0-5]\d$/.test(time) || !validCalendarDate(time.slice(0, 10)) || +time.slice(11, 13) > 23) return "";
  return time;
}

function saleEpoch(ev) {
  const time = saleTime(ev);
  return time ? Date.parse(time.replace(" ", "T") + "+08:00") : NaN;
}

function ticketGroup(ev, nowMs = Date.now()) {
  const status = ev.sale_status || "";
  if (/取消|延期|停售/.test(status)) return "其他";
  if (/缺货|售罄/.test(status)) return "缺货登记";
  if (saleEpoch(ev) > nowMs) return "即将开票";
  if (/售票中|预售中|开售中|销售中|有票/.test(status)) return "售票中";
  if (Number.isFinite(saleEpoch(ev))) return "其他";
  if (eventCategory(ev) === "开票" || /即将|待开|补票|二次开票/.test(status)) return "即将开票";
  return "其他";
}

function ticketItems(events) {
  const today = todayISO();
  const ranks = { "即将开票": 1, "售票中": 2, "缺货登记": 3, "其他": 4 };
  return events.filter(ev => isTicket(ev) && eventEnd(ev) >= today)
    .sort((a, b) => ranks[ticketGroup(a)] - ranks[ticketGroup(b)] ||
      (saleEpoch(a) || Infinity) - (saleEpoch(b) || Infinity) || compareEvents(a, b));
}

function ticketCountdown(epoch, nowMs = Date.now()) {
  const seconds = Math.ceil((epoch - nowMs) / 1000);
  if (seconds <= 0) return "已到开票时间";
  const days = Math.floor(seconds / 86400);
  const clock = [Math.floor(seconds / 3600) % 24, Math.floor(seconds / 60) % 60, seconds % 60]
    .map(i => String(i).padStart(2, "0")).join(":");
  return (days ? `${days} 天 ` : "") + clock;
}

function updateCountdowns() {
  if (document.hidden) return;
  for (const node of document.querySelectorAll(".view:not([hidden]) [data-countdown]")) {
    const epoch = Number(node.dataset.countdown);
    if (epoch <= Date.now()) {
      if (state.view === "tickets") render();
      else node.textContent = "已到开票时间";
      return;
    }
    node.textContent = ticketCountdown(epoch);
  }
}

function ticketTitle(ev) {
  if (eventCategory(ev) === "开票" && ev.source_platform === "微博") {
    const short = (ev.description || ev.title || "").match(/[「《][^》」]{2,28}[」》](?:\s*收官场)?/);
    if (short) return `${ev.artist_name} ${short[0]}${ev.city ? " · " + ev.city : ""}`;
  }
  return eventTitle(ev);
}

function ticketAction(ev) {
  const action = eventAction(ev);
  const source = safeUrl(ev.source_url);
  return action || (source ? { url: source, label: /取消|延期/.test(ev.sale_status) ? "查看公告" : "查看原文" } : null);
}

function ticketLabel(ev) {
  const status = ev.sale_status;
  if (status && status !== "开票提醒" && status !== "即将开票") return status;
  if (saleEpoch(ev) <= Date.now()) return "已到开票时间";
  return ticketGroup(ev) === "其他" ? "票务信息" : ticketGroup(ev);
}

function ticketWhen(ev) {
  const sale = saleTime(ev);
  if (sale) return `开票 ${shortDate(sale.slice(0, 10))} ${sale.slice(11)}`;
  if (eventCategory(ev) === "开票") return `开票 ${shortDate(ev.event_date)} · 时间待定`;
  return ticketGroup(ev) === "即将开票" ? "开票时间待公布" : "";
}

// Pair a separate sale notice only when the quoted show, city and announced
// date point to one performance. The two records keep their own reminders.
function ticketPerformance(ev, events = state.events) {
  if (eventCategory(ev) !== "开票") return ev;
  if (!ev.artist_id || !ev.city || ev.is_manual || ev.city === "线上") return null;
  const text = ev.description || ev.title || "";
  const work = text.match(/[「《]([^》」]{2,36})[」》]/)?.[1];
  if (!work) return null;
  const dates = [...text.matchAll(/(?:(\d{4})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*日/g)];
  const shows = events.filter(e => {
    if (e.artist_id !== ev.artist_id || e.city !== ev.city || e.is_manual ||
        eventCategory(e) !== "演出" || e.event_date < ev.event_date || !e.title?.includes(work)) return false;
    const [year, month, day] = e.event_date.split("-").map(Number);
    return dates.some(([, y, m, d]) => (!y || +y === year) && +m === month && +d === day);
  });
  return shows.length === 1 ? shows[0] : null;
}

function ticketReminder(ev) {
  if (/取消|延期/.test(ev.sale_status || "")) return "";
  const opening = saleEpoch(ev) > Date.now();
  if (!opening && eventCategory(ev) === "开票" && saleTime(ev)) return "";
  const text = opening ? "开票提醒" : ev.event_time ? "演出提醒" : "加入日历";
  return `<button class="btn-ghost" data-remind="${esc(ev.id)}" ${opening && ev.sale_at ? "data-sale" : ""}>${icon("bell")}${text}</button>`;
}

function ticketCard(ev, featured = false) {
  const label = ticketLabel(ev);
  const action = ticketAction(ev);
  const show = ticketPerformance(ev);
  const info = show ? `演出 ${eventDates(show)}` : "";
  const venue = show === ev ? venueLabel(ev) : ev.venue || (ticketTitle(ev).includes(ev.city) ? "" : ev.city);
  const sale = ticketWhen(ev);
  const image = proxyImg(ev.cover_url);
  return `<article class="sale-card${featured ? " sale-feature" : ""}">
    <div class="sale-upper">
      <button class="sale-main" data-open-event="${esc(ev.id)}">
        ${!featured && image ? `<img class="ticket-poster" loading="lazy" decoding="async" src="${esc(image)}" referrerpolicy="no-referrer" alt="">` : ""}
        <span class="sale-copy">
          <span class="sale-byline">${featured ? icon("ticket") + "下一场开票" : `<span class="status${ticketGroup(ev) === "售票中" ? " selling" : ""}">${esc(label)}</span>`}
            ${esc(formatArtistLabel(ev))}${verificationTag(ev)}${changeBadge(ev)}</span>
          <strong>${esc(ticketTitle(ev))}</strong>
          ${[sale, info, venue].filter(Boolean).map(v => `<span class="sale-detail">${esc(v)}</span>`).join("")}
        </span>
      </button>
      ${bookmarkButton(ev)}
    </div>
    ${featured ? `<div class="sale-clock"><small>距离开票</small><strong data-countdown="${saleEpoch(ev)}">${ticketCountdown(saleEpoch(ev))}</strong></div>` : ""}
    <div class="sale-foot">
      <b>${esc(ev.price_info)}</b>
      ${ticketReminder(ev)}
      ${action ? actionLink(action, featured ? "btn-gold" : "btn-primary") : ""}
    </div>
  </article>`;
}

function renderTickets() {
  const items = ticketItems(state.events.filter(matchesGlobalFilter));
  const visible = state.ticketType === "全部" ? items : items.filter(e => ticketGroup(e) === state.ticketType);
  const feature = visible.find(e => saleEpoch(e) > Date.now());
  $("view-tickets").innerHTML = `<div class="section-header">
    <h1>票务中心<span class="count">${visible.length}</span></h1>
    <div class="ticket-shortcuts"><a class="text-link" href="#plan">追演计划</a><button class="text-link" data-subscribe-tickets>${icon("calendarPlus")}订阅票务</button></div></div>
    <div id="ticketScope" class="ticket-types" aria-label="票务状态">${["全部", "即将开票", "售票中", "缺货登记", "其他"].map(label =>
      `<button class="pill" data-ticket-type="${label}" aria-pressed="${state.ticketType === label}">${label}</button>`).join("")}</div>
    ${feature ? ticketCard(feature, true) : ""}
    <div class="sales-grid">${visible.filter(ev => ev !== feature).map(ev => ticketCard(ev)).join("")}</div>
    ${visible.length ? "" : emptyState("票务")}`;
}

function bindTickets() {
  $("view-tickets").addEventListener("click", e => {
    const tab = e.target.closest("[data-ticket-type]");
    if (tab && !window.WithGlass) {
      state.ticketType = tab.dataset.ticketType;
      renderTickets();
      $("view-tickets").querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
    }
    if (e.target.closest("[data-subscribe-tickets]")) openSubscription("", "tickets");
  });
  setInterval(updateCountdowns, 1000);
}
