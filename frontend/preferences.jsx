import React, { useState } from "react";
import { Button, Checkbox, Modal, Select, Switch } from "glisse";

const alarms = [
  { value: "default", label: "跟随日历设置" },
  { value: "10", label: "提前 10 分钟" },
  { value: "60", label: "提前 1 小时" },
  { value: "1440", label: "提前 1 天" },
  { value: "0", label: "不提醒" },
];

export function Preferences({ state, artist, onClose }) {
  const topics = artistTopics(artist.id);
  const keys = topics.map(t => t.value);
  const previous = artistPreferences(artist.id);
  const [selected, setSelected] = useState(previous.topics || keys);
  const [alarm, setAlarm] = useState(String(previous.minutes ?? "default"));
  const following = state.starred.has(artist.id);

  function save() {
    if (!saveArtistPreferences(artist.id, selected, alarm === "default" ? null : Number(alarm))) return;
    if (!following) {
      const starred = new Set(state.starred).add(artist.id);
      if (!saveList(STARRED_KEY, starred)) return;
      state.starred = starred;
    }
    onClose();
    requestAnimationFrame(() => showToast(following ? "偏好已保存" : "已关注 " + artist.name));
  }

  return <Modal open title={artist.name + " · 关注偏好"} size="lg" onOpenChange={open => { if (!open) onClose(); }}
    footer={<>
      <Button onClick={onClose}>取消</Button>
      <Button variant="filled" disabled={!selected.length} onClick={save}>{following ? "保存" : "关注并保存"}</Button>
    </>}>
    <div className="interest-form">
      <div className="interest-all">
        <div><strong>全部动态</strong><p>用于首页和「只看关注」</p></div>
        <Switch aria-label="全部动态" checked={selected.length === topics.length}
          onCheckedChange={all => setSelected(all ? keys : [])} />
      </div>
      <div className="interest-choices" role="group" aria-label="关注内容">
        {topics.map(({ value, label }) =>
          <label key={value}>
            <Checkbox checked={selected.includes(value)}
              onCheckedChange={checked => setSelected(prev => checked ? [...prev, value] : prev.filter(v => v !== value))}/>
            {label}
          </label>)}
      </div>
      {!selected.length && <p role="status">请至少选择一项内容</p>}
      <div className="interest-alarm">
        <strong>日历提醒</strong>
        <Select aria-label="日历提醒" value={alarm} items={alarms} onValueChange={setAlarm} />
      </div>
      <p>下次添加日程或订阅这位艺人时生效。</p>
    </div>
  </Modal>;
}
