"use strict";

const REMINDER_KEY = "withyuan_reminder_minutes_v1";
const REMINDER_TIMES = [[10, "10 分钟"], [60, "1 小时"], [1440, "1 天"], [0, "不提醒"]];
const CAL_GROUPS = { "0713": "group-0713", "个人艺人": "group-solo" };

function reminderPreference() {
  try {
    const raw = localStorage.getItem(REMINDER_KEY);
    if (REMINDER_TIMES.some(([time]) => String(time) === raw)) return Number(raw);
  } catch {
    // An unavailable browser store must not prevent calendar downloads.
  }
  return 10;
}

function rememberReminder(minutes) {
  try { localStorage.setItem(REMINDER_KEY, String(minutes)); } catch {}
}

function calendarDialog(title, contents) {
  const dialog = document.createElement("dialog");
  dialog.className = "modal calendar-dialog";
  dialog.setAttribute("aria-labelledby", "calendarDialogTitle");
  dialog.innerHTML = `<div class="modal-header">
    <h2 id="calendarDialogTitle">${esc(title)}</h2>
    <button class="icon-btn" type="button" aria-label="关闭">${icon("x")}</button>
  </div><div class="calendar-body">${contents}</div>`;
  document.body.append(dialog);
  dialog.querySelector(".modal-header button").onclick = () => dialog.close();
  dialog.addEventListener("click", e => {
    if (e.target !== dialog) return;
    const r = dialog.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dialog.close();
  });
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  return dialog;
}

function alarmOptions() {
  const current = reminderPreference();
  return `<fieldset class="calendar-alarm">
    <legend>提前提醒</legend>
    <div>${REMINDER_TIMES.map(([minutes, label]) =>
      `<label><input type="radio" name="alarm" value="${minutes}" ${current === minutes ? "checked" : ""}>
       <span>${esc(label)}</span></label>`).join("")}</div>
  </fieldset>`;
}

function openExportDialog(events, filename) {
  const ev = events[0];
  const count = events.filter(canRemind).length;
  const single = events.length === 1;
  const info = single ? `<strong>${esc(eventTitle(ev))}</strong>
    <span>${esc([formatArtistLabel(ev, true), ev.saleReminder ? "开票" : eventCategory(ev), ev.event_date, ev.event_time].filter(Boolean).join(" · "))}</span>`
    : `<strong>${events.length} 条日程</strong>`;
  let detail = "导入日历后，由日历应用提醒。";
  if (!count) {
    detail = single && !icsTimed(ev) ? "时间待定，按全天日程导出。" : "仅导出日程，不设置提醒。";
  } else if (count < events.length) {
    detail = `为其中 ${count} 条已定时的日程设置提醒。`;
  }
  const dialog = calendarDialog(single ? "加入日历" : "导出日程", `
    <div class="calendar-summary">${info}</div>
    ${count ? alarmOptions() : ""}
    <p class="calendar-hint">${detail}</p>
    <button type="button" class="btn-primary">${icon("calendarPlus")}下载日历文件</button>`);
  dialog.querySelector(".btn-primary").onclick = () => {
    const minutes = Number(dialog.querySelector("input:checked")?.value || 0);
    if (count) rememberReminder(minutes);
    downloadICS(events, filename, minutes);
    dialog.close();
  };
  dialog.showModal();
}

function openReminder(id, type = "") {
  let ev = findScheduleEvent(id);
  if (!ev) return showToast("找不到这条日程");
  if (type === "sale" && eventCategory(ev) !== "开票") {
    const [event_date, event_time] = String(ev.sale_at || "").split(/[ T]/);
    if (!validCalendarDate(event_date) || !icsTimed({ event_time })) return showToast("开票时间待公布");
    const uid = `${ev.calendar_uid || ev.uid || ev.id}-sale`;
    ev = { ...ev, event_date, event_time, end_date: "", uid, calendar_uid: uid,
      category: "开票", saleReminder: true, title: `开票 · ${eventTitle(ev)}` };
  }
  downloadICS([ev], `WithYUAN-${ev.event_date}.ics`);
}

// Public URLs only describe a published scope and an alarm. No private entries, bookmarks or tokens.
function subscriptionURL(scope, tickets, minutes) {
  const base = state.isStatic && location.protocol === "https:" ? location.href : "https://sunny5250.github.io/WithYUAN/";
  const slug = `${scope}${tickets ? "-tickets" : ""}${minutes ? `-${minutes}` : ""}`;
  return new URL(`./calendars/${encodeURIComponent(slug)}.ics`, base).href;
}

function openSubscription(artistId = "", kind = "") {
  const selection = artistId || (state.artist !== "全部" ? state.artist : CAL_GROUPS[state.group]);
  const scope = selection === "group-sgqt" || !selection && state.group === "十个勤天"
    ? "sgqt" : followId(selection) || "all";
  const groups = Object.entries(CAL_GROUPS).map(([label, value]) =>
    `<option value="${value}">${esc(label)} · 全部</option>`).join("");
  const artists = state.artists.map(a =>
    `<option value="${esc(a.id)}">${esc(a.name)}${a.is_group ? " · 团体" : ""}</option>`).join("");
  const dialog = calendarDialog("订阅日历", `
    <div class="calendar-scope">
      <label class="field">订阅范围<select name="scope">
        <option value="all">全部艺人</option>${groups}<optgroup label="单独订阅">${artists}</optgroup>
      </select></label>
      <label class="field">日程类型<select name="kind">
        <option value="all">全部日程</option><option value="tickets">仅票务</option>
      </select></label>
    </div>
    ${alarmOptions()}
    <p class="calendar-hint">仅订阅公开日程，提醒由日历应用管理。</p>
    <div class="calendar-actions">
      <a class="btn-primary">${icon("calendarPlus")}打开日历</a>
      <button class="btn-ghost" type="button">复制订阅链接</button>
    </div>
    <label class="field" hidden>长按复制订阅链接<input readonly type="url"></label>`);
  const target = dialog.querySelector('[name="scope"]');
  const filter = dialog.querySelector('[name="kind"]');
  target.value = scope;
  filter.value = kind === "tickets" ? kind : "all";
  const link = dialog.querySelector("a");
  const copy = dialog.querySelector(".btn-ghost");
  const field = dialog.querySelector('input[type="url"]');
  let minutes;
  function refresh() {
    minutes = Number(dialog.querySelector("input:checked").value);
    field.value = subscriptionURL(target.value || "all", filter.value === "tickets", minutes);
    field.parentElement.hidden = true;
    link.href = field.value.replace(/^https?:/, "webcal:");
    copy.textContent = "复制订阅链接";
  }
  dialog.onchange = refresh;
  link.onclick = () => rememberReminder(minutes);
  copy.onclick = async () => {
    rememberReminder(minutes);
    try {
      await navigator.clipboard.writeText(field.value);
      copy.textContent = "已复制链接";
    } catch {
      field.parentElement.hidden = false;
      field.focus();
      field.select();
    }
  };
  refresh();
  dialog.showModal();
}
