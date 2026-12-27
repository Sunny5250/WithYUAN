"use strict";

// Only recommendations are personalized. An artist's profile and direct searches
// still expose their full public activity, even after selecting a few topics.
const FOLLOW_PREFS_KEY = "withyuan_artist_preferences_v1";
const TOPICS = {
  stage: "演出与开票", theatre: "音乐剧", music: "音乐", variety: "综艺",
  screen: "影视", activity: "线下活动", business: "商务", goods: "周边",
  live: "直播", other: "日常",
};
const ARTIST_TOPICS = {
  group: ["variety", "activity", "music", "goods"],
  actor: ["screen", "activity", "business", "variety"],
  musical: ["stage", "theatre", "music", "variety"],
  singer: ["stage", "music", "variety", "goods"],
};

function artistFocus(id) {
  if (id === "sgqt") return "group";
  if (["tianxiwei", "maoxiaotong", "yushuxin"].includes(id)) return "actor";
  return id === "huangzihongfan" ? "musical" : "singer";
}

function artistTopics(id) {
  const first = ARTIST_TOPICS[artistFocus(id)];
  return [...new Set([...first, ...Object.keys(TOPICS)])].map(key => ({
    value: key,
    label: id === "sgqt" && key === "variety" ? "团综" : TOPICS[key],
  }));
}

function itemTopics(item) {
  const tags = new Set();
  const category = item.category;
  const description = [item.title, item.content, item.description].filter(Boolean).join(" ");
  const merch = category === "周边预售" || item.account_role === "周边/IP";
  if (merch) tags.add("goods");
  if (/音乐剧/.test(description)) tags.add("theatre");
  if (!merch && (["演出", "开票"].includes(category) || item.ticket_url || item.sale_at ||
      /巡演|演唱会|音乐节|加场|音乐会|二次开票|补票/.test(description))) tags.add("stage");
  if (category === "影视" || /电视剧|新剧|开机|杀青|追剧日历|电影|剧集/.test(description)) tags.add("screen");
  if (category === "综艺" || /综艺|团综|录制|种地吧|你好种地少年/.test(description)) tags.add("variety");
  if (["活动", "路演"].includes(category) || /见面会|签售|线下活动/.test(description)) tags.add("activity");
  if (category === "音乐" || item.account_role === "音乐" || /新歌|单曲|专辑|主题曲/.test(description)) tags.add("music");
  if (category === "商务" || /品牌|代言/.test(description)) tags.add("business");
  if (category === "直播") tags.add("live");
  if (!tags.size) tags.add("other");
  return tags;
}

function readFollowPreferences() {
  const entries = storedList(FOLLOW_PREFS_KEY).filter(row => row && typeof row.id === "string");
  const byArtist = new Map();
  for (const { id, topics, minutes } of entries) {
    const selected = Array.isArray(topics) ? topics.filter(key => Object.hasOwn(TOPICS, key)) : [];
    byArtist.set(id, { topics: selected.length ? selected : null,
      minutes: [0, 10, 60, 1440].includes(minutes) ? minutes : null });
  }
  return byArtist;
}

let followPreferences;
function artistPreferences(id) {
  followPreferences ??= readFollowPreferences();
  return followPreferences.get(id) || { topics: null, minutes: null };
}

function saveArtistPreferences(id, topics, minutes) {
  artistPreferences(id);
  const next = new Map(followPreferences);
  const chosen = [...new Set(topics)].filter(key => Object.hasOwn(TOPICS, key));
  if (!chosen.length) return false;
  const selection = chosen.length === Object.keys(TOPICS).length ? null : chosen;
  if (selection === null && minutes === null) next.delete(id);
  else next.set(id, { topics: selection, minutes });
  if (!saveList(FOLLOW_PREFS_KEY, Array.from(next, ([key, value]) => ({ id: key, ...value })))) return false;
  followPreferences = next;
  return true;
}

function matchesFollowPreference(item) {
  let topics;
  return itemArtists(item).some(id => {
    if (!state.starred.has(id)) return false;
    const selected = artistPreferences(id).topics;
    // Account cards contain no subject. Keep followed profiles accessible.
    if (!selected || !(item.category || item.platform || item.event_date)) return true;
    topics ??= itemTopics(item);
    return selected.some(key => topics.has(key));
  });
}

function artistReminderMinutes(artistOrItem) {
  if (!artistOrItem) return null;
  if (typeof artistOrItem === "string") return artistPreferences(artistOrItem).minutes;
  const ids = itemArtists(artistOrItem);
  // A direct artist selection takes precedence in a shared appearance.
  if (ids.includes(state.artist)) return artistPreferences(state.artist).minutes;
  const followed = ids.filter(id => state.starred.has(id));
  const minutes = (followed.length ? followed : ids)
    .map(id => artistPreferences(id).minutes).filter(n => n !== null);
  return minutes.length ? Math.max(...minutes) : null;
}
