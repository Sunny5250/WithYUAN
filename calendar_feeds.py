"""Generate public, stable iCalendar feeds for GitHub Pages. No private preferences."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

GROUPS = {"group-0713": "0713", "group-sgqt": "十个勤天", "group-solo": "个人艺人"}
ALARMS = {0: "", 10: "-PT10M", 60: "-PT1H", 1440: "-P1D"}
CLOCK = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
ZONE = (
    "BEGIN:VTIMEZONE", "TZID:Asia/Shanghai", "BEGIN:STANDARD", "DTSTART:19700101T000000",
    "TZOFFSETFROM:+0800", "TZOFFSETTO:+0800", "TZNAME:CST", "END:STANDARD", "END:VTIMEZONE",
)


def _escape(value: str) -> str:
    return re.sub(r"\r\n?|\n", r"\\n", re.sub(r"([\\;,])", r"\\\1", value))


def _fold(line: str) -> str:
    """Wrap at 75 octets, counting the space prefixed to continuation lines."""
    chunks = []
    raw = line.encode("utf-8")
    while len(raw) > 75:
        n = 75
        while raw[n] & 0xC0 == 0x80:
            n -= 1
        chunks.append(raw[:n].decode("utf-8"))
        raw = b" " + raw[n:]
    return "\r\n".join(chunks + [raw.decode("utf-8")])


def _date(iso: str) -> date | None:
    try:
        return date.fromisoformat(iso)
    except (TypeError, ValueError):
        return None


def _event_title(event: dict) -> str:
    """Pick the work title, venue or topic displayed for an automatic repost."""
    if event.get("display_title"):
        return event["display_title"]
    raw = event.get("title", "").strip() or "行程"
    if event.get("source_platform") != "微博" or not event.get("uid", "").startswith("ev-"):
        return raw
    text = event.get("description") or raw
    work = next((w for w in re.findall(r"《[^《》]{1,40}》", text) if "://" not in w), "")
    comment = re.search(r"(?:酷狗|网易云|QQ)(?:音乐)?(?:歌曲)?评论区", text)
    if comment and "空降" in text:
        return f"{work}{comment[0]}互动"
    popup = re.search(r"快闪地址[：:]\s*([^\s，。]{3,35})", text)
    if popup:
        return f"{popup[1]} · 快闪活动"
    if work and event.get("category") in ("综艺", "影视", "活动", "演出"):
        return work
    promo = re.search(r"【([^\s【】]{2,25})\s*(?:新增)?宣发节奏】", text)
    if promo:
        return f"{promo[1]} · 宣发安排"
    topics = [t for t in re.findall(r"#([^#]{4,32})#", text) if "[超话]" not in t and "://" not in t]
    if topics and len(raw) > 28:
        return next((t for t in topics if t + "阵容官宣" in topics), topics[0])
    info = re.search(r"内容[：:]\s*([^\s（(。！#：:]{2,24})", raw)
    if info:
        return info[1]
    return re.sub(r"《?https?://[^\s》]+》?", "", raw).strip() or "行程"


def _group_key(ev: dict, title: str) -> tuple:
    # Mirror groupAnnouncements: do not merge ticket links or different sessions.
    if ev.get("occurrence_key"):
        return ("occurrence", ev["occurrence_key"])
    if (len(title) >= 5 and ev.get("source_platform") == "微博" and ev["uid"].startswith("ev-")
            and ev.get("event_time") and ev.get("category") in ("演出", "活动", "综艺", "影视", "物料", "商务", "音乐", "直播")
            and not any(ev.get(k) for k in ("ticket_url", "action_url", "sale_status", "price_info"))):
        broadcast = len(title) >= 7 and re.search(r"晚会|卫视.*(?:盛典|演唱会)", title)
        participants = () if broadcast else tuple(sorted(ev.get("artists") or [ev.get("artist_id")]))
        return (title, ev["event_date"], ev["event_time"], ev.get("end_date") or ev["event_date"],
                ev.get("city"), ev.get("venue"), participants)
    return (ev["uid"],)


def _listing_reposts(events: list[dict]) -> dict:
    """Mirror listingReposts in schedule.js, including the ambiguous-session guard."""
    listings = [e for e in events if (e.get("category") == "演出" or
                (e.get("category") == "开票" and e.get("source_platform") == "猫眼"))
                and (e.get("ticket_url") or e.get("source_platform") in ("猫眼", "大麦"))
                and len((e.get("title") or "").strip()) >= 8]
    links = {}
    for ev in events:
        if (ev.get("source_platform") != "微博" or not ev["uid"].startswith("ev-") or ev.get("category") != "演出"
                or any(ev.get(k) for k in ("event_time", "ticket_url", "action_url", "sale_at", "sale_status", "price_info"))):
            continue
        tags = {t.strip() for t in re.findall(r"#([^#]{8,80})#", ev.get("description") or ev.get("title") or "")}
        artists = ev.get("artists") or [ev.get("artist_id")]
        matches = [e for e in listings if e["event_date"] == ev["event_date"] and e["title"].strip() in tags
                   and all(a and a in (e.get("artists") or [e.get("artist_id")]) for a in artists)]
        if len(matches) == 1 and not any(ev.get(k) and ev[k] != matches[0].get(k) for k in ("city", "venue", "end_date")):
            links[ev["uid"]] = matches[0]["uid"]
    return links


def _public_events(events: list[dict], names: dict, previous: dict) -> list[dict]:
    prior = {e.get("uid"): e for e in previous.get("events", [])}
    groups = defaultdict(list)
    public = [e for e in events if e.get("uid") and not e.get("is_manual") and _date(e.get("event_date"))]
    reposts = _listing_reposts(public)
    for ev in public:
        key = (reposts[ev["uid"]],) if ev["uid"] in reposts else _group_key(ev, _event_title(ev))
        groups[key].append(ev)

    rows = []
    reserved = {e["uid"] for entries in groups.values() for e in entries}
    assigned = set()
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for members in groups.values():
        # Prefer the original representative of the merged event even if a new
        # repost sorts ahead of it. Preserve calendar identity across date changes.
        members.sort(key=lambda e: (e["uid"] != e.get("occurrence_key", e["uid"]),
                                    e["uid"] in reposts, e["uid"] not in prior,
                                    prior.get(e["uid"], {}).get("calendar_uid", e["uid"]) != e["uid"], e["uid"]))
        first = members[0]
        old = prior.get(first["uid"], {})
        uid = old.get("calendar_uid") or first["uid"]
        if uid in assigned or (uid in reserved and uid != first["uid"]):
            uid = first["uid"]
        assigned.add(uid)
        ids = sorted({a for e in members for a in (e.get("artists") or [e.get("artist_id")]) if a})
        title = _event_title(first)
        row = dict(first, uid=uid, title=title, artists=ids,
                   artist_name=" · ".join(names[a] for a in ids if a in names) or first.get("artist_name", ""))
        fields = ("event_date", "end_date", "event_time", "sale_at", "sale_status", "city", "venue",
                  "title", "price_info", "source_url", "action_url", "ticket_url", "description", "category")
        changed = (any(first.get(k) != old.get(k) for k in fields)
                   or sorted(old.get("calendar_artists") or old.get("artists") or []) != ids)
        stamp = old.get("calendar_stamp") or ""
        metadata = {
            "calendar_stamp": stamp if not changed and re.fullmatch(r"\d{8}T\d{6}Z", stamp) else now,
            "calendar_sequence": int(old.get("calendar_sequence") or 0) + int(bool(old) and changed),
        }
        metadata["calendar_uid"] = uid
        if len(members) > 1:
            metadata["calendar_artists"] = ids
        # Keep this metadata in the public snapshot for the next stateless CI run.
        for member in members:
            member.pop("calendar_artists", None)
            member.update(metadata)
        row.update(metadata)
        rows.append(row)
    return rows


def _is_ticket(ev: dict) -> bool:
    return (_is_sale(ev) or bool(ev.get("ticket_url") or ev.get("sale_at"))
            or (ev.get("category") != "周边预售" and bool(re.search(
                r"开票|售票|售罄|缺货|补票|已审批|预售|已售|停售|已取消|已延期", ev.get("sale_status") or ""))))


def _is_sale(ev: dict) -> bool:
    return ev.get("category") == "开票" and ev.get("source_platform") != "猫眼"


def _sale_event(ev: dict) -> dict | None:
    # A listing's event_time is the performance. Create a separate reminder
    # only when the source has also supplied an actual sale timestamp.
    when = ev.get("sale_at")
    if not when or _is_sale(ev) or re.search("取消|延期|停售|售罄", ev.get("sale_status") or ""):
        return None
    day, _, clock = when.partition(" ")
    if not _date(day) or not CLOCK.fullmatch(clock):
        return None
    return dict(ev, calendar_uid=ev["uid"] + "-sale", event_date=day, event_time=clock, end_date="",
                title="开票 · " + ev["title"])


def _event_lines(ev: dict, reminder: int, stamp: str) -> list[str]:
    day = _date(ev.get("event_date"))
    if not day:
        return []
    start = day.strftime("%Y%m%d")
    clock = ev.get("event_time") or ""
    timed = bool(CLOCK.fullmatch(clock))
    status = ev.get("sale_status") or ""
    cancelled = status in ("已取消", "取消", "已停办")
    lines = [
        "BEGIN:VEVENT", f"UID:{_escape(str(ev.get('calendar_uid') or ev.get('uid') or ev['id']))}@withyuan",
        f"DTSTAMP:{ev.get('calendar_stamp') or stamp}", f"SEQUENCE:{int(ev.get('calendar_sequence') or 0)}",
        f"DTSTART;TZID=Asia/Shanghai:{start}T{clock.replace(':', '')}00" if timed else f"DTSTART;VALUE=DATE:{start}",
    ]
    end = _date(ev.get("end_date"))
    if end and day < end < date.max:
        stop = (end + timedelta(days=1)).strftime("%Y%m%d")
        lines.append(f"DTEND;TZID=Asia/Shanghai:{stop}T000000" if timed else f"DTEND;VALUE=DATE:{stop}")
    if cancelled:
        lines.append("STATUS:CANCELLED")
    title = ev.get("title") or "行程"
    artist = ev.get("artist_name") or ""
    if artist and artist not in title:
        title = f"[{artist}] {title}"
    if _is_sale(ev) and "开票" not in title:
        title = "开票 · " + title
    if status in ("已取消", "取消", "已改期", "已延期", "补票", "二次开票") and status not in title:
        title = f"{status} · {title}"
    lines.append(f"SUMMARY:{_escape(title)}")
    place = " · ".join(filter(None, (ev.get("city"), ev.get("venue"))))
    if place:
        lines.append(f"LOCATION:{_escape(place)}")
    url = next((ev[k] for k in ("ticket_url", "action_url", "source_url")
                if re.fullmatch(r"https?://\S+", ev.get(k) or "")), "")
    detail = "\n".join(filter(None, (status, ev.get("description"), ev.get("price_info"), url)))
    if detail:
        lines.append(f"DESCRIPTION:{_escape(detail)}")
    if url:
        lines.append(f"URL:{url}")
    if timed and reminder in ALARMS and reminder and not cancelled and status not in ("延期", "已延期"):
        lines.extend(("BEGIN:VALARM", f"TRIGGER:{ALARMS[reminder]}", "ACTION:DISPLAY",
                      f"DESCRIPTION:{_escape(title)}", "END:VALARM"))
    return [*lines, "END:VEVENT"]


def build_ics(events: list[dict], cal_name: str = "WithYUAN 日程", reminder: int = 0) -> str:
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//WithYUAN//Schedule//CN",
        "CALSCALE:GREGORIAN", f"X-WR-CALNAME:{_escape(cal_name)}", "X-WR-TIMEZONE:Asia/Shanghai",
        "REFRESH-INTERVAL;VALUE=DURATION:PT30M", "X-PUBLISHED-TTL:PT30M", *ZONE,
    ]
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for ev in events:
        lines.extend(_event_lines(ev, reminder, now))
    lines.append("END:VCALENDAR")
    return "\r\n".join(map(_fold, lines)) + "\r\n"


def write_subscriptions(folder: Path, payload: dict, previous: dict | None = None) -> int:
    """Write stable subscription URLs, even for artists without confirmed dates."""
    folder.mkdir(parents=True, exist_ok=True)
    artists = {a["id"]: a for a in payload["artists"] if re.fullmatch(r"[\w-]+", a["id"], re.ASCII)}
    names = {key: a["name"] for key, a in artists.items()}
    rows = _public_events(payload["events"], names, previous or {})
    scopes = {"all": "全部", **GROUPS, **names}
    entries = defaultdict(list)
    sales = {(e["ticket_url"], e["event_date"], e.get("event_time")) for e in rows if _is_sale(e) and e.get("ticket_url")}
    for ev in rows:
        ids = set(ev["artists"]) | {ev.get("artist_id")}
        groups = {artists[key]["group"] for key in ids if key in artists} | {ev.get("group_name")}
        # Keep the original group-sgqt URLs equivalent to the one group account.
        if "sgqt" not in ids:
            groups.discard("十个勤天")
        targets = ({"all"} | (ids & names.keys()) | {key for key, name in GROUPS.items() if name in groups})
        sale = _sale_event(ev)
        for scope in targets:
            if sale and (ev.get("ticket_url"), sale["event_date"], sale["event_time"]) not in sales:
                entries[scope].append(sale)
            entries[scope].append(ev)

    count = 0
    for scope, label in scopes.items():
        for tickets in (False, True):
            events = [e for e in entries[scope] if not tickets or _is_ticket(e)]
            kind = "票务" if tickets else "日程"
            name = f"WithYUAN · {label}{kind}"
            for alarm in ALARMS:
                slug = scope + ("-tickets" if tickets else "") + (f"-{alarm}" if alarm else "")
                (folder / f"{slug}.ics").write_bytes(build_ics(events, name, alarm).encode("utf-8"))
                count += 1
    return count
