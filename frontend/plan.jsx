import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Button, Dialog, Glass, Input, Modal, SegmentedControl, Select } from "glisse";
import {
  PLAN_KEY, STATUSES, readPlans, writePlan, validDate, byDate, daysUntil, splitArtists,
  isUpcoming, conflictsFor, reconcile, summarize, shareData, venueMap,
} from "./plan-utils.mjs";

function Glyph({ name }) {
  const d = {
    add: "M5 12h14M12 5v14",
    save: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    share: "M12 3v12M7 8l5-5 5 5M7 10H4v11h16V10h-3",
    pin: "M19 10c0 4-7 11-7 11S5 14 5 10a7 7 0 0 1 14 0m-4 0a3 3 0 1 0-6 0 3 3 0 1 0 6 0",
    arrow: "M6 18 18 6M6 6h12v12",
  }[name];
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d}/></svg>;
}

function eventKeys(ev) {
  return [savedKey(ev), ev.calendar_uid, ...(ev.related || []).map(savedKey)].filter(Boolean);
}

function performance(ev, events) {
  if (eventCategory(ev) !== "开票") return ev;
  return ticketPerformance(ev, events) || ev;
}

function findLinkedPlan(plans, selected, show) {
  const keys = new Set([...eventKeys(show), ...eventKeys(selected)]);
  return plans.find(row => keys.has(row.uid));
}

export function hasPlan(state, ev) {
  try {
    return !!findLinkedPlan(readPlans(localStorage), ev, performance(ev, state.events));
  } catch {
    return false;
  }
}

function snapshot(ev, state) {
  const saleOnly = eventCategory(ev) === "开票";
  const artistNames = artistIds(ev).map(id => state.artistMap.get(id)?.name).filter(Boolean);
  if (!artistNames.length && ev.artist_name) artistNames.push(ev.artist_name);
  return {
    uid: savedKey(ev), title: eventTitle(ev), artistNames, city: ev.city || "",
    venue: saleOnly || /^(猫眼|大麦|大麦 App|票星球)$/.test(ev.venue) ? "" : ev.venue || "",
    date: saleOnly ? "" : ev.event_date, time: saleOnly ? "" : ev.event_time || "",
    saleStatus: ev.sale_status || "", saleOnly,
  };
}

function getPlans(state) {
  const events = new Map();
  for (const ev of state.events) {
    for (const key of eventKeys(ev)) events.set(key, ev);
  }
  const plans = readPlans(localStorage).map(p => {
    const ev = events.get(p.uid);
    return ev ? reconcile(p, snapshot(ev, state)) : p;
  }).sort(byDate);
  return { plans, events };
}

function updatePlans(plan, remove) {
  writePlan(localStorage, plan, remove);
  const attendedYear = !remove && plan.status === "已参加" ? plan.date.slice(0, 4) : null;
  window.dispatchEvent(new CustomEvent("withyuan:plans", { detail: { attendedYear } }));
}

const storageError = "无法保存，请检查浏览器存储空间或权限。";
const storageReadError = "暂时无法读取本机追演记录，请检查浏览器存储权限。";

// One persistent React root lets the editor open from the native event drawer
// or the plan list. On close the native dialog restores the original focus.
let editorRoot;
function editPlan(state, selected, existing, historyYear) {
  let plans;
  try {
    plans = getPlans(state).plans;
  } catch {
    showToast(storageReadError);
    return;
  }
  const ev = selected ? performance(selected, state.events) : null;
  const live = ev ? snapshot(ev, state) : null;
  const record = existing || (ev && findLinkedPlan(plans, selected, ev));
  const today = todayISO();
  const initial = record || {
    uid: live?.uid || "plan-" + (crypto.randomUUID?.() || crypto.getRandomValues(new Uint32Array(4)).join("-")),
    title: "", artistNames: [], city: "", venue: "",
    date: historyYear && historyYear !== today.slice(0,4) ? historyYear + "-01-01" : today, time: "",
    ...live, status: historyYear && historyYear <= today.slice(0, 4) || live?.date && live.date < today ? "已参加" : "想去",
  };
  if (!editorRoot) {
    const host = document.createElement("div");
    document.body.append(host);
    editorRoot = createRoot(host);
  }
  editorRoot.render(<PlanEditor key={Date.now()} initial={initial} live={live} plans={plans}
    today={today} isEdit={!!record} />);
}

export function openPlanEditor(state, ev) {
  editPlan(state, ev);
}

function PlanEditor({ initial, live, plans, today, isEdit }) {
  const dialog = useRef(null);
  const [open, setOpen] = useState(true);
  const [confirm, setConfirm] = useState(false);
  const [issue, setIssue] = useState("");
  const [form, setForm] = useState({ ...initial, performers: initial.artistNames.join("、") });
  const update = key => value => {
    setIssue("");
    setForm(prev => ({ ...prev, [key]: value }));
  };
  const conflicts = conflictsFor(form, plans, today);
  const input = (key, title, attributes = {}) => <label>
    <span>{title}</span>
    <Input aria-label={title} name={key} value={form[key] || ""} onValueChange={update(key)}
      autoComplete="off" maxLength={80} {...attributes} />
  </label>;
  const close = (plan, remove = false) => {
    try {
      updatePlans(plan, remove);
    } catch {
      setConfirm(false);
      setIssue(storageError);
      return;
    }
    // A toast shown inside this dialog would vanish with its closing animation.
    dialog.current.addEventListener("close", () => {
      showToast(remove ? "追演记录已删除" : isEdit ? "追演记录已更新" : "已加入追演计划");
    }, { once: true });
    setOpen(false);
  };
  const submit = e => {
    e.preventDefault();
    if (!form.title.trim()) return setIssue("填写演出名称");
    if (!validDate(form.date)) return setIssue("选择演出日期");
    if (form.status === "已参加" && form.date > today) return setIssue("演出还未开始，可先标记为想去或已购票。");
    const price = (form.price || "").trim();
    if (price && !/^\d{1,8}(\.\d{1,2})?$/.test(price)) return setIssue("票价请填写金额，最多两位小数。");
    const row = {
      uid: initial.uid, title: form.title.trim(), artistNames: splitArtists(form.performers),
      date: form.date, time: form.time || "", city: (form.city || "").trim(), venue: (form.venue || "").trim(),
      status: form.status, seat: (form.seat || "").trim(), price, note: (form.note || "").trim(),
      saleStatus: initial.saleStatus || "", linked: !!live || initial.linked,
    };
    row.overrides = live ? ["date", "time", "city", "venue", "title", "artistNames"]
      .filter(k => JSON.stringify(row[k]) !== JSON.stringify(live[k])) : initial.overrides || [];
    close(row);
  };

  return <>
    <Modal ref={dialog} className="wy-plan-editor" open={open} onOpenChange={setOpen}
      title={isEdit ? "编辑追演记录" : "加入追演计划"} size="lg"
      footer={<>
        {isEdit && <Button destructive onClick={() => setConfirm(true)}>删除</Button>}
        <Button onClick={() => setOpen(false)}>取消</Button>
        <Button form="wy-plan-form" type="submit" variant="filled">保存</Button>
      </>}>
      <form id="wy-plan-form" onSubmit={submit} className="wy-plan-fields" autoComplete="off">
        <SegmentedControl aria-label="追演状态" items={STATUSES.map(value => ({ value, label: value }))}
          value={form.status} onValueChange={update("status")} />
        {input("title", "演出名称", { placeholder: "演唱会、音乐节、音乐剧…", required: true, maxLength: 200 })}
        {input("performers", "艺人", { placeholder: "多位艺人用顿号分隔" })}
        {live?.saleOnly && <small>这条公告是开票提醒，请填写实际演出日期。</small>}
        <div className="wy-plan-pair">
          <label><span>演出日期</span>
            <input type="date" name="date" aria-label="演出日期" value={form.date} required
              onChange={e => update("date")(e.target.value)} /></label>
          <label><span>开演时间</span>
            <input type="time" name="time" aria-label="开演时间" value={form.time}
              onChange={e => update("time")(e.target.value)} /></label>
        </div>
        {conflicts.length > 0 && <small className="wy-plan-conflict">
          同日还有 {conflicts.map(c => c.title).join("、")}
        </small>}
        <div className="wy-plan-pair">{input("city", "城市")}{input("venue", "场馆")}</div>
        <div className="wy-plan-pair">
          {input("seat", "座位", { placeholder: "区域、排、座" })}
          {input("price", "票价（元）", { inputMode: "decimal", maxLength: 11, placeholder: "实付金额" })}
        </div>
        <label><span>备注</span>
          <textarea value={form.note || ""} name="note" rows={2} maxLength={800}
            onChange={e => update("note")(e.target.value)} placeholder="交通、集合地点…" /></label>
        <small>记录仅保存在当前浏览器。</small>
        {issue && <p role="alert">{issue}</p>}
      </form>
    </Modal>
    <Dialog open={confirm} onOpenChange={setConfirm} title="删除这条追演记录？"
      description={initial.title}
      actions={<><Button onClick={() => setConfirm(false)}>取消</Button>
      <Button destructive onClick={() => { setConfirm(false); close(initial, true); }}>删除</Button></>} />
  </>;
}
function showDate(row) {
  return [row.date, getWeekday(row.date), row.time].filter(Boolean).join(" ");
}

function placeName(row) {
  return row.city && row.venue?.startsWith(row.city) ? row.venue :
    [row.city, row.venue].filter(Boolean).join(" · ");
}

function headingTime(row, today) {
  const days = daysUntil(row.date, today);
  return days ? "还有 " + days + " 天" : "就是今天";
}

function NextShow({ next, today, count }) {
  return <div className="wy-plan-hero">
    <img className="wy-plan-stage" data-glisse-backdrop="" alt="" src="./stage.svg" />
    <img className="wy-plan-bird" alt="" src="./logo-daidai.svg" />
    <div className="wy-plan-intro">
      <b>{next ? "下次见面  ·  " + next.status : "我的现场"}</b>
      <h2>{next ? next.title : "下一场，想和谁见面？"}</h2>
      <p>{next ? [showDate(next), placeName(next)].filter(Boolean).join(" · ") : "选一场演出，记下日期、座位和出发计划。"}</p>
    </div>
    {next ? <Glass className="wy-plan-count" variant="regular" tint="rgba(38,74,124,.58)">
      <b>{headingTime(next, today)}</b>
      <span>{count} 场待出发</span>
    </Glass> : <a href="#tickets" className="wy-plan-browse">
      <Glass variant="regular" tint="rgba(38,74,124,.58)">去选演出 <Glyph name="arrow" /></Glass>
    </a>}
  </div>;
}

function PlanItem({ state, row, ev, conflicts, today }) {
  const location = venueMap(row);
  const place = placeName(row);
  const status = row.status !== "已参加" && /延期|取消|停办/.test(row.saleStatus) ? row.saleStatus : row.status;
  const when = [row.date.slice(0, 4) !== today.slice(0, 4) && row.date.slice(0, 4),
    getWeekday(row.date), row.time].filter(Boolean).join(" ");
  const summary = [row.artistNames.join("、"), place].filter(Boolean).join(" · ");
  return <article className="wy-plan-row">
    <time dateTime={row.date}>{row.date.slice(5).replace("-", ".")}</time>
    <div className="wy-plan-text">
      <div className="wy-plan-tags">
        <small>{when}</small><span>{status}</span>
        {ev?.verification === "待确认" && <small>待确认</small>}
      </div>
      <h3>{row.title}</h3>
      {summary && <p>{summary}</p>}
      {conflicts.length > 0 && <p className="wy-plan-conflict">同日还有 {conflicts.map(c => c.title).join("、")}</p>}
      {(row.seat || row.note || row.price) && <details className="wy-plan-notes">
        <summary>查看票夹</summary>
        {(row.seat || row.price) && <p>{[row.seat, row.price && "¥" + row.price].filter(Boolean).join(" · ")}</p>}
        {row.note && <p>{row.note}</p>}
      </details>}
      <div className="wy-plan-links">
        {location && <a href={location} target="_blank" rel="noopener noreferrer"><Glyph name="pin" />高德地图</a>}
        {ev && <button type="button" onClick={() => openEventDrawer(String(ev.id))}>日程详情</button>}
      </div>
    </div>
    <Button aria-label={"编辑 " + row.title} onClick={() => editPlan(state, ev, row)}>编辑</Button>
  </article>;
}

function Listing({ rows, state, plans, events, today }) {
  return <div className="wy-plan-panel">
    {rows.map(row => <PlanItem key={row.uid} state={state} row={row} ev={events.get(row.uid)}
      today={today} conflicts={conflictsFor(row, plans, today)} />)}
  </div>;
}

function linkedTickets(state, plans, today) {
  const uids = new Set(plans.map(row => row.uid));
  const watch = state.events.filter(ev => isSaved(ev) || eventKeys(ev).some(id => uids.has(id)));
  if (!watch.length) return [];
  const links = new Set(watch);
  for (const event of state.events) {
    if (eventCategory(event) !== "开票") continue;
    const paired = ticketPerformance(event, state.events);
    if (paired && links.has(paired)) links.add(event);
    if (paired && links.has(event)) links.add(paired);
  }
  return [...links].filter(ev =>
    eventEnd(ev) >= today && (isTicket(ev) || eventCategory(ev) === "演出" || ev.changes?.length))
    .sort((a, b) => (b.changes?.[0]?.stamp || "").localeCompare(a.changes?.[0]?.stamp || "") || compareEvents(a, b));
}

function WatchList({ state, plans, today }) {
  const entries = linkedTickets(state, plans, today);
  return <section className="wy-plan-section">
    <div className="wy-plan-title">
      <h2>票务追踪</h2><a href="#tickets">票务中心<Glyph name="arrow" /></a>
    </div>
    <div className="wy-plan-panel">
      {entries.length === 0 && <p className="wy-plan-blank">收藏演出或加入计划后，可在这里查看开票、补票和改期消息。</p>}
      {entries.map(ev => {
        const sale = ticketWhen(ev);
        const last = ev.changes?.filter(c => c.kind !== "新增").slice(0, 2) || [];
        return <button type="button" key={ev.uid || ev.id} className="wy-watch-row"
          onClick={() => openEventDrawer(String(ev.id))}>
          <small>{[formatArtistLabel(ev), sale || shortDate(ev.event_date) + " 演出"].filter(Boolean).join(" · ")}</small>
          <b>{ticketTitle(ev)}</b>
          {ev.sale_status && <span>{ticketLabel(ev)}</span>}
          {last.map(c => <p key={c.kind + c.stamp}>{c.stamp.slice(5, 10)} · {c.kind} {changeText(c)}</p>)}
        </button>;
      })}
    </div>
  </section>;
}

function Suggestions({ state, today, plans }) {
  const active = new Set(plans.map(r => r.uid));
  const priority = ev => Number(isSaved(ev)) * 2 + Number(itemArtists(ev).some(id => state.starred.has(id)));
  const rows = state.events.filter(ev => eventCategory(ev) === "演出" && ev.event_date >= today &&
    ev.city !== "线上" && (ev.is_manual || ev.ticket_url || ev.verification === "官宣") &&
    !/取消|延期|停办/.test(ev.sale_status) && !eventKeys(ev).some(k => active.has(k)))
    .sort((a, b) => priority(b) - priority(a) || compareEvents(a, b)).slice(0, 4);
  if (!rows.length) return null;
  return <section className="wy-plan-section">
    <div className="wy-plan-title"><h2>近期演出</h2><a href="#schedule">全部日程<Glyph name="arrow"/></a></div>
    <div className="wy-plan-panel">
      {rows.map(ev => <div key={ev.uid || ev.id} className="wy-plan-row">
        <time dateTime={ev.event_date}>{shortDate(ev.event_date)}</time>
        <button type="button" className="wy-plan-text" onClick={() => openEventDrawer(String(ev.id))}>
          <small>{[ev.city, formatArtistLabel(ev), ev.verification === "待确认" && "待确认"].filter(Boolean).join(" · ")}</small>
          <b>{eventTitle(ev)}</b>
        </button>
        <Button aria-label={"加入计划 " + eventTitle(ev)} onClick={() => openPlanEditor(state, ev)}>加入计划</Button>
      </div>)}
    </div>
  </section>;
}

function Itinerary({ state, plans, events, today, upcoming }) {
  const [status, filter] = useState("全部");
  const sorted = [...upcoming, ...plans.filter(r => !isUpcoming(r, today)).reverse()];
  const visible = sorted.filter(r => status === "全部" || r.status === status);
  const year = today.slice(0,4);
  const { attended, cities } = summarize(plans, year, today);
  return <>
    <NextShow next={upcoming[0]} today={today} count={upcoming.length} />
    <div className="wy-plan-layout">
      <div className="wy-plan-column">
        {plans.length > 0 && <section className="wy-plan-section">
          <div className="wy-plan-title">
            <h2>我的行程<span className="count">{visible.length}</span></h2>
            <SegmentedControl aria-label="筛选追演状态" items={["全部", ...STATUSES].map(value => ({ value, label: value }))}
              value={status} onValueChange={filter}/>
          </div>
          {visible.length ? <Listing {...{ rows:visible, state, plans, events, today }}/> :
            <p className="wy-plan-blank">暂无“{status}”的演出</p>}
        </section>}
        <Suggestions {...{state, today, plans}} />
      </div>
      <div className="wy-plan-column">
        <WatchList {...{state, plans, today}} />
        <section className="wy-plan-section">
          <div className="wy-plan-title"><h2>{year} 追演足迹</h2><a href="#year">年度回顾<Glyph name="arrow" /></a></div>
          <div className="wy-plan-panel wy-plan-mini">
            <p>已参加 <strong>{attended.length}</strong> 场，去过 <strong>{cities.length}</strong> 座城市</p>
            <Button onClick={() => editPlan(state, null, null, year)}>补记演出</Button>
          </div>
        </section>
      </div>
    </div>
  </>;
}
// An original 4:5 concert poster drawn locally. No remote media, public URLs or
// private itinerary fields are required to render or export it.
function paintPoster(canvas, data) {
  const g = canvas.getContext("2d");
  const { year, shows, cities, artists, months } = data;
  const sky = g.createLinearGradient(0, 0, 960, 1200);
  sky.addColorStop(0, "#102844");
  sky.addColorStop(.55, "#214f81");
  sky.addColorStop(1, "#102541");
  g.fillStyle = sky;
  g.fillRect(0, 0, 960, 1200);
  const gold = "#ffdc74";
  const white = "#fbfcff";
  const blue = "#ccdcf0";
  const line = (x, y, x2, y2, color, width) => {
    g.beginPath(); g.moveTo(x, y); g.lineTo(x2, y2);
    g.strokeStyle = color; g.lineWidth = width; g.stroke();
  };
  const label = (text, x, y, size, color = white, weight = 500) => {
    g.fillStyle = color;
    g.font = weight + " " + size + 'px -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif';
    g.fillText(String(text), x, y);
  };
  for (let i = 0; i < 15; i++) {
    g.beginPath();
    g.ellipse(840, 220, 275 + i * 16, 127 + i * 10, -.6, 0, Math.PI * 2);
    g.strokeStyle = "rgba(202,226,255,.21)";
    g.lineWidth = 1.5;
    g.stroke();
  }
  for (const [x, y, size] of [[530, 154, 14], [737, 227, 38], [874, 118, 12], [849, 354, 19], [613, 317, 8]]) {
    g.fillStyle = gold; g.beginPath(); g.moveTo(x, y - size);
    for (const [dx, dy] of [[.75,0],[0,1],[-.75,0],[0,-1]]) g.quadraticCurveTo(x, y, x + dx * size, y + dy * size);
    g.fill();
  }
  label("WithYUAN", 70, 96, 38, gold, 700);
  label(year, 56, 285, 164, white, 700);
  label("我的追演足迹", 70, 380, 64, white, 600);
  line(70, 456, 890, 456, "#9fb9dc", 2);
  for (const [i, value] of [shows, cities, artists].entries()) {
    const x = 70 + i * 285;
    label(value, x, 604, 105, gold, 700);
    label(["场演出", "座城市", "位艺人 / 组合"][i], x + 2, 669, 34, white);
  }
  label("每月现场", 70, 805, 28, blue);
  const peak = Math.max(1, ...months);
  g.textAlign = "center";
  for (const [i, n] of months.entries()) {
    const x = 99 + i * 69.5;
    const height = n ? 14 + 126 * n / peak : 7;
    line(x, 1014, x, 1014 - height, n ? gold : "#7291b6", 33);
    if (n) label(n, x, 997 - height, 25);
    label(i + 1, x, 1060, 26, blue);
  }
  g.textAlign = "start";
  line(70, 1105, 890, 1105, "#9fb9dc", 2);
  label("下次见，现场见。", 70, 1167, 30, blue);
}

function SharePoster({ summary, year }) {
  const canvas = useRef(null);
  const [image, setImage] = useState(null);
  const [error, setError] = useState("");
  const data = shareData(summary, year);
  const payload = JSON.stringify(data);
  useEffect(() => {
    let active = true;
    let url;
    setImage(null);
    setError("");
    const node = canvas.current;
    paintPoster(node, JSON.parse(payload));
    node.toBlob(blob => {
      if (!active) return;
      if (!blob) return setError("生成图片失败，请重试。");
      url = URL.createObjectURL(blob);
      const name = "WithYUAN-" + year + ".png";
      const file = new File([blob], name, {type: "image/png"});
      setImage({ url, name, file });
    }, "image/png");
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [payload, year]);
  function save() {
    const a = document.createElement("a");
    a.href = image.url;
    a.download = image.name;
    a.click();
  }
  async function share() {
    try {
      await navigator.share({files: [image.file], title: year + " 我的追演足迹"});
    } catch (e) {
      if (e.name !== "AbortError") setError("无法直接分享，可先保存图片。");
    }
  }
  return <div className="wy-plan-poster">
    <canvas ref={canvas} width={960} height={1200} role="img" aria-label={
      year + " 年参加 " + data.shows + " 场演出，去过 " + data.cities + " 座城市，见到 " + data.artists + " 位艺人或组合"
    } />
    <div className="wy-poster-tools">
      <Button icon={<Glyph name="save"/>} variant="filled" disabled={!image} onClick={save}>保存回顾卡</Button>
      {image && navigator.share && navigator.canShare?.({ files: [image.file] }) &&
        <Button icon={<Glyph name="share"/>} onClick={share}>分享</Button>}
    </div>
    {error && <p role="alert">{error}</p>}
  </div>;
}

function AnnualCalendar({ summary, records, year, month, select }) {
  const pending = new Set(summary.upcoming.map(row => row.date));
  return <div className="wy-year-months">
    {Array.from({length:12}, (_, i) => {
      const prefix = year + "-" + String(i + 1).padStart(2,"0") + "-";
      const first = (new Date(prefix + "01T12:00:00").getDay() + 6) % 7;
      const length = new Date(Number(year), i + 1, 0).getDate();
      const count = records.filter(p => p.date.startsWith(prefix)).length;
      return <button key={prefix} className="wy-year-month" type="button" aria-pressed={month === i + 1}
        aria-label={i + 1 + " 月，" + count + " 场"} onClick={() => select(month === i + 1 ? 0 : i + 1)}>
        <b>{i + 1} 月{count > 0 && <span>{count} 场</span>}</b>
        <span className="wy-year-days" aria-hidden="true">
          {[..."一二三四五六日"].map(day => <small key={day}>{day}</small>)}
          {Array.from({ length }, (_, j) => {
            const date = prefix + String(j + 1).padStart(2, "0");
            const mark = summary.days.has(date) ? "attended" : pending.has(date) ? "upcoming" : "";
            return <span key={date} title={date} className={mark}
              style={j ? undefined : {gridColumnStart:first + 1}}>{j + 1}</span>;
          })}
        </span>
      </button>;
    })}
  </div>;
}

function YearReview({ state, plans, events, today, upcoming, year, pickYear }) {
  const [month, pickMonth] = useState(0);
  const poster = useRef(null);
  const listing = useRef(null);
  const years = [...new Set([year, today.slice(0, 4), ...plans.map(p => p.date.slice(0, 4))])].sort().reverse();
  const summary = summarize(plans, year, today);
  const records = [...summary.upcoming, ...summary.attended.slice().reverse()];
  const shown = records.filter(p => !month || Number(p.date.slice(5,7)) === month);
  const changeYear = value => { pickYear(value); pickMonth(0); };
  const select = value => {
    pickMonth(value);
    if (value && listing.current.getBoundingClientRect().top > window.innerHeight - 160) {
      listing.current.scrollIntoView();
    }
  };
  useEffect(() => {
    const onSave = e => {
      if (e.detail?.attendedYear) changeYear(e.detail.attendedYear);
    };
    window.addEventListener("withyuan:plans", onSave);
    return () => window.removeEventListener("withyuan:plans", onSave);
  }, []);
  return <div className="wy-plan-layout wy-plan-annual">
    <div className="wy-plan-column">
      <section className="wy-plan-section">
        <div className="wy-plan-title"><h2>年度追星日历</h2>
          <Select aria-label="回顾年份" value={year} onValueChange={changeYear}
            items={years.map(value => ({ value, label:value + " 年" }))}/>
        </div>
        <Glass className="wy-year-overview" variant="regular">
          <div><b>{summary.attended.length}</b> 场已参加</div>
          <div><b>{summary.cities.length}</b> 座城市</div>
          <div><b>{summary.artists.length}</b> 艺人 / 组合</div>
        </Glass>
        <div className="wy-year-key">
          <span>已参加</span><span>待出发 {summary.upcoming.length} 场</span>
          <button type="button" onClick={() => poster.current?.scrollIntoView()}>查看回顾卡 ↓</button>
        </div>
        <AnnualCalendar {...{summary, records, year, month, select}} />
      </section>
      <section className="wy-plan-section" ref={listing}>
        <div className="wy-plan-title">
          <h2>{month ? month + " 月现场" : "全年现场"}<span className="count">{shown.length}</span></h2>
          {month > 0 && <Button onClick={() => pickMonth(0)}>全年</Button>}
        </div>
        {shown.length ? <Listing {...{ rows:shown, state, plans, events, today }}/> :
          <p className="wy-plan-blank">{month ? "这个月还没有演出记录。" : "还没有演出记录，补记一场吧。"}</p>}
        {summary.cities.length > 0 && <p className="wy-year-line"><b>去过</b> {summary.cities.join(" · ")}</p>}
        {summary.artists.length > 0 && <p className="wy-year-line"><b>见过</b> {summary.artists.join(" · ")}</p>}
      </section>
    </div>
    <div className="wy-plan-column">
      <section className="wy-plan-section" ref={poster}>
        <div className="wy-plan-title"><h2>年度回顾卡</h2></div>
        <SharePoster {...{summary, year}} />
      </section>
      {upcoming.length > 0 && <a className="wy-year-next" href="#plan">
        <b>下次见面 · {headingTime(upcoming[0], today)}</b>
        {upcoming[0].title}
      </a>}
    </div>
  </div>;
}

export function Plan({ state, mode }) {
  const [, setVersion] = useState(0);
  const annual = mode === "year";
  const [year, pickYear] = useState(todayISO().slice(0, 4));
  useEffect(() => {
    const refresh = e => {
      if (e.type !== "storage" || e.key === PLAN_KEY) setVersion(n => n + 1);
    };
    window.addEventListener("storage", refresh);
    window.addEventListener("withyuan:plans", refresh);
    window.addEventListener("withyuan:bookmarks", refresh);
    return () => {
      window.removeEventListener("storage", refresh);
      window.removeEventListener("withyuan:plans", refresh);
      window.removeEventListener("withyuan:bookmarks", refresh);
    };
  }, []);
  const today = todayISO();
  let data;
  try {
    data = getPlans(state);
  } catch {
    return <p className="wy-plan-blank" role="alert">{storageReadError}</p>;
  }
  const props = { ...data, state, today, upcoming:data.plans.filter(p => isUpcoming(p, today)) };
  return <div className="wy-plans" data-plan-mode={mode}>
    <header className="wy-plan-heading">
      <h1>{annual ? "年度回顾" : "我的追演计划"}</h1>
      <SegmentedControl aria-label="追演页面" items={[{value:"plan",label:"追演计划"},{value:"year",label:"年度回顾"}]}
        value={annual ? "year" : "plan"} onValueChange={value => { location.hash = value; }} />
      <Button variant="filled" icon={<Glyph name="add"/>}
        onClick={() => editPlan(state, null, null, annual ? year : null)}>
        {annual && year <= today.slice(0,4) ? "补记演出" : "新增演出"}
      </Button>
    </header>
    {annual ? <YearReview {...props} year={year} pickYear={pickYear}/> : <Itinerary {...props}/>}
  </div>;
}
