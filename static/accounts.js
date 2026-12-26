function accountLink(artist, account) {
  const href = safeUrl(account.url);
  if (!href) return "";
  const url = new URL(href);
  // The registry also includes verified search sources such as Maoyan.
  const search = url.hostname.startsWith("search.") || url.hostname === "s.weibo.com" ||
    /\/search(?:[./_?#]|$)/i.test(url.pathname + url.hash);
  if (state.profileOnly && search) return "";
  const kind = search ? "搜索" : "主页";
  const { platform, name, role, handle } = account;
  const text = [artist.name, artist.group_label, platform, name, role, handle, kind, href].join(" ");
  if (!matchesGlobalFilter({ artist_id: artist.id, group_name: artist.group }, text)) return "";

  const key = platform === "网易云" ? `ncm-${artist.id}` : account.id;
  const report = state.sync?.sources?.[key];
  const sync = report?.ok ? `上次同步 ${report.count} 条` :
    account.sync_mode === "local_browser" ? "本机同步" : "";
  const label = name?.replace(`${platform} · `, "").replace(" · 网易云音乐", "") || handle || artist.name;
  return `
    <a class="acc-chip${search ? " is-search" : ""}" href="${esc(href)}" target="_blank" rel="noopener"
       title="${esc([handle || name, sync].filter(Boolean).join(" · "))}">
      <span class="acc-chip-platform">${esc(platform)}</span>
      <span class="acc-chip-name">${esc(label)}</span>
      <span class="acc-chip-role">${esc(role)}</span>
      <span class="acc-destination">${kind}${icon(search ? "search" : "arrowUpRight")}</span>
    </a>`;
}

function renderAccounts() {
  const accounts = state.artists.flatMap((a) => a.accounts || []);
  const platforms = ["全部", ...new Set(accounts.map((a) => a.platform))];
  const roles = ["全部", ...new Set(accounts.map((a) => a.role))];
  const tabs = $("accPlatformFilters");
  const select = $("accRoleFilters");
  // Keep keyboard focus and horizontal scroll while the selection changes.
  if (tabs.dataset.options !== platforms.join("|")) {
    tabs.dataset.options = platforms.join("|");
    tabs.innerHTML = platforms.map((p) => `
      <button class="pill" data-acc-platform="${esc(p)}">${p === "全部" ? "全部平台" : esc(p)}</button>`).join("");
  }
  if (select.dataset.options !== roles.join("|")) {
    select.dataset.options = roles.join("|");
    select.replaceChildren(...roles.map((role) => new Option(role === "全部" ? "全部类型" : role, role)));
  }
  for (const tab of tabs.children) {
    const active = state.accPlatform === tab.dataset.accPlatform;
    tab.setAttribute("aria-pressed", String(active));
    tab.classList.toggle("is-active", active);
  }
  select.value = state.accRole;
  $("profileOnly").setAttribute("aria-pressed", String(state.profileOnly));

  const groups = new Map();
  let count = 0;
  for (const artist of state.artists) {
    const links = (artist.accounts || [])
      .filter((a) => state.accPlatform === "全部" || state.accPlatform === a.platform)
      .filter((a) => state.accRole === "全部" || state.accRole === a.role)
      .map((a) => accountLink(artist, a)).filter(Boolean);
    if (!links.length) continue;
    count += links.length;
    if (!groups.has(artist.group)) groups.set(artist.group, { label: artist.group_label, cards: [] });
    groups.get(artist.group).cards.push(`
      <article class="artist-account-card">
        <div class="artist-account-head">
          <div class="artist-account-name-wrap">
            ${starButton(artist)}
            <h3 class="artist-account-name">${profileButton(artist)}</h3>
          </div>
          <div class="artist-account-links">
            <button class="text-link" data-jump-artist-view="schedule" data-jump-artist-id="${esc(artist.id)}" aria-label="${esc(artist.name)}的日程">日程</button>
            <button class="text-link" data-jump-artist-view="feed" data-jump-artist-id="${esc(artist.id)}" aria-label="${esc(artist.name)}的动态">动态</button>
          </div>
        </div>
        <div class="acc-chips">${links.join("")}</div>
      </article>`);
  }
  $("accountCount").textContent = count;
  $("accountsMount").innerHTML = Array.from(groups, ([group, { label, cards }]) => `
    <section>
      <h2 class="acc-group-heading"><span class="dot ${groupDot(group)}"></span>${esc(label || group)}</h2>
      <div class="accounts-grid">${cards.join("")}</div>
    </section>`).join("") || emptyState("账号");
}

function bindAccounts() {
  $("accPlatformFilters").addEventListener("click", (event) => {
    const button = event.target.closest("[data-acc-platform]");
    if (!button) return;
    state.accPlatform = button.dataset.accPlatform;
    renderAccounts();
  });
  $("accRoleFilters").addEventListener("change", (event) => {
    state.accRole = event.target.value;
    renderAccounts();
  });
  $("profileOnly").addEventListener("click", () => {
    state.profileOnly = !state.profileOnly;
    renderAccounts();
  });
}
