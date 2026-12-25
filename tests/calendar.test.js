const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { Script } = require("node:vm");

const script = new Script(readFileSync(join(__dirname, "../static/calendar.js"), "utf8"));
const events = [
  { id: 1, title: "音乐节", event_date: "2026-12-26", end_date: "2026-12-27" },
  { id: 2, title: "音乐会", event_date: "2026-12-31", end_date: "2027-01-01", event_time: "19:30" },
  { id: 3, title: "签售会", event_date: "2026-12-27" },
  { id: 4, title: "音乐剧", event_date: "2027-01-02" },
];

// Execute the same classic script as the page, with in-memory buttons and downloads.
function calendar() {
  const state = { calYear: 2026, calMonth: 11, selectedDate: "", query: "", events };
  const elements = {};
  const downloads = [];
  const notices = [];
  const context = {
    state, Blob,
    document: {
      getElementById(id) {
        return elements[id] ??= {
          addEventListener(type, callback) { this[type] = callback; },
          querySelector() { return null; },
        };
      },
      body: { appendChild() {} },
      createElement: () => ({ click() { downloads.push(this); }, remove() {} }),
    },
    URL: { createObjectURL: (blob) => blob },
    setTimeout() {},
    showToast: (message) => notices.push(message),
    matchesGlobalFilter: (ev) => ev.title.includes(state.query),
    todayISO: () => "2026-12-27",
    getWeekday: () => "周日",
    formatArtistLabel: () => "陆虎",
    eventTitle: (ev) => ev.title,
    eventCategory: () => "演出",
    groupBadgeClass: () => "",
    safeUrl: (s) => /^https?:\/\//.test(s) ? s : "",
    esc: String,
  };
  script.runInNewContext(context);
  context.bindCalendar();
  context.renderCalendar();
  const click = (id, dataset) => elements[id].click({
    currentTarget: elements[id], target: { closest: () => ({ dataset }) },
  });
  return { state, elements, downloads, notices, context, click };
}

test("end dates must be valid, inclusive and no earlier than the start", () => {
  const { eventEnd } = calendar().context;
  for (const end_date of ["", undefined, "2026-01-01", "2027-02-29", "2027-13-01", "bad-date"]) {
    assert.equal(eventEnd({ ...events[0], end_date }), events[0].event_date);
  }
  assert.equal(eventEnd({ ...events[0], end_date: "2028-02-29" }), "2028-02-29");
});

test("selecting today, clearing a day and navigating across years keep the list in sync", () => {
  const { state, click, elements } = calendar();
  click("calNextBtn");
  assert.equal(elements.calendarMonthLabel.textContent, "2027年1月");
  assert.match(elements.calendarSideList.innerHTML, /音乐会/);
  click("calTodayBtn");
  assert.equal(state.selectedDate, "2026-12-27");
  assert.match(elements.calendarSideList.innerHTML, /音乐节/);
  assert.doesNotMatch(elements.calendarSideList.innerHTML, /音乐会/);
  click("calendarGrid", { calDate: "2026-12-27" });
  assert.equal(state.selectedDate, "");
  assert.match(elements.calendarSideList.innerHTML, /音乐会/);
  click("calNextBtn");
  click("calPrevBtn");
  assert.equal(elements.calendarMonthLabel.textContent, "2026年12月");
});

test("day/month downloads use the visible matches once each; export all ignores search and dates", async () => {
  const { state, context, click, downloads } = calendar();
  state.query = "音乐";
  context.renderCalendar();
  click("exportFilteredIcsBtn");
  click("calendarGrid", { calDate: "2026-12-27" });
  click("exportFilteredIcsBtn");
  click("exportAllIcsBtn");
  const [month, day, all] = await Promise.all(downloads.map((a) => a.href.text()));
  assert.equal(downloads[0].download, "WithYUAN-2026-12.ics");
  assert.equal(downloads[1].download, "WithYUAN-2026-12-27.ics");
  assert.equal(month.match(/BEGIN:VEVENT/g).length, 2);
  assert.match(month, /DTSTART;TZID=Asia\/Shanghai:20261231T193000/);
  assert.match(month, /DTEND;TZID=Asia\/Shanghai:20270102T000000/);
  assert.equal(day.match(/BEGIN:VEVENT/g).length, 1);
  assert.match(day, /DTSTART;VALUE=DATE:20261226\r\nDTEND;VALUE=DATE:20261228/);
  assert.equal(all.match(/BEGIN:VEVENT/g).length, 4);
});

test("empty selection disables the scoped export and offers a jump to an available month", () => {
  const { context, click, elements, downloads, notices, state } = calendar();
  click("calPrevBtn");
  assert.ok(elements.exportFilteredIcsBtn.disabled);
  assert.match(elements.calendarSideList.innerHTML, /data-cal-jump="2026-12-26"/);
  click("calendarSideList", { calJump: "2026-12-26" });
  assert.equal(state.selectedDate, "2026-12-26");
  assert.ok(!elements.exportFilteredIcsBtn.disabled);
  state.query = "无结果";
  context.renderCalendar();
  assert.match(elements.calendarSideList.innerHTML, /当天暂无日程/);
  assert.ok(elements.exportFilteredIcsBtn.disabled);
  assert.ok(!elements.exportAllIcsBtn.disabled);
  context.downloadICS([]);
  assert.equal(downloads.length, 0);
  assert.equal(notices.length, 1);
});

test("ICS keeps Unicode intact, folds lines by byte length and escapes user text", async () => {
  const { context, downloads } = calendar();
  const title = "演出🎵".repeat(24);
  context.downloadICS([{ ...events[2], title, description: "A,B;C\\D\r\n下一行\rEND:VEVENT" }]);
  const text = await downloads[0].href.text();
  for (const line of text.split("\r\n")) assert.ok(Buffer.byteLength(line) <= 75);
  const unfolded = text.replace(/\r\n /g, "");
  assert.ok(unfolded.includes(title));
  assert.ok(unfolded.includes("DESCRIPTION:A\\,B\\;C\\\\D\\n下一行\\nEND:VEVENT"));
  assert.ok(unfolded.endsWith("END:VCALENDAR\r\n"));
});
