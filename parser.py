"""Extract structured schedule events & rich categories from social posts."""

from __future__ import annotations

import re
from datetime import datetime
from db import make_uid

CITIES = [
    "北京", "上海", "广州", "深圳", "佛山", "杭州", "南京", "合肥", "成都", "重庆",
    "武汉", "长沙", "西安", "苏州", "天津", "郑州", "青岛", "厦门", "福州", "南昌",
    "昆明", "贵阳", "大连", "沈阳", "哈尔滨", "宁波", "无锡", "济南", "太原", "海口",
    "三亚", "澳门", "香港", "台北", "新加坡", "吉隆坡", "曼谷", "东京", "首尔",
]

VENUE_RE = re.compile(
    r"([\u4e00-\u9fa5A-Za-z0-9]{2,18}(?:体育场|体育馆|体育中心|大剧院|演艺中心|音乐厅|会展中心|奥体中心|大舞台|Livehouse|LIVEHOUSE))"
)

PRICE_RE = re.compile(r"(\d{3,4}(?:[/、,\s]+\d{3,4}){2,6})\s*元?")


def classify_category(text: str) -> str:
    if any(k in text for k in ("开票", "预售", "开售", "抢票", "售票", "二开")):
        return "开票"
    if any(k in text for k in ("演唱会", "巡演", "音乐节", "演艺", "歌友会", "巡回", "专场", "体育场", "体育馆")):
        return "演出"
    if any(k in text for k in ("路透", "上下班", "机场", "接机", "送机", "彩排", "偶遇", "上班图", "下班图")):
        return "路透"
    if any(k in text for k in ("呆呆鸟", "周边", "无料", "应援", "小卡", "吧唧", "痛包", "手幅", "大屏", "盲盒", "玩偶", "抱枕")):
        return "周边"
    if any(k in text for k in ("代言", "礼盒", "快闪", "品牌", "商务", "夸迪", "利郎", "联名", "大使", "挚友")):
        return "商务"
    if any(k in text for k in ("直播", "扫楼", "空降", "连麦", "电台")):
        return "直播"
    if any(k in text for k in ("新单曲", "新歌", "专辑", "OST", "主题曲", "守护曲", "片尾曲", "插曲", "音源", "打歌")):
        if not any(k in text for k in ("番外篇", "正片", "播出")):
            return "音乐"
    if any(k in text for k in ("综艺", "录制", "播出", "CCTV", "央视", "卫视", "晚会", "春晚", "跨年晚会", "声生不息", "此生要去的100个地方", "味你而来", "歌手")):
        return "综艺"
    if any(k in text for k in ("直拍", "出发图", "精修", "写真", "杂志", "造型", "妆发", "摄影", "Vlog", "花絮", "Focus", "PGM")):
        return "物料"
    return "物料"


def detect_media_type(text: str, explicit_type: str = "") -> str:
    if explicit_type in ("视频", "音源", "演出", "图文"):
        return explicit_type
    if any(k in text for k in ("直拍", "视频", "Vlog", "Focus", "PGM", "播出", "直播", "番外", "预告", "MV")):
        return "视频"
    if any(k in text for k in ("新单曲", "新歌", "音源", "OST", "守护曲", "专辑")):
        return "音源"
    return "图文"


def extract_date_time(text: str, fallback_year: int | None = None) -> tuple[str, str]:
    now = datetime.now()
    ref_year = fallback_year or now.year

    m = re.search(r"(202[5-9])\s*[年./\-]\s*(\d{1,2})\s*[月./\-]\s*(\d{1,2})\s*日?", text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}", _extract_time(text)

    m = re.search(r"(?<!\d)(\d{1,2})\s*[月/]\s*(\d{1,2})\s*日?(?!\d)", text)
    if m:
        mo, d = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            y = ref_year
            if now.month >= 10 and mo <= 4:
                y = ref_year + 1
            return f"{y:04d}-{mo:02d}-{d:02d}", _extract_time(text)

    return "", ""


def _extract_time(text: str) -> str:
    m = re.search(r"(?<!\d)([01]?\d|2[0-3])\s*[:：]\s*([0-5]\d)(?!\d)", text)
    if m:
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    m = re.search(r"(?<!\d)([01]?\d|2[0-3])点(?:([0-5]\d)分?)?", text)
    if m:
        return f"{int(m.group(1)):02d}:{m.group(2) or '00'}"
    return ""


def extract_city(text: str) -> str:
    for c in CITIES:
        if c in text:
            return c
    if any(k in text for k in ("CCTV", "央视", "卫视", "爱奇艺", "bilibili", "B站", "优酷", "TME", "全网", "直播")):
        return "线上"
    return ""


def extract_venue(text: str) -> str:
    m = VENUE_RE.search(text)
    if m:
        return m.group(1)
    platforms = [p for p in ("大麦", "猫眼", "CCTV-3", "央视三套", "江苏卫视", "湖南卫视", "爱奇艺", "bilibili", "QQ音乐", "TME") if p in text]
    if platforms:
        return " / ".join(platforms[:3])
    return ""


def clean_title(raw_title: str, content: str, category: str, city: str) -> str:
    title = (raw_title or "").strip()
    if title and 4 <= len(title) <= 44:
        return re.sub(r"\s*[-|_]\s*(新浪|搜狐|网易|百度|本地宝|腾讯|小红书).*$", "", title).strip()

    cleaned = re.sub(r"#[^#]{1,20}#", " ", content)
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    cleaned = re.sub(r"@[\w\u4e00-\u9fa5\-]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    first_sentence = re.split(r"[。！!\n]", cleaned)[0].strip()
    if 6 <= len(first_sentence) <= 40:
        return first_sentence
    if city:
        return f"张远 · {city}{category}"
    return first_sentence[:34] or f"张远{category}动态"


def extract_event_from_feed(feed: dict) -> dict | None:
    full_text = f"{feed.get('title', '')} {feed.get('content', '')}".strip()
    if not any(k in full_text for k in ("张远", "远行", "白日梦", "呆呆鸟")):
        return None

    schedule_signals = (
        "演唱会", "巡演", "开票", "预售", "开售", "音乐节", "录制", "播出",
        "上线", "直播", "定档", "审批通过", "官宣", "专场", "晚会", "扫楼",
        "体育场", "体育馆", "体育中心", "CCTV", "卫视", "快闪", "发售", "应援",
    )
    if not any(sig in full_text for sig in schedule_signals):
        return None

    pub = feed.get("published_at", "")
    ref_year = None
    m_pub = re.match(r"(202[5-9])", pub)
    if m_pub:
        ref_year = int(m_pub.group(1))

    event_date, event_time = extract_date_time(full_text, fallback_year=ref_year)
    if not event_date:
        if any(k in full_text for k in ("今晚", "今日", "今天")) and re.match(r"\d{4}-\d{2}-\d{2}", pub):
            event_date = pub[:10]
            event_time = _extract_time(full_text)
        else:
            return None

    category = classify_category(full_text)
    city = extract_city(full_text)
    venue = extract_venue(full_text)
    price_m = PRICE_RE.search(full_text)
    price_info = f"{price_m.group(1)} 元" if price_m else ""
    title = clean_title(feed.get("title", ""), feed.get("content", ""), category, city)

    ticket_url = ""
    if any(k in full_text for k in ("大麦", "猫眼", "开票", "预售", "购票")):
        ticket_url = "https://www.damai.cn/"

    return {
        "uid": make_uid("ev", event_date, title[:18]),
        "title": title,
        "category": category,
        "event_date": event_date,
        "event_time": event_time,
        "end_date": "",
        "city": city,
        "venue": venue,
        "price_info": price_info,
        "ticket_url": ticket_url,
        "source_platform": feed.get("platform", "全网"),
        "source_name": feed.get("author", ""),
        "source_url": feed.get("url", ""),
        "description": feed.get("content", "")[:260],
        "cover_url": feed.get("cover_url", ""),
        "media_type": detect_media_type(full_text, feed.get("media_type", "")),
        "is_featured": 0,
        "is_manual": 0,
    }
