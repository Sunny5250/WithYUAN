"""Keep a compact history of verified changes to public event records across Pages builds."""
from datetime import datetime, timedelta

TIME_FORMAT = "%Y-%m-%d %H:%M"
LABELS = {"新增", "改期", "时间确定", "取消", "延期", "补票", "二次开票", "开售", "票务变化", "地点变更"}


def _when(event):
    start = " ".join(filter(None, (event.get("event_date"), event.get("event_time"))))
    end = event.get("end_date")
    return f"{start} 至 {end}" if end and end > event["event_date"] else start


def _changes(before, event):
    status = event.get("sale_status") or ""
    old = (before or {}).get("sale_status") or ""
    explicit = {"已取消": "取消", "取消": "取消", "已延期": "延期", "延期": "延期",
                "已改期": "改期", "改期": "改期", "补票": "补票", "二次开票": "二次开票"}
    if status in explicit and status != old:
        yield explicit[status], _when(before) if before and explicit[status] == "改期" else old, status
        if explicit[status] in ("取消", "延期"):
            return
    if not before:
        if status not in explicit:
            yield "新增", "", _when(event)
        return
    if _when(before) != _when(event):
        if before.get("event_date") == event.get("event_date") and not before.get("event_time") and event.get("event_time"):
            yield "时间确定", _when(before), _when(event)
        elif status != "已改期" and status != "改期":
            yield "改期", _when(before), _when(event)
    if event.get("venue") and before.get("venue") and event["venue"] != before["venue"]:
        yield "地点变更", before["venue"], event["venue"]
    if status and status != old and status not in explicit:
        label = "票务变化"
        if status == "售票中":
            label = "补票" if old in ("售罄", "缺货登记", "已售罄") else "开售"
        yield label, old, status


def update_history(remote, events, stamp):
    """Do not infer a cancellation from a post leaving the rolling export."""
    if not remote or not remote.get("events"):
        return []
    cutoff = (datetime.strptime(stamp, TIME_FORMAT) - timedelta(days=14)).strftime(TIME_FORMAT)
    old = {ev["uid"]: ev for ev in remote["events"] if ev.get("uid")}
    current = {ev["uid"]: ev for ev in events if ev.get("uid") and not ev.get("is_manual")}
    rows = []
    for uid, event in current.items():
        if max(event.get("end_date") or "", event.get("event_date") or "") < stamp[:10]:
            continue
        for kind, previous, value in _changes(old.get(uid), event):
            rows.append(dict(uid=uid, kind=kind, previous=previous, value=value, stamp=stamp))
    for change in remote.get("changes") or []:
        if (isinstance(change, dict) and change.get("uid") in current and change.get("kind") in LABELS
                and cutoff <= str(change.get("stamp")) <= stamp):
            rows.append({k: str(change.get(k, ""))[:120] for k in ("uid", "kind", "previous", "value", "stamp")})
    return rows[:180]
