import {useRef, useState} from "react";
import {Button, Modal, SegmentedControl, Select} from "glisse";

const alarmItems = REMINDER_TIMES.map(([value,label])=>({value:String(value), label}));
const types = [{value:"all",label:"全部日程"},{value:"tickets",label:"仅票务"}];

export function CalendarDialog({events,filename,scope,kind,artists,artist,close}) {
  const single = events?.length === 1;
  const ev = single ? events[0] : null;
  const selected = ev || scope || artist;
  const count = events?.filter(canRemind).length;
  const [target, select] = useState(scope);
  const [filter, change] = useState(kind);
  const [minutes, setMinutes] = useState(artistReminderMinutes(selected) ?? reminderPreference());
  const [copyState, show] = useState("");
  const field = useRef(null);
  const scopes = [
    {value:"all",label:"全部艺人"},
    ...Object.entries(CAL_GROUPS).map(([label,value])=>({value,label:label + " · 全部"})),
    ...artists.map(a=>({value:a.id,label:a.name + (a.is_group ? " · 团体" : "")})),
  ];
  const url = scope && subscriptionURL(target, filter === "tickets", minutes);
  function persist() {
    if (artistReminderMinutes(target || selected) == null) rememberReminder(minutes);
  }
  function download() {
    if (count) persist();
    downloadICS(events, filename, count ? minutes : 0);
    close();
  }
  async function copy() {
    persist();
    try {
      await navigator.clipboard.writeText(url);
      show("done");
    } catch {
      show("manual");
      requestAnimationFrame(()=>field.current?.select());
    }
  }
  const hint = scope ? "公开日程会随日历应用刷新。" :
    !count ? (single && !icsTimed(ev) ? "时间待定，按全天日程导入。" : "仅导出日程。") :
    count < events.length ? `为其中 ${count} 条已定时的日程设置提醒。` : "导入后由日历应用提醒。";
  return <Modal open size="lg" className="calendar-dialog" onOpenChange={open=>{if(!open) close();}}
    title={scope ? "订阅日历" : single ? "加入日历" : "导出日程"}
    footer={scope ? <>
      <Button onClick={copy}>{copyState === "done" ? "已复制链接" : "复制链接"}</Button>
      <Button variant="filled" onClick={()=>{persist();location.href = url.replace(/^https?:/, "webcal:");}}>打开日历</Button>
    </> : <Button variant="filled" onClick={download}>下载日历文件</Button>}>
    <div className="calendar-body">
      {scope ? <>
        <label>订阅范围<Select name="scope" aria-label="订阅范围" items={scopes} value={target}
          onValueChange={id=>{select(id);setMinutes(artistReminderMinutes(id) ?? reminderPreference());show("");}}/></label>
        <label>日程类型<Select name="kind" aria-label="日程类型" items={types} value={filter}
          onValueChange={next=>{change(next);show("");}}/></label>
      </> : <div className="calendar-summary">
        <strong>{single ? eventTitle(ev) : events.length + " 条日程"}</strong>
        {single && <span>{[formatArtistLabel(ev,true), ev.saleReminder ? "开票" : eventCategory(ev),
          ev.event_date, ev.event_time].filter(Boolean).join(" · ")}</span>}
      </div>}
      {(scope || count > 0) && <div className="calendar-reminder">
        <span>提前提醒</span>
        <SegmentedControl aria-label="提前提醒" items={alarmItems} value={String(minutes)}
          style={{width:"100%","--lg-tab-width":"25cqw"}}
          onValueChange={v=>{setMinutes(Number(v));show("");}} />
      </div>}
      <p>{hint}</p>
      {copyState === "manual" && <label>长按复制<input type="url" value={url} ref={field} readOnly/></label>}
    </div>
  </Modal>;
}
