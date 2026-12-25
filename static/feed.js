function feedImages(feed) {
  const images = Array.isArray(feed.images) && feed.images.length ? feed.images : [feed.cover_url];
  return [...new Set(images.map(safeUrl).filter(Boolean))];
}

function feedMedia(feed) {
  const images = feedImages(feed);
  if (!images.length) return "";
  const single = images.length === 1;
  const tiles = images.slice(0, 6).map((url, index) => `
    <button class="${single ? "media-cover-wrap" : "media-tile"}" data-feed-image="${index}"
      aria-label="查看第 ${index + 1} 张图片，共 ${images.length} 张">
      <img ${single ? 'class="media-cover-img"' : ""} src="${esc(proxyImg(url))}" alt=""
        loading="lazy" decoding="async" referrerpolicy="no-referrer" />
      ${index === 5 && images.length > 6 ? `<span class="media-more">+${images.length - 6}</span>` : ""}
      ${!index && feed.media_type === "视频" ? `<span class="media-play-badge">${icon("play")}</span>` : ""}
    </button>`).join("");
  const columns = [2, 4].includes(images.length) ? 2 : 3;
  return single ? tiles : `<div class="media-grid media-grid-${columns}">${tiles}</div>`;
}

function feedText(feed) {
  const title = (feed.title || "").trim();
  const body = (feed.content || "").trim();
  // The Weibo title is often just the first 48 characters of the post.
  const heading = body.startsWith(title) && (body !== title || title.length > 100) ? "" : title;
  const text = Array.from(body === heading ? "" : body);
  const preview = text.slice(0, 100).join("");
  const rest = text.slice(100).join("");
  const more = rest ? `<span>…</span><span hidden>${esc(rest)}</span>
    <button class="text-link feed-expand" aria-expanded="false">展开全文</button>` : "";
  return `${heading ? `<h3 class="feed-title">${esc(heading)}</h3>` : ""}
    ${preview ? `<p class="feed-body">${esc(preview)}${more}</p>` : ""}`;
}

function feedCard({ feed, event, category }) {
  const artist = formatArtistLabel(feed);
  const author = feed.author && feed.author !== artist ? feed.author : feed.platform || "";
  const url = safeUrl(feed.url);
  const stamp = (feed.published_at || "").slice(5, 16);
  const role = feed.account_role;
  const action = event
    ? `<button class="text-link" data-open-event="${esc(event.id)}">${icon("calendar")}查看日程</button>`
    : `<button class="text-link" data-promote-feed="${esc(feed.id)}">${icon("plus")}转日程</button>`;
  return `<article class="feed-card ${feed.priority >= 2 ? "is-priority-high" : ""}" data-feed-id="${esc(feed.id)}">
    ${feedMedia(feed)}
    <div class="feed-inner">
      <div class="feed-head">
        <div class="feed-head-left">
          <span class="artist-badge ${groupBadgeClass(feed.group_name)}">${esc(artist)}</span>
          <span class="feed-author" title="${esc(feed.platform)}">
            <span class="dot dot-${esc(feed.platform)}"></span>${esc(author)}
          </span>
          ${role && !author.includes(role) ? `<span class="role-chip">${esc(role)}</span>` : ""}
        </div>
        <span class="feed-time" title="${esc(feed.published_at)}">${esc(stamp)}</span>
      </div>
      ${feedText(feed)}
      <div class="feed-foot">
        <div class="feed-meta-left">
          ${category ? `<span class="cat-tag cat-${esc(category)}">${esc(category)}</span>` : ""}
          ${feed.likes ? `<span class="feed-likes">♡ ${esc(feed.likes)}</span>` : ""}
        </div>
        <div class="feed-actions">
          ${action}
          ${url ? `<a class="text-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">原文${icon("arrowUpRight")}</a>` : ""}
        </div>
      </div>
    </div>
  </article>`;
}

function renderFeed() {
  const platforms = new Set(state.feeds.map((f) => f.platform));
  if (!state.isStatic) platforms.add("小红书");
  const order = ["全部", "微博", "猫眼", "小红书", "网易云", "新闻", "票务"];
  const filters = document.getElementById("platformFilters");
  const names = [...new Set([...order, ...platforms])].filter((p) => p === "全部" || platforms.has(p));
  if (!names.includes(state.platform)) state.platform = "全部";
  if (filters.dataset.names !== names.join("|")) {
    filters.dataset.names = names.join("|");
    filters.innerHTML = names.map((p) =>
      `<button class="pill" data-platform="${esc(p)}">${p === "全部" ? "全部平台" : esc(p)}</button>`).join("");
  }
  for (const button of filters.children) {
    const active = button.dataset.platform === state.platform;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", active);
  }
  document.getElementById("feedCategoryFilters").value = state.feedCategory;
  const urgent = document.getElementById("feedUrgentBtn");
  urgent.classList.toggle("is-active", state.feedUrgentOnly);
  urgent.setAttribute("aria-pressed", state.feedUrgentOnly);

  // Imported posts share a source URL with their event, even after merging ticket listings.
  const byLink = new Map();
  const byFeed = new Map();
  for (const event of state.events) {
    if (event.uid) byFeed.set(`feed-${event.uid}`, event);
    const reposts = (event.related || []).map(row => row.source_url);
    for (const url of [event.source_url, event.ticket_url, event.action_url, ...reposts]) {
      const link = safeUrl(url);
      if (link && !/^https?:\/\/[^/]+\/?$/i.test(link)) byLink.set(link, event);
    }
  }
  const items = state.feeds.filter(matchesGlobalFilter)
    .filter((f) => state.platform === "全部" || state.platform === f.platform)
    .filter((f) => !state.feedUrgentOnly || isHighlight(f))
    .map((feed) => {
      const event = byFeed.get(feed.uid) || byLink.get(safeUrl(feed.url));
      const category = event && feed.platform === "猫眼" ? eventCategory(event) : feed.category;
      return { feed, event, category };
    })
    .filter(({ feed, event }) => feed.platform !== "猫眼" ||
      (event ? eventEnd(event) >= todayISO() : !feed.title?.startsWith("[已结束]")))
    .filter(({ category }) => state.feedCategory === "全部" || state.feedCategory === category);

  const mount = document.getElementById("feedMasonry");
  document.getElementById("feedCount").textContent = items.length;
  if (!items.length) {
    if (!state.isStatic && state.platform === "小红书" && !state.feeds.some((f) => f.platform === "小红书")) {
      mount.innerHTML = `<div class="empty-state xhs-connect-box">${state.xhsStatus.playwright_installed
        ? `<button class="btn-primary" id="inlineXhsBtn">${state.xhsStatus.logged_in ? "同步小红书" : "扫码登录小红书"}</button>`
        : '双击 setup_browser.command 安装浏览器后即可登录小红书'}</div>`;
    } else {
      mount.innerHTML = emptyState("动态");
    }
    return;
  }
  // Append only the next batch to preserve open text and already loaded images.
  function append(start) {
    mount.insertAdjacentHTML("beforeend", items.slice(start, state.feedLimit).map(feedCard).join(""));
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

function bindFeed() {
  function update(filters) {
    Object.assign(state, filters, { feedLimit: 18 });
    renderFeed();
  }
  const categories = document.getElementById("feedCategoryFilters");
  categories.innerHTML = '<option value="全部">全部分类</option>' +
    CATEGORIES.map((c) => `<option>${esc(c)}</option>`).join("");
  categories.addEventListener("change", () => update({ feedCategory: categories.value }));
  document.getElementById("platformFilters").addEventListener("click", (e) => {
    const button = e.target.closest("[data-platform]");
    if (button) update({ platform: button.dataset.platform });
  });
  document.getElementById("feedUrgentBtn").addEventListener("click", () => {
    update({ feedUrgentOnly: !state.feedUrgentOnly });
  });
  const mount = document.getElementById("feedMasonry");
  mount.addEventListener("error", (e) => {
    const tile = e.target.closest("[data-feed-image]");
    if (!tile) return;
    const grid = tile.closest(".media-grid");
    tile.remove();
    if (grid && !grid.childElementCount) grid.remove();
  }, true);
  mount.addEventListener("click", async (e) => {
    const xhs = e.target.closest("#inlineXhsBtn");
    if (xhs) {
      xhs.disabled = true;
      try { await (state.xhsStatus.logged_in ? triggerXhsSync() : triggerXhsLogin()); }
      finally { xhs.disabled = false; }
      return;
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
    const image = e.target.closest("[data-feed-image]");
    if (!image) return;
    const card = image.closest("[data-feed-id]");
    const feed = state.feeds.find((f) => String(f.id) === card.dataset.feedId);
    const images = feedImages(feed);
    const available = images.filter((_, i) => i >= 6 || card.querySelector(`[data-feed-image="${i}"]`));
    openLightbox(available, available.indexOf(images[image.dataset.feedImage]));
  });
}
