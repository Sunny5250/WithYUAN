// Only the browser holds travel details. A source UID survives Pages re-indexing.
export const PLAN_KEY = "withyuan_plans_v1";
export const STATUSES = ["想去", "已购票", "已参加"];

export function validDate(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return false;
  const ms = Date.parse(iso);
  return Number.isFinite(ms) && new Date(ms).toISOString().startsWith(iso);
}

export function readPlans(storage) {
  const raw = storage.getItem(PLAN_KEY);
  const rows = raw === null ? [] : JSON.parse(raw);
  if (!Array.isArray(rows) || !rows.every(p => p && typeof p.uid === "string" && p.uid &&
      typeof p.title === "string" && validDate(p.date) && STATUSES.includes(p.status) &&
      Array.isArray(p.artistNames) && p.artistNames.every(name => typeof name === "string") &&
      (!p.overrides || Array.isArray(p.overrides)) &&
      ["city", "venue", "time", "seat", "price", "note", "saleStatus"].every(k => p[k] == null || typeof p[k] === "string"))) {
    throw new Error("Invalid plans");
  }
  return rows;
}

// Re-read before writing so edits to other concerts in a second tab are retained.
// Unreadable data must never be silently overwritten with an empty list.
export function writePlan(storage, row, remove = false) {
  const next = readPlans(storage).filter(p => p.uid !== row.uid);
  if (!remove) next.push(row);
  storage.setItem(PLAN_KEY, JSON.stringify(next));
}

export function splitArtists(names) {
  return [...new Set(names.split(/[,，、\n]+/).map(s => s.trim()).filter(Boolean))];
}

export function byDate(a, b) {
  return a.date.localeCompare(b.date) || (a.time || "23:59").localeCompare(b.time || "23:59");
}

export function daysUntil(date, today) {
  return Math.round((Date.parse(date) - Date.parse(today)) / 86400000);
}

export function isUpcoming(p, today) {
  return p.date >= today && p.status !== "已参加" && !/取消|延期|停办/.test(p.saleStatus || "");
}

// Live schedule corrections follow the saved UID. A personal attendance record is
// a snapshot and must not move when a source changes or leaves the rolling window.
export function reconcile(row, live) {
  if (!live || row.status === "已参加") return row;
  const base = { ...row, saleStatus: live.saleStatus };
  if (live.saleOnly) return base;
  for (const k of ["date", "time", "city", "venue", "title", "artistNames"]) {
    if (row.overrides?.includes(k) || !live[k]?.length) continue;
    base[k] = live[k];
  }
  return base;
}

export function conflictsFor(row, plans, today) {
  if (!isUpcoming(row, today)) return [];
  return plans.filter(other => other.uid !== row.uid && other.date === row.date && isUpcoming(other, today));
}

export function summarize(plans, year, today) {
  const annual = plans.filter(p => p.date.slice(0, 4) === String(year)).sort(byDate);
  const attended = annual.filter(p => p.status === "已参加" && p.date <= today);
  const upcoming = annual.filter(p => isUpcoming(p, today));
  const cities = new Set();
  const artists = new Set();
  const days = new Map();
  for (const p of attended) {
    const place = p.city?.trim().replace(/市$/, "");
    if (place && !/^(线上|待定|未知|全国|线上直播)$/.test(place)) cities.add(place);
    for (const name of p.artistNames) if (name.trim()) artists.add(name.trim());
    days.set(p.date, (days.get(p.date) || 0) + 1);
  }
  return { attended, upcoming, cities: [...cities], artists: [...artists], days };
}

// The share image receives aggregate counts only. Never include names typed
// into the title, seat, price, note, date or location fields.
export function shareData(summary, year) {
  const months = Array(12).fill(0);
  for (const [day, count] of summary.days) months[Number(day.slice(5, 7)) - 1] += count;
  return { year, shows: summary.attended.length, cities: summary.cities.length,
    artists: summary.artists.length, months };
}

export function venueMap(row) {
  const venue = row.venue?.trim();
  if (!venue || /^(待定|待公布|线上|大麦|猫眼|大麦 App|票星球|直播间)$/.test(venue) || row.city === "线上") return "";
  const query = new URLSearchParams({ keyword: venue, view: "map", src: "WithYUAN", callnative: "1" });
  if (row.city?.trim()) query.set("city", row.city.trim());
  return "https://uri.amap.com/search?" + query;
}
