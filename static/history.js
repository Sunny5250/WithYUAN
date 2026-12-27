"use strict";

// The full snapshot remains the cloud build's input and a fallback for older deployments.
async function readCurrent() {
  const opts = {cache:"no-cache"};
  try {
    const data = await jsonRequest("./data/current.json",opts);
    if (data.history_batch && Array.isArray(data.events) && Array.isArray(data.feeds) && Array.isArray(data.artists)) return data;
  } catch {}
  return jsonRequest("./data/site-data.json",opts);
}

let pendingHistory;
function scheduleHistory(data) {
  const batch = data.history_batch;
  const trigger = () => {
    if (state.historyBatch !== batch || pendingHistory?.batch !== batch) return;
    ensureHistory();
  };
  pendingHistory = {batch,data};
  if (state.view !== "home" || state.saved.size || state.query) trigger();
  else if (window.requestIdleCallback) requestIdleCallback(trigger,{timeout:1400});
  else setTimeout(trigger,300);
}

async function ensureHistory() {
  const job = pendingHistory;
  if (!state.historyBatch || job?.batch !== state.historyBatch) return true;
  if (job.promise) return job.promise;
  job.promise = loadOlder(job);
  const result = await job.promise;
  if (!result) job.promise = null;
  return result;
}

async function loadOlder({data, batch}) {
  const stillCurrent = () => state.historyBatch === batch && pendingHistory?.data === data;
  try {
    let events, feeds;
    try {
      const more = await jsonRequest("./data/history.json?batch=" + encodeURIComponent(batch));
      if (more.history_batch !== batch) throw new Error("Data version changed");
      events = data.events.concat(more.events);
      feeds = data.feeds.concat(more.feeds).sort((a,b)=>(b.published_at||"").localeCompare(a.published_at||"") || b.priority-a.priority);
    } catch {
      const all = await jsonRequest("./data/site-data.json",{cache:"no-cache"});
      if (all.generated_at !== data.generated_at) throw new Error("Data version changed");
      events = all.events;
      feeds = all.feeds;
    }
    if (!stillCurrent()) return true;
    state.events = groupAnnouncements(events.filter(e => e.is_manual || !FORMER_SGQT_IDS.has(e.artist_id)))
      .concat(storedList(LOCAL_EVENTS_KEY)).sort(compareEvents);
    state.feeds = feeds.filter(f => !FORMER_SGQT_IDS.has(f.artist_id));
    initChanges(state.events, data.changes, state.sync.synced_at);
    initFeedState(state.feeds,true);
    state.historyBatch = "";
    pendingHistory = null;
    if (!state.archiveChecked && state.saved.size) restoreBookmarks();
    // Do not interrupt playback, a form, or an expanded card while filling older rows.
    if (state.view !== "home" || state.query || state.saved.size) {
      if (!document.querySelector(".view:not([hidden]) :is(.feed-expand[aria-expanded=true],.feed-video,details[open])")) render();
    }
    return true;
  } catch {
    if (stillCurrent()) showToast("历史记录暂时不可用，请刷新重试");
    return false;
  }
}

// Route entries hold their own scroll position and filters, including feed pagination.
// Search terms and positions stay in memory for the lifetime of this tab.
const visits = new Map();
let visitID = 0, currentVisit;
function rememberPage() {
  if (!currentVisit || currentVisit.hash !== location.hash) return;
  const keys = [...Object.keys(initialFilters), "rawQuery","calYear","calMonth","miniYear","miniMonth","returnTo","profileChannel"];
  currentVisit.filters = Object.fromEntries(keys.map(k => [k, state[k]]));
}
function bindPageHistory() {
  history.scrollRestoration = "manual";
  window.addEventListener("scroll",()=>{
    if (currentVisit?.hash === location.hash) {
      currentVisit.y = window.scrollY;
      currentVisit.filters.feedLimit = state.feedLimit;
    }
  },{passive:true});
}
function enterPage() {
  const prior = visits.get(history.state?.wy);
  if (prior && prior.hash === location.hash && prior !== currentVisit) {
    currentVisit = prior;
    Object.assign(state,prior.filters);
    $("searchInput").value = state.rawQuery ?? state.query;
    return prior.y;
  }
  currentVisit = {hash:location.hash,filters:{},y:0};
  visits.set(++visitID,currentVisit);
  history.replaceState({wy:visitID},"");
  if(visits.size > 100) visits.delete(visits.keys().next().value);
  return null;
}
function restoreScroll(y) {
  const visit = currentVisit;
  window.scrollTo(0,0);
  if (!y) return;
  const restore = () => requestAnimationFrame(()=> {
    if (visit === currentVisit) window.scrollTo(0,y);
  });
  if (state.historyBatch) ensureHistory().then(restore);
  else restore();
}
