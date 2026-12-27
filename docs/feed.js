// A numeric row ID can change on each Pages build. Keep activity against the source UID.
const feedActivity = {
  known: null, fresh: new Set(), read: new Set(), hidden: new Set(),
  links: new Map(), byUid: new Map(), order: "智能排序",
};
const FEED_HISTORY_KEYS = {
  read: "withyuan_read_posts_v1", hidden: "withyuan_hidden_posts_v1", known: "withyuan_known_posts_v1",
};
const feedRoles = ["本人", "工作室", "后援会", "团体官号", "助理", "票务", "音乐", "媒体", "周边/IP"];

function feedKey(feed) {
  return feed.uid || [feed.author, feed.published_at, feed.url || feed.id].join("|");
}

function postKeys(feed) {
  return [feed, ...(feed.copies || [])].map(feedKey);
}

function isReadFeed(feed) { return postKeys(feed).every(key => feedActivity.read.has(key)); }
function isNewFeed(feed) {
  return postKeys(feed).some(key => feedActivity.fresh.has(key) && !feedActivity.read.has(key) && !feedActivity.hidden.has(key));
}

function initFeedState(feeds, archived = false) {
  // A visit compares snapshots only once. Loading the history shard is not a new visit.
  if (!archived && typeof rememberBriefVisit === "function") rememberBriefVisit();
  if (!feedActivity.known) {
    for (const [kind, key] of Object.entries(FEED_HISTORY_KEYS)) feedActivity[kind] = new Set(storedList(key));
  }
  const { known, fresh, links, byUid } = feedActivity;
  if (!archived && known.size) {
    for (const key of feeds.map(feedKey)) if (!known.has(key)) fresh.add(key);
  }
  // Preserve older IDs through short source outages and changes to the 360-post export window.
  for (const feed of feeds) {
    const key = feedKey(feed);
    known.delete(key);
    known.add(key);
  }
  if (known.size > 3000) feedActivity.known = new Set([...known].slice(-3000));
  try { localStorage.setItem(FEED_HISTORY_KEYS.known, JSON.stringify([...feedActivity.known])); }
  catch { /* A private tab can still use in-memory history. */ }

  links.clear();
  byUid.clear();
  for (const event of state.events) {
    for (const row of [event, ...(event.related || [])]) {
      if (row.uid) byUid.set(`feed-${row.uid}`, event);
      for (const url of [row.source_url, row.ticket_url, row.action_url]) {
        const link = safeUrl(url);
        if (link && !/^https?:\/\/[^/]+\/?$/i.test(link)) links.set(link, event);
      }
    }
  }
}

function updateFeedHistory(kind, keys, enabled) {
  const next = new Set(feedActivity[kind]);
  for (const key of keys) enabled ? next.add(key) : next.delete(key);
  const bounded = new Set([...next].slice(-3000));
  if (!saveList(FEED_HISTORY_KEYS[kind], bounded)) return false;
  feedActivity[kind] = bounded;
  return true;
}

function postEvent(feed) {
  return feedActivity.byUid.get(feed.uid) || feedActivity.links.get(safeUrl(feed.url));
}

function postCategory(feed, event) {
  return event && feed.platform === "猫眼" ? eventCategory(event) : feed.category;
}

function feedRole(feed) {
  return /后援|行程|粉丝/.test(feed.account_role) ? "后援会" : (feed.account_role || "其他");
}

function officialFeed(feed) {
  return ["本人", "工作室", "官方", "团体官号", "助理"].includes(feedRole(feed));
}

function postFingerprint(feed) {
  // Ticket listings can have identical dates, prices and addresses for distinct events.
  if (feed.platform === "猫眼") return "";
  const body = (feed.content || feed.title || "").normalize("NFKC").toLowerCase();
  return body.replace(/https?:\/\/[a-z0-9./?&=%_+-]+/gi, "").replace(/\[超话\]/g, "").replace(/[^\p{L}\p{N}]/gu, "");
}

// Compare only same-day, same-artist posts. Avoid coalescing different times or prices.
function samePost(left, right) {
  const a = left.text, b = right.text;
  if (!a || !b) return false;
  if (a === b) return a.length >= 12;
  if (Math.min(a.length, b.length) < 32) return false;
  const notices = /延期|取消|改期|加场|补票|二次开票|售罄|停售|更正/g;
  if (a.match(notices)?.join() !== b.match(notices)?.join()) return false;
  if (a.includes(b) || b.includes(a)) return true; // a fan account quoting the entire official post
  if (a.match(/\d+/g)?.join() !== b.match(/\d+/g)?.join()) return false;
  if (Math.min(a.length, b.length) < 0.83 * Math.max(a.length, b.length)) return false;
  // Four-character overlaps tolerate punctuation, attribution and a short changed introduction.
  function chunks(row) {
    if (!row.chunks) {
      row.chunks = new Set();
      for (let i = 0; i <= row.text.length - 4; i++) row.chunks.add(row.text.slice(i, i + 4));
    }
    return row.chunks;
  }
  const source = chunks(left), target = chunks(right);
  let shared = 0;
  for (const chunk of source) if (target.has(chunk)) shared++;
  return shared / Math.max(source.size, target.size) >= 0.84;
}

// Timestamps in the public data are Beijing local time. Keep the exact date as a tooltip.
function feedEpoch(time) {
  if (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?$/.test(time)) return NaN;
  return Date.parse(time.replace(" ", "T") + "+08:00");
}

function relativeFeedTime(time, now = Date.now()) {
  const epoch = feedEpoch(time);
  const age = now - epoch;
  if (!Number.isFinite(age) || age < 0) return (time || "").slice(5, 16);
  const min = Math.floor(age / 60000);
  if (min < 1) return "刚刚";
  if (min < 60) return min + " 分钟前";
  const day = t => Math.floor((t + 8 * 3600000) / 86400000);
  if (day(now) === day(epoch)) return Math.floor(min / 60) + " 小时前";
  if (day(now) === day(epoch) + 1) return "昨天 " + time.slice(11, 16);
  const year = new Date(now + 8 * 3600000).getUTCFullYear();
  return time.slice(0, 4) === String(year) ? time.slice(5, 16) : time.slice(0, 10);
}

// Hours, not permanent boosts. Routine posts naturally catch up with an old announcement.
function feedRank(feed) {
  const event = postEvent(feed);
  const content = [feed.title, feed.content].join(" ");
  const source = officialFeed(feed) || ["音乐", "周边/IP", "票务"].includes(feedRole(feed));
  let hours = source ? 14 : 0;
  if (event?.verification === "官宣") hours += 10;
  if (event?.verification === "待确认") hours -= 12;
  if (event && eventEnd(event) < todayISO()) hours -= 22;
  if (source && /官宣|定档|开票|加场|上映|首播|首演|新专辑|新歌|新单曲|正式上线/.test(content)) hours += 15;
  if (source && /取消|延期|改期|补票|二次开票|紧急通知/.test(content)) hours += 20;
  if (["演出", "开票", "音乐", "影视"].includes(postCategory(feed, event))) hours += 6;
  if (!source && /传闻|网传|疑似|辟谣|恋情|八卦|澄清|吃瓜|绯闻/.test(content)) hours -= 48;
  if (feedRole(feed) === "媒体" && !event) hours -= 12;
  if (/^(?:转发微博|转发|\/\/@)/.test(content.trim())) hours -= 10;
  return (feedEpoch(feed.published_at) || 0) + hours * 3600000;
}

function getSocialItems(feeds, { hidden = false, order = "智能排序" } = {}) {
  const items = feeds.filter(f => {
    if (feedActivity.hidden.has(feedKey(f)) !== hidden) return false;
    if (f.platform !== "猫眼") return true;
    const event = postEvent(f);
    return event ? eventEnd(event) >= todayISO() : !f.title?.startsWith("[已结束]");
  }).sort((a, b) => {
    const t1 = a.published_at || "", t2 = b.published_at || "";
    const role = order !== "最新发布" ? Number(officialFeed(b)) - Number(officialFeed(a)) : 0;
    return t2.slice(0, 10).localeCompare(t1.slice(0, 10)) || role || t2.localeCompare(t1);
  });
  const groups = new Map();
  const result = [];
  for (const feed of items) {
    const key = [feed.artist_id, feed.published_at?.slice(0, 10)].join("|");
    const row = { ...feed, copies: [] };
    const post = { text: postFingerprint(row), row };
    const peers = groups.get(key) || [];
    const same = peers.find(existing => samePost(existing, post));
    if (same) {
      same.row.copies.push(feed);
    } else {
      peers.push(post);
      groups.set(key, peers);
      result.push(row);
    }
  }
  if (order === "智能排序") {
    // Keep the official copy as the face of the merged post before ranking.
    const ranks = new Map(result.map(row => [row, feedRank(row)]));
    result.sort((a, b) => ranks.get(b) - ranks.get(a));
  }
  return result;
}

function feedImages(feed) {
  const images = Array.isArray(feed.images) && feed.images.length ? feed.images : [feed.cover_url];
  return [...new Set(images.map(safeUrl).filter(Boolean))];
}

function videoPreviewUrl(feed) {
  if (feed.media_type !== "视频" || feed.category === "音乐") return "";
  const url = safeUrl(feed.video_url || feed.url);
  return /^https:\/\/[^?#]+\.(?:mp4|webm)(?:[?#]|$)/i.test(url) ? url : "";
}

function feedMedia(feed) {
  const images = feedImages(feed);
  let watchLink = "";
  if (feed.media_type === "视频") {
    const preview = videoPreviewUrl(feed);
    const original = safeUrl(feed.url);
    // The Sina mirror only renders the article. Open the corresponding Weibo
    // post for its player and keep the mirror as the separate text link.
    const mid = feed.platform === "微博" && original.match(/^https:\/\/www\.sina\.cn\/news\/detail\/(\d{15,20})\.html$/)?.[1];
    const url = mid ? `https://m.weibo.cn/detail/${mid}` : original;
    const label = preview ? "预览视频" : mid ? "在微博查看" : "原站观看";
    if (preview) return `<button class="social-video ${images.length ? "has-poster" : ""}" data-feed-video>
      ${images.length ? `<img src="${esc(proxyImg(images[0]))}" loading="lazy" alt="" referrerpolicy="no-referrer" />` : ""}
      <span>${icon("play")}${label}</span></button>`;
    // A video announcement may also contain a gallery. Keep it swipeable.
    if (url) watchLink = `<a class="social-video" href="${esc(url)}" target="_blank" rel="noopener noreferrer">
      <span>${icon("play")}${label}${icon("arrowUpRight")}</span></a>`;
  }
  if (!images.length) return watchLink;
  const single = images.length === 1;
  const tiles = images.slice(0, 6).map((url, index) => `
    <button class="${single ? "media-cover-wrap" : "media-tile"}" data-feed-image="${index}"
      aria-label="查看第 ${index + 1} 张图片，共 ${images.length} 张">
      <img ${single ? 'class="media-cover-img"' : ""} src="${esc(proxyImg(url))}" alt=""
        loading="lazy" decoding="async" referrerpolicy="no-referrer" />
      ${index === 5 && images.length > 6 ? `<span class="media-more">+${images.length - 6}</span>` : ""}
    </button>`).join("");
  const columns = [2, 4].includes(images.length) ? 2 : 3;
  const gallery = single ? tiles : `<div class="media-grid media-grid-${columns}">${tiles}</div>`;
  return gallery + watchLink;
}

function feedText(feed) {
  function clean(value) {
    const trimmed = (value || "").replace(/\u200b/g, "").trim();
    if (feed.platform !== "微博") return trimmed;
    // Legacy snapshots sometimes include the end of a device name before the text.
    return trimmed.replace(/^(?:1[0-9] Pro(?: Max)?|S\d{2} 旗舰版)\s+/i, "");
  }
  const title = clean(feed.title);
  const body = clean(feed.content);
  if (feed.platform === "猫眼") {
    const info = body.match(/^关联艺人：([^｜]*)｜时间：([^｜]+)｜状态：([^｜]+)(?:｜票价：([^｜]+))?(?:｜地址：(.+))?$/);
    if (info && title.startsWith(`[${info[3]}]`)) {
      const [, names, time, , price, address] = info;
      return `<h3 class="feed-title">${esc(title)}</h3>
        <div class="post-ticket">
          ${names.includes("、") ? `<span>${icon("users")}${esc(names)}</span>` : ""}
          <span>${icon("clock")}${esc(time)}${price ? ` · ${esc(price)}` : ""}</span>
          ${address ? `<span>${icon("pin")}${esc(address)}</span>` : ""}
        </div>`;
    }
  }
  // The Weibo title is often just the first 48 characters of the post.
  const heading = body.startsWith(title) && (body !== title || title.length > 100 || title.includes("t.cn/")) ? "" : title;
  const links = [];
  const text = Array.from((body === heading ? "" : body).replace(/\u0000/g, "").replace(/https?:\/\/t\.cn\/[\w-]+/gi, url => {
    links.push(url);
    return "\u0000";
  }));
  function renderText(text) {
    return esc(text).replace(/\u0000/g, () =>
      `<a class="post-link" href="${esc(links.shift())}" target="_blank" rel="noopener noreferrer">网页链接${icon("arrowUpRight")}</a>`);
  }
  const preview = text.slice(0, 100).join("");
  const rest = text.slice(100).join("");
  const visible = renderText(preview);
  const more = rest ? `<span>…</span><span hidden>${renderText(rest)}</span>
    <button class="text-link feed-expand" aria-expanded="false">展开全文</button>` : "";
  return `${heading ? `<h3 class="feed-title">${esc(heading)}</h3>` : ""}
    ${preview ? `<p class="feed-body">${visible}${more}</p>` : ""}`;
}

function relatedFeeds(feed) {
  if (!feed.copies?.length) return "";
  return `<details class="feed-sources"><summary>${feed.copies.length + 1} 条相关动态${icon("chevronDown")}</summary>
    ${[feed, ...feed.copies].map(source => {
      const link = safeUrl(source.url);
      const label = esc([source.author || source.platform, source.published_at?.slice(5, 16)].filter(Boolean).join(" · "));
      return link ? `<a href="${esc(link)}" target="_blank" rel="noopener noreferrer">${label}${icon("arrowUpRight")}</a>`
        : `<span>${label}</span>`;
    }).join("")}</details>`;
}

function socialCard(feed) {
  const event = postEvent(feed) || (feed.copies || []).map(postEvent).find(Boolean);
  return feedCard({ feed, event, category: postCategory(feed, event) });
}

function feedCard({ feed, event, category }) {
  const artist = formatArtistLabel(feed);
  const author = (feed.platform === "猫眼" && artist ? artist : feed.author) || artist || feed.platform;
  const url = safeUrl(feed.url);
  const stamp = relativeFeedTime(feed.published_at);
  const role = feedRole(feed);
  const read = isReadFeed(feed);
  const hidden = feedActivity.hidden.has(feedKey(feed));
  const profile = feed.artist_id && state.artistMap.has(feed.artist_id);
  const avatar = profile && typeof artistAvatar === "function" ? artistAvatar(feed.artist_id) : "";
  const action = event
    ? `<button class="text-link" data-open-event="${esc(event.id)}">${icon("calendar")}查看日程</button>`
    : `<button class="text-link" data-promote-feed="${esc(feed.id)}">${icon("plus")}转日程</button>`;
  const status = isNewFeed(feed);
  return `<article class="feed-card ${feed.priority >= 2 ? "is-priority-high" : ""}${read ? " is-read" : ""}"
    data-feed-id="${esc(feed.id)}" data-post-keys="${esc(JSON.stringify(postKeys(feed)))}">
    <div class="feed-head">
      <div class="feed-head-left">
        ${profile ? `<button class="feed-avatar" data-profile="${esc(feed.artist_id)}" aria-label="查看${esc(artist)}主页">${avatar}</button>` : ""}
        <div class="feed-byline">
          <strong class="feed-author" title="${esc(author)}">${esc(author)}</strong>
          <span class="feed-time" title="${esc(feed.published_at)}">${esc([feed.platform, role && role !== "其他" && !author.includes(role) ? role : ""].filter(Boolean).join(" · "))}${stamp ? ` · <time data-published="${esc(feed.published_at)}">${esc(stamp)}</time>` : ""}</span>
        </div>
      </div>
      <span class="feed-new-tag" ${status ? "" : "hidden"}>新增</span>
      <button class="social-read" data-read-feed aria-pressed="${read}" aria-label="${read ? "标为未读" : "标为已读"}" title="${read ? "标为未读" : "标为已读"}">${read ? `${icon("check")}已读` : "未读"}</button>
    </div>
    <div class="feed-inner">
      ${feedText(feed)}
      ${feedMedia(feed)}
      ${relatedFeeds(feed)}
      <div class="feed-foot">
        <div class="feed-meta-left">
          ${category ? `<span class="cat-tag cat-${esc(category)}">${esc(category)}</span>` : ""}
          <button class="social-hide" data-hide-feed aria-pressed="${hidden}">${hidden ? "恢复" : "不感兴趣"}</button>
        </div>
        <div class="feed-actions">
          ${action}
          ${url ? `<a class="text-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">原文${icon("arrowUpRight")}</a>` : ""}
        </div>
      </div>
    </div>
  </article>`;
}

function viewFeedItems() {
  const role = state.feedRole || "全部";
  const selected = state.feeds.filter(matchesGlobalFilter)
    .filter(f => state.platform === "全部" || state.platform === f.platform)
    .filter(f => !state.feedUrgentOnly || isHighlight(f))
    .filter(f => role === "全部" || feedRole(f) === role)
    .filter(f => state.feedCategory === "全部" || state.feedCategory === postCategory(f, postEvent(f)));
  const items = getSocialItems(selected, { hidden: state.feedStatus === "已隐藏", order: feedActivity.order });
  switch (state.feedStatus) {
    case "未读": return items.filter(f => !isReadFeed(f));
    case "已读": return items.filter(isReadFeed);
    case "新增": return items.filter(isNewFeed);
    default: return items;
  }
}

function renderFeed() {
  const platforms = new Set(state.feeds.map(f => f.platform));
  if (!state.isStatic) platforms.add("小红书");
  const order = ["全部", "微博", "猫眼", "小红书", "网易云", "新闻", "票务"];
  const filters = $("platformFilters");
  const names = [...new Set([...order, ...platforms])].filter(p => p === "全部" || platforms.has(p));
  if (!names.includes(state.platform)) state.platform = "全部";
  if (filters.dataset.names !== names.join("|")) {
    filters.dataset.names = names.join("|");
    filters.innerHTML = names.map(p =>
      `<button class="pill" data-platform="${esc(p)}">${p === "全部" ? "全部平台" : esc(p)}</button>`).join("");
  }
  for (const button of filters.children) {
    const active = button.dataset.platform === state.platform;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", active);
  }
  const roles = [...new Set([...feedRoles, ...state.feeds.map(feedRole)])].filter(r => state.feeds.some(f => feedRole(f) === r));
  if (!roles.includes(state.feedRole)) state.feedRole = "全部";
  $("feedRole").innerHTML = '<option value="全部">全部身份</option>' + roles.map(r => `<option>${esc(r)}</option>`).join("");
  const values = { feedRole: state.feedRole, feedStatus: state.feedStatus || "全部", feedCategoryFilters: state.feedCategory, feedOrder: feedActivity.order };
  for (const [id, value] of Object.entries(values)) {
    $(id).value = value;
    $(id).parentElement.classList.toggle("is-active", !["全部", "智能排序"].includes(value));
  }
  const urgent = $("feedUrgentBtn");
  urgent.classList.toggle("is-active", state.feedUrgentOnly);
  urgent.setAttribute("aria-pressed", state.feedUrgentOnly);
  const active = Number(state.feedUrgentOnly) + Number(state.feedRole !== "全部") + Number(state.feedCategory !== "全部");
  $("toggleFeedOptions").innerHTML = `${icon("sliders")}筛选${active ? " " + active : ""}`;
  $("toggleFeedOptions").classList.toggle("is-active", !!active);

  const items = viewFeedItems();
  const mount = $("feedMasonry");
  $("feedCount").textContent = items.length;
  const hidden = state.feedStatus === "已隐藏";
  $("batchFeed").disabled = !(hidden ? items.length : items.some(f => !isReadFeed(f)));
  $("batchFeed").textContent = hidden ? "恢复全部" : "全部已读";
  if (!items.length) {
    if (!state.isStatic && state.platform === "小红书" && !state.feeds.some(f => f.platform === "小红书")) {
      mount.innerHTML = `<div class="empty-state xhs-connect-box">${state.xhsStatus.playwright_installed
        ? `<button class="btn-primary" id="inlineXhsBtn">${state.xhsStatus.logged_in ? "同步小红书" : "扫码登录小红书"}</button>`
        : '双击 setup_browser.command 安装浏览器后即可登录小红书'}</div>`;
    } else {
      const label = { 已隐藏: "没有隐藏的动态", 新增: "暂无新增动态", 未读: "暂无未读动态", 已读: "暂无已读动态" }[state.feedStatus];
      mount.innerHTML = label ? `<div class="empty-state">${label}<button class="text-link" data-all-posts>查看全部动态</button></div>` : emptyState("动态");
    }
    return;
  }
  function append(start) {
    mount.insertAdjacentHTML("beforeend", items.slice(start, state.feedLimit).map(socialCard).join(""));
    if (state.feedLimit >= items.length) return;
    mount.insertAdjacentHTML("beforeend", `<div class="feed-more">
      <button class="btn-ghost">加载更多${icon("chevronDown")}</button></div>`);
    const more = mount.lastElementChild;
    more.querySelector("button").addEventListener("click", () => {
      more.remove();
      const previous = state.feedLimit;
      state.feedLimit += 18;
      append(previous);
    });
  }
  mount.replaceChildren();
  append(0);
}

function openFeedVideo(button, feed) {
  const url = videoPreviewUrl(feed);
  if (!url) return;
  const wrap = document.createElement("div");
  const close = document.createElement("button");
  wrap.className = "feed-player";
  close.className = "icon-btn";
  close.setAttribute("aria-label", "关闭视频预览");
  close.innerHTML = icon("x");
  const video = document.createElement("video");
  video.className = "feed-video";
  video.controls = video.playsInline = true;
  video.setAttribute("aria-label", feed.title || "视频预览");
  close.onclick = () => {
    video.pause();
    wrap.replaceWith(button);
    button.focus({ preventScroll: true });
  };
  wrap.append(video, close);
  video.addEventListener("error", () => {
    wrap.replaceWith(button);
    showToast(safeUrl(feed.url) ? "视频暂不可用，请查看原文" : "视频暂不可用");
  }, { once: true });
  // Assign the source only following a click, never during a background refresh.
  video.src = url;
  button.replaceWith(wrap);
  video.addEventListener("ended", () => wrap.replaceWith(button), { once: true });
  video.play().catch(() => {});
}

function markFeedCard(card, keys, read) {
  if (!updateFeedHistory("read", keys, read)) return;
  card.classList.toggle("is-read", read);
  const action = card.querySelector("[data-read-feed]");
  action.setAttribute("aria-pressed", read);
  action.setAttribute("aria-label", action.title = read ? "标为未读" : "标为已读");
  action.innerHTML = read ? `${icon("check")}已读` : "未读";
  const tag = card.querySelector(".feed-new-tag");
  const wasNew = !tag.hidden;
  tag.hidden = read || !keys.some(key => feedActivity.fresh.has(key) && !feedActivity.hidden.has(key));
  const heading = card.closest(".hub-news")?.querySelector(".section-header h2");
  const nowNew = !tag.hidden;
  if (heading && wasNew !== nowNew) {
    const label = heading.querySelector(".new-label") || document.createElement("span");
    label.className = "new-label";
    const count = (parseInt(label.textContent, 10) || 0) + (wasNew ? -1 : 1);
    if (count > 0) {
      label.textContent = `${count} 条新动态`;
      heading.append(label);
    } else label.remove();
  }
  if (state.view === "home" && wasNew !== nowNew) refreshDailyBrief();
  if (state.view === "feed" && state.feedStatus !== "已隐藏") {
    $("batchFeed").disabled = !viewFeedItems().some(f => !isReadFeed(f));
  }
}

function handlePostClick(e) {
  const card = e.target.closest(".feed-card[data-feed-id]");
  if (!card) return;
  const keys = JSON.parse(card.dataset.postKeys);
  const hide = e.target.closest("[data-hide-feed]");
  if (hide) {
    const shouldHide = hide.getAttribute("aria-pressed") !== "true";
    if (!updateFeedHistory("hidden", keys, shouldHide)) return;
    render();
    showToast(shouldHide ? "已隐藏，可在「已隐藏」中恢复" : "已恢复动态");
    return;
  }
  const mark = e.target.closest("[data-read-feed]");
  if (mark) {
    markFeedCard(card, keys, mark.getAttribute("aria-pressed") !== "true");
    if (state.view === "feed" && ["未读", "已读", "新增"].includes(state.feedStatus)) renderFeed();
    return;
  }
  if (!card.classList.contains("is-read") &&
      e.target.closest(".feed-expand, [data-feed-image], [data-feed-video], [data-open-event], [data-promote-feed], a")) {
    markFeedCard(card, keys, true);
  }
  const expand = e.target.closest(".feed-expand");
  if (expand) {
    const open = expand.getAttribute("aria-expanded") === "true";
    const rest = expand.previousElementSibling;
    rest.hidden = open;
    rest.previousElementSibling.hidden = !open;
    expand.setAttribute("aria-expanded", !open);
    expand.textContent = open ? "展开全文" : "收起";
    return;
  }
  const media = e.target.closest("[data-feed-image], [data-feed-video]");
  if (!media) return;
  const feed = state.feeds.find(f => feedKey(f) === keys[0]);
  if (!feed) return;
  if (media.hasAttribute("data-feed-video")) return openFeedVideo(media, feed);
  const images = feedImages(feed);
  const available = images.filter((_, i) => i >= 6 || card.querySelector(`[data-feed-image="${i}"]`));
  openLightbox(available, available.indexOf(images[media.dataset.feedImage]));
}

function feedSelect(id, label, values) {
  return `<label class="select-tool"><select id="${id}" aria-label="${label}">
    ${values.map(v => `<option value="${v}">${v === "全部" ? "全部动态" : v}</option>`).join("")}
  </select>${icon("chevronDown")}</label>`;
}

function bindFeed() {
  const updateTimes = () => {
    if (document.hidden) return;
    for (const time of document.querySelectorAll(".view:not([hidden]) time[data-published]"))
      time.textContent = relativeFeedTime(time.dataset.published);
  };
  setInterval(updateTimes, 60000);
  document.addEventListener("visibilitychange", updateTimes);

  function update(filters) {
    Object.assign(state, filters, { feedLimit: 18 });
    renderFeed();
  }

  const urgent = $("feedUrgentBtn");
  const categories = $("feedCategoryFilters");
  const bar = $("platformFilters").parentElement;
  urgent.parentElement.insertAdjacentHTML("beforeend", `<div class="social-actions">
    <button class="text-link" id="batchFeed">全部已读</button>
    ${feedSelect("feedStatus", "阅读状态", ["全部", "新增", "未读", "已读", "已隐藏"])}</div>`);
  bar.insertAdjacentHTML("beforeend", `<button id="toggleFeedOptions" class="tool-btn" aria-controls="feedOptions" aria-expanded="false">${icon("sliders")}筛选</button>
    <div id="feedOptions">${feedSelect("feedOrder", "动态排序", ["智能排序", "官方优先", "最新发布"])}
    ${feedSelect("feedRole", "账号身份", [])}</div>`);
  $("feedOptions").append(categories.parentElement, urgent);
  categories.innerHTML = '<option value="全部">全部分类</option>' +
    CATEGORIES.map(c => `<option>${esc(c)}</option>`).join("");
  for (const [id, field] of [["feedRole", "feedRole"], ["feedStatus", "feedStatus"], ["feedCategoryFilters", "feedCategory"]]) {
    $(id).onchange = () => update({ [field]: $(id).value });
  }
  $("feedOrder").onchange = () => {
    feedActivity.order = $("feedOrder").value;
    update({});
  };
  $("toggleFeedOptions").onclick = e => {
    const button = e.currentTarget;
    button.setAttribute("aria-expanded", button.getAttribute("aria-expanded") !== "true");
  };
  $("batchFeed").onclick = () => {
    const items = viewFeedItems();
    const restore = state.feedStatus === "已隐藏";
    if (!updateFeedHistory(restore ? "hidden" : "read", items.flatMap(postKeys), !restore)) return;
    renderFeed();
    showToast(restore ? "已恢复筛选中的动态" : "筛选中的动态已全部标为已读");
  };
  $("platformFilters").addEventListener("click", e => {
    const button = e.target.closest("[data-platform]");
    if (button) update({ platform: button.dataset.platform });
  });
  urgent.onclick = () => update({ feedUrgentOnly: !state.feedUrgentOnly });

  // Cards also appear on artist profiles and in the personalized view.
  document.addEventListener("error", e => {
    if (!e.target.matches?.(".feed-card img")) return;
    const poster = e.target.closest(".social-video");
    if (poster) {
      poster.classList.remove("has-poster");
      e.target.remove();
      return;
    }
    const tile = e.target.closest("[data-feed-image]");
    if (!tile) return;
    const grid = tile.closest(".media-grid");
    tile.remove();
    if (grid && !grid.childElementCount) grid.remove();
  }, true);
  document.addEventListener("click", handlePostClick);
  $("feedMasonry").addEventListener("click", async e => {
    if (e.target.closest("[data-all-posts]")) return update({ feedStatus: "全部" });
    const xhs = e.target.closest("#inlineXhsBtn");
    if (!xhs) return;
    xhs.disabled = true;
    try { await (state.xhsStatus.logged_in ? triggerXhsSync() : triggerXhsLogin()); }
    finally { xhs.disabled = false; }
  });
  window.addEventListener("hashchange", () => {
    document.querySelectorAll(".feed-video").forEach(video => video.pause());
  });
}
