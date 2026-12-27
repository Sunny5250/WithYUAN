// All dates are local calendar days. The source's end_date is inclusive.
function validCalendarDate(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return false;
  const date = new Date(iso + "T00:00:00Z");
  return Number.isFinite(date.getTime()) && date.toISOString().startsWith(iso);
}

function eventEnd(ev) {
  return ev.end_date > ev.event_date && validCalendarDate(ev.end_date) ? ev.end_date : ev.event_date;
}

function icsEscape(value) {
  return String(value || "").replace(/[\\,;]/g, "\\$&").replace(/\r\n?|\n/g, "\\n");
}

// RFC 5545 folds lines at 75 octets, including the space on continuation lines.
function icsFold(line) {
  let result = "";
  let bytes = 0;
  for (const char of line) {
    const code = char.codePointAt(0);
    const width = code < 128 ? 1 : code < 2048 ? 2 : code < 65536 ? 3 : 4;
    if (bytes + width > 75) {
      result += "\r\n ";
      bytes = 1;
    }
    result += char;
    bytes += width;
  }
  return result;
}

const ICS_ALARMS = { 10: "-PT10M", 60: "-PT1H", 1440: "-P1D" };

function icsTimed(ev) {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(ev.event_time);
}

function canRemind(ev) {
  return icsTimed(ev) && !["已取消", "取消", "已停办", "延期", "已延期"].includes(ev.sale_status);
}

function downloadICS(events, filename = "WithYUAN-Schedule.ics", reminder = null) {
  const unique = new Map();
  for (const ev of events) {
    if (validCalendarDate(ev.event_date)) unique.set(ev.calendar_uid || ev.uid || ev.id, ev);
  }
  const items = [...unique.values()];
  if (!items.length) return showToast("没有可导出的日程");
  if (reminder === null && typeof openExportDialog === "function") return openExportDialog(items, filename);

  const stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15) + "Z";
  const lines = [
    "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//WithYUAN//Schedule//CN",
    "CALSCALE:GREGORIAN", "X-WR-CALNAME:WithYUAN 日程", "X-WR-TIMEZONE:Asia/Shanghai",
    "BEGIN:VTIMEZONE", "TZID:Asia/Shanghai", "BEGIN:STANDARD", "DTSTART:19700101T000000",
    "TZOFFSETFROM:+0800", "TZOFFSETTO:+0800", "TZNAME:CST", "END:STANDARD", "END:VTIMEZONE",
  ];
  for (const ev of items) {
    const start = ev.event_date.replace(/-/g, "");
    const timed = icsTimed(ev);
    lines.push("BEGIN:VEVENT", `UID:${icsEscape(ev.calendar_uid || ev.uid || ev.id)}@withyuan`, `DTSTAMP:${stamp}`,
      `SEQUENCE:${Number(ev.calendar_sequence) || 0}`);
    lines.push(timed
      ? `DTSTART;TZID=Asia/Shanghai:${start}T${ev.event_time.replace(":", "")}00`
      : `DTSTART;VALUE=DATE:${start}`);
    const end = eventEnd(ev);
    if (end > ev.event_date) {
      const exclusive = new Date(end + "T00:00:00Z");
      exclusive.setUTCDate(exclusive.getUTCDate() + 1);
      const date = exclusive.toISOString().slice(0, 10).replace(/-/g, "");
      lines.push(timed ? `DTEND;TZID=Asia/Shanghai:${date}T000000` : `DTEND;VALUE=DATE:${date}`);
    }
    const status = ev.sale_status || "";
    if (["已取消", "取消", "已停办"].includes(status)) lines.push("STATUS:CANCELLED");
    const artist = formatArtistLabel(ev, true);
    const title = eventTitle(ev);
    const prefix = artist && !title.includes(artist) ? `[${artist}] ` : "";
    const sale = eventCategory(ev) === "开票" && !title.includes("开票") ? "开票 · " : "";
    const tag = ["已取消", "取消", "已改期", "已延期", "补票", "二次开票"].includes(status) && !title.includes(status);
    const summary = icsEscape((tag ? status + " · " : "") + sale + prefix + title);
    lines.push(`SUMMARY:${summary}`);
    const location = [ev.city, ev.venue].filter(Boolean).join(" · ");
    if (location) lines.push(`LOCATION:${icsEscape(location)}`);
    const url = safeUrl(ev.ticket_url) || safeUrl(ev.action_url) || safeUrl(ev.source_url);
    const description = [status, ev.description, ev.price_info, url].filter(Boolean).join("\n");
    if (description) lines.push(`DESCRIPTION:${icsEscape(description)}`);
    if (url) lines.push(`URL:${url}`);
    if (Object.hasOwn(ICS_ALARMS, reminder) && canRemind(ev)) {
      lines.push("BEGIN:VALARM", `TRIGGER:${ICS_ALARMS[reminder]}`, "ACTION:DISPLAY", `DESCRIPTION:${summary}`, "END:VALARM");
    }
    lines.push("END:VEVENT");
  }
  lines.push("END:VCALENDAR");

  const blob = new Blob([lines.map(icsFold).join("\r\n") + "\r\n"], { type: "text/calendar;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

// The sidebar and the scoped download always use the same date intersection.
function calendarSelection() {
  const month = `${state.calYear}-${String(state.calMonth + 1).padStart(2, "0")}`;
  const days = new Date(state.calYear, state.calMonth + 1, 0).getDate();
  const matches = state.events.filter(matchesGlobalFilter)
    .filter((ev) => validCalendarDate(ev.event_date))
    .sort((a, b) => a.event_date.localeCompare(b.event_date) || (a.event_time || "").localeCompare(b.event_time || ""));
  const monthEvents = matches.filter((ev) => ev.event_date <= `${month}-${days}` && eventEnd(ev) >= `${month}-01`);
  const onDay = (iso) => monthEvents.filter((ev) => ev.event_date <= iso && eventEnd(ev) >= iso);
  const items = state.selectedDate ? onDay(state.selectedDate) : monthEvents;
  return { month, days, matches, onDay, items };
}

function renderCalendar() {
  if (typeof rememberPage === "function") rememberPage();
  const { month, days, matches, onDay, items } = calendarSelection();
  const { calYear, calMonth, selectedDate } = state;
  const today = todayISO();
  const label = (iso) => `${Number(iso.slice(5, 7))}月${Number(iso.slice(8))}日`;
  document.getElementById("calendarMonthLabel").textContent = `${calYear}年${calMonth + 1}月`;

  const offset = (new Date(calYear, calMonth, 1).getDay() + 6) % 7;
  let cells = '<div class="cal-cell is-empty" aria-hidden="true"></div>'.repeat(offset);
  for (let day = 1; day <= days; day++) {
    const iso = `${month}-${String(day).padStart(2, "0")}`;
    const events = onDay(iso);
    const dots = events.slice(0, 3).map((ev) => {
      const color = ev.priority >= 2 ? "dot-urgent" : ev.group_name === "十个勤天" ? "dot-sgqt" : "";
      return `<span class="cal-dot ${color}"></span>`;
    }).join("");
    const classes = ["cal-cell", iso === today && "is-today", iso === selectedDate && "is-selected"].filter(Boolean);
    cells += `<button class="${classes.join(" ")}" data-cal-date="${iso}" aria-pressed="${iso === selectedDate}"
      ${iso === today ? 'aria-current="date"' : ""} aria-label="${label(iso)} ${getWeekday(iso)}，${events.length} 条日程">
      <span>${day}</span><span class="cal-dots">${dots}</span></button>`;
  }
  document.getElementById("calendarGrid").innerHTML = cells;
  document.getElementById("calendarSideTitle").innerHTML = selectedDate
    ? `${label(selectedDate)} <button class="text-link" data-cal-show-month>查看全月</button>`
    : `${calMonth + 1}月日程 · ${items.length}`;
  const filtered = document.getElementById("exportFilteredIcsBtn");
  filtered.textContent = selectedDate ? "导出当日" : "导出本月";
  filtered.disabled = !items.length;
  document.getElementById("exportAllIcsBtn").disabled = !state.events.length;

  const list = document.getElementById("calendarSideList");
  if (!items.length) {
    const next = matches.find((ev) => ev.event_date > `${month}-${days}`) || matches.at(-1);
    const jump = next && !selectedDate
      ? `<button class="text-link" data-cal-jump="${next.event_date}">查看 ${next.event_date}</button>` : "";
    list.innerHTML = `<div class="empty-state">${selectedDate ? "当天" : "本月"}暂无日程 ${jump}</div>`;
    return;
  }
  list.innerHTML = items.map((ev) => {
    const end = eventEnd(ev);
    const date = label(ev.event_date) + (end > ev.event_date ? ` – ${label(end)}` : "");
    const meta = [eventCategory(ev), ev.venue || ev.city, ev.sale_status].filter(Boolean);
    return `<button class="aside-item" data-open-event="${esc(ev.id)}">
      <span class="aside-item-date">
        <span class="artist-badge ${groupBadgeClass(ev.group_name)}">${esc(formatArtistLabel(ev))}</span>
        <span>${date} ${esc(ev.event_time)}</span>
      </span>
      <span class="aside-item-title">${esc(eventTitle(ev))}</span>
      <span class="aside-item-meta">${meta.map(esc).join(" · ")}</span>
    </button>`;
  }).join("");
}

function bindCalendar() {
  document.getElementById("subscribeBtn")?.addEventListener("click", () => openSubscription());
  function jumpTo(iso) {
    state.calYear = Number(iso.slice(0, 4));
    state.calMonth = Number(iso.slice(5, 7)) - 1;
    state.selectedDate = iso;
    renderCalendar();
  }
  function shiftMonth(delta) {
    const month = new Date(state.calYear, state.calMonth + delta, 1);
    state.calYear = month.getFullYear();
    state.calMonth = month.getMonth();
    state.selectedDate = "";
    renderCalendar();
  }
  for (const panel of ["calendarGrid","calendarSideList"]) {
    const area = document.getElementById(panel);
    let touch;
    area.addEventListener("touchstart", e => {
      touch = e.touches.length === 1 ? e.touches[0] : null;
    }, {passive:true});
    area.addEventListener("touchend", e => {
      if (!touch || e.touches.length) return;
      const dx = e.changedTouches[0].clientX - touch.clientX;
      const dy = e.changedTouches[0].clientY - touch.clientY;
      touch = null;
      if (Math.abs(dx) < 48 || Math.abs(dx) < Math.abs(dy) * 1.6) return;
      const step = dx < 0 ? 1 : -1;
      if (!state.selectedDate) return shiftMonth(step);
      jumpTo(shiftDate(state.selectedDate,step));
    }, {passive:true});
  }
  document.getElementById("calPrevBtn").addEventListener("click", () => shiftMonth(-1));
  document.getElementById("calNextBtn").addEventListener("click", () => shiftMonth(1));
  document.getElementById("calTodayBtn").addEventListener("click", () => jumpTo(todayISO()));
  document.getElementById("calendarSideTitle").addEventListener("click", (e) => {
    if (e.target.closest("[data-cal-show-month]")) shiftMonth(0);
  });
  document.getElementById("calendarSideList").addEventListener("click", (e) => {
    const jump = e.target.closest("[data-cal-jump]");
    if (jump) jumpTo(jump.dataset.calJump);
  });
  document.getElementById("calendarGrid").addEventListener("click", (e) => {
    const cell = e.target.closest("[data-cal-date]");
    if (!cell) return;
    const date = cell.dataset.calDate;
    state.selectedDate = date === state.selectedDate ? "" : date;
    renderCalendar();
    e.currentTarget.querySelector(`[data-cal-date="${date}"]`)?.focus({ preventScroll: true });
  });
  document.getElementById("exportFilteredIcsBtn").addEventListener("click", async () => {
    if (state.historyBatch && !await ensureHistory()) return;
    const { items, month } = calendarSelection();
    downloadICS(items, `WithYUAN-${state.selectedDate || month}.ics`);
  });
  document.getElementById("exportAllIcsBtn").addEventListener("click", async () => {
    if (state.historyBatch && !await ensureHistory()) return;
    downloadICS(state.events, "WithYUAN-All-Schedule.ics");
  });
}

function shiftDate(iso, step) {
  const date = new Date(iso + "T00:00:00Z");
  date.setUTCDate(date.getUTCDate() + step);
  return date.toISOString().slice(0,10);
}
