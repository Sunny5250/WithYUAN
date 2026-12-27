"""Link an announcement to other sources without discarding any original UID."""
from __future__ import annotations

import re
from collections import defaultdict


def _identity(event: dict) -> tuple | None:
    if event.get("is_manual") or event.get("ticket_url") or event.get("action_url"):
        return None
    if event.get("sale_status") not in ("", None, "已审批") or event.get("category") == "开票":
        return None
    text = event.get("description") or event.get("title") or ""
    if "快闪时间" in text:
        popup = re.search(r"快闪地址[：:]\s*([^\s，。]{3,35})", text)
        if popup:
            event["display_title"] = f"{popup[1]} · 快闪活动"
            return "快闪", popup[1]
    if event.get("category") == "综艺" and event.get("event_time"):
        # A programme account, studio and guest often copy the same premiere
        # announcement. Restrict this to exact programme tags, not guest nicknames.
        show = re.search(r"#(今天好好吃|音乐缘计划|你好星期六|声生不息)#", text)
        if show and not re.search("录制|彩排|直播|花絮", text):
            event["display_title"] = f"《{show[1]}》"
            return "节目", show[1]
    city = event.get("city")
    if event.get("category") != "演出" or not city or city == "线上":
        return None
    tour = re.search(r"[《「]([^》」]{2,22})[》」]\s*(?:巡回|巡演|演唱会)", text)
    if tour:
        return "巡演", tour[1], city
    topic = re.search(r"(?:^|#)([^#\s]{3,24}巡演[\d.]*)(?:#|\s)", text)
    if topic:
        event["display_title"] = f"{topic[1]} · {city}站"
        return "巡演", topic[1], city
    return None


def mark_occurrences(events: list[dict]) -> None:
    """Display-only grouping. Ambiguous performances stay separate."""
    by_identity = defaultdict(list)
    for event in events:
        identity = _identity(event)
        if identity:
            artists = tuple(sorted(event.get("artists") or [event.get("artist_id")]))
            key = identity, event["event_date"], event.get("end_date") or "", artists
            by_identity[key].append(event)

    for rows in by_identity.values():
        if len(rows) < 2:
            continue
        if any(len({e[field] for e in rows if e.get(field)}) > 1
               for field in ("event_time", "city", "venue", "price_info")):
            continue
        preferred = max(rows, key=lambda e: (
            e.get("verification") == "官宣", bool(e.get("event_time")),
            bool(e.get("venue")), bool(e.get("is_featured")), e["uid"],
        ))
        for event in rows:
            event["occurrence_key"] = preferred["uid"]
