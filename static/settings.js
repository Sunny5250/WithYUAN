async function openSettingsModal() {
  if (state.isStatic) return;
  const button = document.getElementById("settingsBtn");
  if (button.disabled) return;
  button.disabled = true;
  try {
    const res = await fetch("/api/settings", { cache: "no-store" });
    if (!res.ok) throw new Error();
    const cfg = await res.json();
    const form = document.getElementById("settingsForm");
    const f = form.elements;
    form.reset();
    form.querySelectorAll("details").forEach((el) => { el.open = false; });
    form.querySelectorAll("[data-source]").forEach((el) => { el.checked = cfg.sources?.[el.name] !== false; });
    f.weibo_cookie.placeholder = cfg.has_weibo_cookie ? "已保存，填入新值可替换" : "选填";
    document.getElementById("clearCookieRow").hidden = !cfg.has_weibo_cookie;
    f.rsshub_urls.value = (cfg.rsshub_urls || []).join("\n");
    f.refresh_interval_minutes.value = cfg.refresh_interval_minutes || 15;
    f.xhs_max_pages.value = cfg.xhs_max_pages || 12;
    const artist = state.artistMap.get(state.artist) || state.artists.find((a) => a.group === state.group);
    if (artist) f.newAccArtist.value = artist.id;
    if (state.artistMap.get(f.newAccArtist.value)?.is_group) f.newAccRole.value = "团体官号";
    state.xhsStatus = cfg.xhs_browser_status || state.xhsStatus;

    const toggles = (name, checked) => state.artists.map((artist) => `
      <label class="artist-toggle-item">
        <input type="checkbox" name="${name}" value="${esc(artist.id)}" ${checked(artist) ? "checked" : ""} />
        <span>${esc(artist.name)}</span>
      </label>`).join("");
    document.getElementById("settingsArtistToggles").innerHTML = toggles("artist_enabled", (a) => a.enabled !== false);
    const chosen = new Set((cfg.xhs_selected_artists || []).map(followId));
    document.getElementById("xhsArtistToggles").innerHTML = toggles("xhs_selected_artists", (a) => chosen.has(a.id));
    document.getElementById("settingsError").hidden = true;
    delete form.dataset.dirty;
    updateSettingsControls(form);
    openModal("settingsModalBackdrop");
  } catch {
    showToast("设置加载失败，请重试");
  } finally {
    button.disabled = false;
  }
}

function updateSettingsControls(form) {
  const f = form.elements;
  const enabled = new Set(Array.from(form.querySelectorAll('[name="artist_enabled"]:checked'), (el) => el.value));
  document.getElementById("settingsArtistCount").textContent = `${enabled.size} / ${state.artists.length}`;
  const targets = form.querySelectorAll('[name="xhs_selected_artists"]');
  targets.forEach((el) => { el.disabled = !enabled.has(el.value); });
  const count = Array.from(targets).filter((el) => el.checked && !el.disabled).length;
  document.getElementById("xhsArtistCount").textContent = `${count} / ${enabled.size}`;
  f.weibo_cookie.disabled = f.clear_weibo_cookie.checked;

  const on = f.xhs_browser.checked;
  const { playwright_installed, logged_in } = state.xhsStatus;
  const busy = form.hasAttribute("aria-busy");
  document.getElementById("xhsSetupHint").hidden = !on || playwright_installed;
  document.getElementById("xhsOptions").hidden = !on;
  f.xhs_max_pages.disabled = !on;
  f.xhsLoginBtn.disabled = busy || !on || !playwright_installed;
  f.xhsLoginBtn.textContent = logged_in ? "重新登录" : "扫码登录";
  f.xhsSyncNowBtn.disabled = f.xhsLoginBtn.disabled || !logged_in || !enabled.size;
  f.xhsSyncNowBtn.textContent = form.dataset.dirty ? "保存并同步笔记" : "同步笔记";
  form.querySelector('[type="submit"]').disabled = busy;
}

function bindSettings() {
  const form = document.getElementById("settingsForm");
  const f = form.elements;
  const error = document.getElementById("settingsError");
  document.getElementById("settingsBtn").addEventListener("click", openSettingsModal);
  document.getElementById("settingsModalBackdrop").addEventListener("close", () => { f.weibo_cookie.value = ""; });
  f.settingsExportBtn.addEventListener("click", () => downloadICS(state.events, "WithYUAN-All-Schedule.ics"));
  f.newAccArtist.addEventListener("change", () => {
    if (["本人", "团体官号"].includes(f.newAccRole.value)) {
      f.newAccRole.value = state.artistMap.get(f.newAccArtist.value)?.is_group ? "团体官号" : "本人";
    }
  });
  form.addEventListener("input", () => {
    form.dataset.dirty = "true";
    error.hidden = true;
    updateSettingsControls(form);
  });
  form.addEventListener("invalid", (e) => {
    const details = e.target.closest("details");
    if (details) details.open = true;
  }, true);

  function report(message, field) {
    error.textContent = message;
    error.hidden = false;
    if (field) {
      field.closest("details").open = true;
      field.focus();
    }
    error.scrollIntoView({ block: "nearest" });
  }

  async function post(url, data) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!res.ok || (await res.json()).status !== "ok") throw new Error();
  }

  async function save(syncNotes) {
    if (form.hasAttribute("aria-busy") || !form.reportValidity()) return;
    const data = new FormData(form);
    const selected = data.getAll("xhs_selected_artists");
    if (f.xhs_browser.checked && data.has("artist_enabled") && !selected.length) {
      return report("请选择小红书同步成员，或关闭小红书", form.querySelector('[name="xhs_selected_artists"]:enabled'));
    }
    const rss = f.rsshub_urls.value.split("\n").map((s) => s.trim()).filter(Boolean);
    if (rss.some((url) => !safeUrl(url) || !URL.canParse(url))) {
      return report("请检查订阅链接，每行一个网址", f.rsshub_urls);
    }
    const accounts = [];
    const name = f.newAccName.value.trim();
    if (name || f.newAccUrl.value.trim()) {
      if (!name) return report("请填写账号名称", f.newAccName);
      if (!safeUrl(f.newAccUrl.value)) return report("请填写以 https:// 或 http:// 开头的主页链接", f.newAccUrl);
      const url = new URL(f.newAccUrl.value).href;
      const artist = state.artistMap.get(f.newAccArtist.value);
      if (artist.accounts?.some((acc) => acc.url === url)) return report("已添加这个主页", f.newAccUrl);
      const platform = f.newAccPlatform.value;
      accounts.push({
        artist_id: artist.id, platform, name, url, role: f.newAccRole.value,
        sync_mode: platform === "小红书" && url.includes("/user/profile/") ? "local_browser" : "direct_link",
        is_verified_profile: false,
      });
    }
    const enabled = {};
    for (const el of form.querySelectorAll('[name="artist_enabled"]')) {
      if (el.checked !== el.defaultChecked) enabled[el.value] = el.checked;
    }
    const settings = {
      sources: Object.fromEntries(Array.from(form.querySelectorAll("[data-source]"), (el) => [el.name, el.checked])),
      refresh_interval_minutes: f.refresh_interval_minutes.valueAsNumber,
      rsshub_urls: rss,
    };
    if (f.xhs_browser.checked) {
      settings.xhs_max_pages = f.xhs_max_pages.valueAsNumber;
      // The fetcher uses this order when a page limit truncates the selection.
      const changed = Array.from(form.querySelectorAll('[name="xhs_selected_artists"]'))
        .some((el) => el.checked !== el.defaultChecked);
      if (changed) settings.xhs_selected_artists = selected;
    }
    if (f.clear_weibo_cookie.checked) settings.weibo_cookie = "";
    else if (f.weibo_cookie.value.trim()) settings.weibo_cookie = f.weibo_cookie.value.trim();

    form.setAttribute("aria-busy", "true");
    updateSettingsControls(form);
    let message = "设置保存失败，请重试";
    try {
      if (!syncNotes || form.dataset.dirty) await post("/api/settings", settings);
      // Save the append-only account update last, so a settings retry cannot duplicate it.
      if (accounts.length || Object.keys(enabled).length) {
        message = "同步偏好已保存，成员和账号未保存，请重试";
        await post("/api/artists/config", { enabled_map: enabled, account_updates: accounts });
      }
    } catch {
      return report(message);
    } finally {
      form.removeAttribute("aria-busy");
      updateSettingsControls(form);
    }
    closeModal("settingsModalBackdrop");
    if (syncNotes) await triggerXhsSync();
    else await triggerRefresh();
  }

  f.xhsLoginBtn.addEventListener("click", async () => {
    form.setAttribute("aria-busy", "true");
    updateSettingsControls(form);
    try {
      await triggerXhsLogin();
    } finally {
      form.removeAttribute("aria-busy");
      updateSettingsControls(form);
    }
  });
  f.xhsSyncNowBtn.addEventListener("click", () => save(true));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    save(false);
  });
}
