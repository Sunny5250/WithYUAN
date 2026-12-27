"""Keep a compact history of verified changes to public event records across Pages builds."""
import re
from datetime import datetime, timedelta

TIME_FORMAT = "%Y-%m-%d %H:%M"
LABELS = {"新增", "改期", "时间确定", "取消", "延期", "补票", "二次开票", "开售", "票务变化", "余票变化", "地点变更"}
UNAVAILABLE = {"售罄", "缺货登记", "已售罄"}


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
        if before and explicit[status] == "改期" and _when(before) != _when(event):
            yield "改期", _when(before), _when(event)
        else:
            yield explicit[status], old, status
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
            label = "补票" if old in UNAVAILABLE else "开售"
        elif status in UNAVAILABLE and old == "售票中":
            label = "余票变化"
        yield label, old, status


def _announced_show(drop, events):
    """A separate, dated restock announcement may concern an already saved show."""
    if drop.get("category") != "开票" or drop.get("verification") != "官宣":
        return None
    if not drop.get("city") or drop["city"] == "线上":
        return None
    artists = set(drop.get("artists") or [drop.get("artist_id")]) - {None, ""}
    text = (drop.get("title") or "") + " " + (drop.get("description") or "")
    titles = set(re.findall(r"[《「“]([^》」”]{2,28})[》」”]", text))
    if not titles:
        return None
    matches = []
    for show in events:
        if (show.get("category") != "演出" or show.get("city") != drop["city"]
                or show.get("event_date", "") < drop["event_date"]
                or show.get("sale_status") in ("已取消", "已延期")
                or not artists.intersection(show.get("artists") or [show.get("artist_id")])):
            continue
        if any(title in (show.get("title") or "") for title in titles):
            matches.append(show["uid"])
    return matches[0] if len(matches) == 1 else None


def update_history(remote, events, stamp):
    """Do not infer a cancellation from a post leaving the rolling export."""
    if not remote or not remote.get("events"):
        return []
    from parser import repair_event_details

    cutoff = (datetime.strptime(stamp, TIME_FORMAT) - timedelta(days=14)).strftime(TIME_FORMAT)
    # Normalize the previous export with the same rules. Correcting a legacy
    # parser mistake is not evidence that a performer changed a date.
    old = {ev["uid"]: dict(ev) for ev in remote["events"] if isinstance(ev, dict) and ev.get("uid")}
    corrected = set()
    for uid, entry in old.items():
        fields = _when(entry), entry.get("sale_status")
        repair_event_details(entry)
        if fields != (_when(entry), entry.get("sale_status")):
            corrected.add(uid)
    current = {ev["uid"]: ev for ev in events if ev.get("uid") and not ev.get("is_manual")}
    seen_shows = {e["occurrence_key"] for e in current.values() if e.get("occurrence_key") and e["uid"] in old}
    rows = []
    for uid, event in current.items():
        if max(event.get("end_date") or "", event.get("event_date") or "") < stamp[:10]:
            continue
        for kind, previous, value in _changes(old.get(uid), event):
            if kind == "新增" and event.get("occurrence_key"):
                if event["occurrence_key"] in seen_shows or uid != event["occurrence_key"]:
                    continue
            rows.append(dict(uid=uid, kind=kind, previous=previous, value=value, stamp=stamp))
            if kind in ("补票", "二次开票"):
                show_uid = _announced_show(event, current.values())
                if show_uid:
                    rows.append(dict(uid=show_uid, kind=kind, previous="", value=_when(event),
                                     stamp=stamp, source_uid=uid))
    for change in remote.get("changes") or []:
        if (isinstance(change, dict) and change.get("uid") in current and change.get("kind") in LABELS
                and not (change["uid"] in corrected and change["kind"] in ("时间确定", "票务变化", "改期"))
                and cutoff <= str(change.get("stamp")) <= stamp):
            row = {k: str(change.get(k, ""))[:120] for k in ("uid", "kind", "previous", "value", "stamp")}
            if change.get("source_uid") in current:
                row["source_uid"] = change["source_uid"]
            rows.append(row)
    return rows[:180]
