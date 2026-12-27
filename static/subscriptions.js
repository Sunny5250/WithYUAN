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

function openExportDialog(events, filename) {
  if (window.WithGlass) return window.WithGlass.calendar({events, filename});
  const item = events.length === 1 ? events[0] : state.artist;
  downloadICS(events, filename, artistReminderMinutes(item) ?? reminderPreference());
}

function openReminder(id, type = "") {
  let ev = findScheduleEvent(id);
  if (!ev) return showToast("找不到这条日程");
  if (type === "sale" && eventCategory(ev) !== "开票") {
    const [event_date, event_time] = String(ev.sale_at || "").split(/[ T]/);
    if (!validCalendarDate(event_date) || !icsTimed({ event_time })) return showToast("开票时间待公布");
    const uid = `${ev.calendar_uid || ev.uid || ev.id}-sale`;
    ev = { ...ev, event_date, event_time, end_date: "", uid, calendar_uid: uid,
      category: "开票", saleReminder: true, display_title: "", title: `开票 · ${eventTitle(ev)}` };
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
  if (window.WithGlass) return window.WithGlass.calendar({scope, kind:kind === "tickets" ? kind : "all"});
  const url = subscriptionURL(scope, kind === "tickets", artistReminderMinutes(scope) ?? reminderPreference());
  location.href = url.replace(/^https?:/, "webcal:");
}
