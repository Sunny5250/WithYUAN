"""Extract structured schedule events, multi-artist attribution, noise filtering, and priority scores."""

from __future__ import annotations

import re
from datetime import datetime

import artists as artists_mod
from db import make_uid

CITIES = [
    "北京", "上海", "广州", "深圳", "佛山", "杭州", "南京", "合肥", "成都", "重庆",
    "武汉", "长沙", "西安", "苏州", "天津", "郑州", "青岛", "厦门", "福州", "南昌",
    "昆明", "贵阳", "大连", "沈阳", "哈尔滨", "宁波", "无锡", "济南", "太原", "海口",
    "三亚", "汕头", "洛阳", "邯郸", "大庆", "珠海", "东莞", "常州", "泉州", "南宁",
    "石家庄", "长春", "呼和浩特", "乌鲁木齐", "兰州", "银川", "丽江", "腾冲", "安吉",
    "澳门", "香港", "台北", "新加坡", "吉隆坡", "曼谷", "东京", "首尔", "衢州",
]

VENUE_RE = re.compile(
    r"([\u4e00-\u9fa5A-Za-z][\u4e00-\u9fa5A-Za-z0-9]{1,17}(?:体育场|体育馆|体育中心|大剧院|演艺中心|音乐厅|会展中心|奥体中心|大舞台|Livehouse|LIVEHOUSE|艺术中心|博览中心))"
)

_AMOUNT = r"\d{1,5}(?:\.\d{1,2})?"
_PRICE_LIST = rf"{_AMOUNT}(?:\s*[/、,，\-—~～至]\s*{_AMOUNT}){{0,9}}"
# A date or opening-hours range often looks like an unlabelled list of prices.
PRICE_RE = re.compile(
    rf"(?:(?:票价|售价|票档|价格)\s*[:：]?\s*[¥￥]?|[¥￥])\s*({_PRICE_LIST})(?![\d.:：])"
    rf"|(?<![\d.:])({_PRICE_LIST})\s*元(?!旦|宵)"
)
DATE_OR_HOURS_RE = re.compile(
    r"(?<!\d)(?:20\d{2}[./-])?\d{1,2}[./-]\d{1,2}(?:-20\d{2}[./-]\d{1,2}[./-]\d{1,2})?(?!\d)"
    r"|\d{1,2}[:：]\d{2}-\d{1,2}[:：]\d{2}"
)
_DROP = r"(?:开票|开售|预售|二开|补票|加票|抢票|放票|优先购|抢先购)"
_WHEN = (r"(?<!\d)(?:20\d{2}\s*[年./-]\s*)?\d{1,2}\s*[月/.-]\s*\d{1,2}(?:日|号)?"
         r"(?:[（(]?(?:周|星期)[一二三四五六日天][）)]?)?"
         r"(?:[\s,，、]*(?:上午|下午|晚上|中午|晚)?\s*\d{1,2}(?:[:：]\d{2}|点(?:\d{1,2}分?)?))?")
# Bind only clocks that actually belong to a sale. An unrelated show date
# elsewhere in a post must never start a countdown.
SALE_TIME_RE = re.compile(
    rf"{_DROP}(?:时间|时刻)?[：:\s]*(?:将于|定于|为|是|于|调整至|改为)?\s*{_WHEN}"
    rf"|{_WHEN}[\s，,]*(?:(?:大麦(?:APP)?|猫眼|将|将于|正式|开启|二次|再次|第二轮|同步|准时|全面|首轮|火热|限时)\s*){{0,4}}{_DROP}"
    r"(?!时间|时刻|将于|定于|待定|日期|安排|另行|调整|延期|通知|公告|计划|[：:]|\s*\d{1,2}月)"
)
RESCHEDULE_RE = re.compile(rf"(?:改期|延期|推迟|调整|变更)(?:至|到|为)\s*[：:]?\s*({_WHEN})")

MERCH_TERMS = (
    "周边", "呆呆鸟", "BIRDSFRIENDS", "十个勤天店", "十个勤天品宣部", "品宣部",
    "盲盒", "小卡", "吧唧", "痛包", "手幅", "玩偶", "抱枕", "文创", "周边礼盒",
    "限定礼盒", "台历", "挂件", "应援棒", "荧光棒", "官方商城", "后陡门好物",
)

PRESALE_TERMS = ("预售", "开售", "上新", "发售", "开抢", "限量", "限时", "补货", "抽签")

TICKET_TERMS = ("开票", "二开", "抢票", "售票", "补票", "加票", "放票", "大麦", "猫眼", "纷玩岛", "票星球", "秀动")

LUHU_HARD_NOISE = (
    "路虎", "揽胜", "发现运动", "发现神行", "越野车", "suv", "捷豹", "车型",
    "试驾", "4s店", "落地价", "购置税", "油耗", "变速箱", "发动机", "经销商",
    "汽车之家", "懂车帝", "插混", "新能源车",
)

LUHU_SOFT_NOISE = ("卫士", "极光", "越野", "降价")

LUHU_STRONG_ENT = (
    "陆虎ing", "陆虎工作室", "像你这样的朋友", "快乐再出发", "快乐老友记",
    "此生要去的100个地方", "再就业男团", "0713", "演唱会", "巡演", "音乐节",
    "单曲", "专辑", "歌手", "陆虎[超话]",
)

SUXING_NOISE_TERMS = (
    "昏迷", "植物人", "抢救", "icu", "冰川", "火山", "地震", "经济苏醒",
    "市场苏醒", "楼市", "春眠", "万物苏醒", "沉睡", "唤醒",
)

LIHAO_NOISE_TERMS = (
    "国足", "门将", "守门员", "中超", "中甲", "足协", "扑救", "点球",
    "主教练", "联赛", "球门", "足球队", "u23", "u21", "u20",
)

ENT_SIGNALS = (
    "演唱会", "巡演", "音乐节", "歌手", "专辑", "单曲", "新歌", "综艺", "录制",
    "路演", "见面会", "开票", "种地吧", "十个勤天", "0713", "再就业男团",
    "厚米团", "快乐再出发", "快乐老友记", "舞台", "工作室", "跨年", "晚会",
    "陆虎ing", "苏醒allensu", "后援会", "超话", "粉丝", "打歌", "mv",
)

AMBIGUOUS_ALIASES = {"岛", "棱", "HE", "大哥", "亮哥", "糊糊", "远行", "白日梦"}

_ARTISTS_CACHE: list[dict] | None = None


def _get_artists(artists: list[dict] | None = None) -> list[dict]:
    global _ARTISTS_CACHE
    if artists is not None:
        return artists
    if _ARTISTS_CACHE is None:
        _ARTISTS_CACHE = artists_mod.load_artists()
    return _ARTISTS_CACHE


def is_noise_for_artist(text: str, artist_id: str) -> bool:
    """Return True if text is clearly unrelated homonym noise for the given artist."""
    if not text:
        return True
    low = text.lower()
    has_ent = any(sig in low for sig in ENT_SIGNALS)

    if artist_id == "luhu":
        if any(t in low for t in LUHU_HARD_NOISE):
            return True
        if any(t in low for t in LUHU_SOFT_NOISE) and not any(s in low for s in LUHU_STRONG_ENT):
            return True
    elif artist_id == "suxing":
        if any(t in low for t in SUXING_NOISE_TERMS) and not has_ent:
            return True
    elif artist_id == "lihao":
        if any(t in low for t in LIHAO_NOISE_TERMS) and not has_ent:
            return True
    return False


def match_artists(
    text: str,
    default_artist_id: str = "",
    artists: list[dict] | None = None,
) -> tuple[str, str, str, list[str]]:
    """Identify all matching artists and infer group attribution.

    Returns (group_name, primary_artist_id, primary_artist_name, matched_ids).
    """
    roster = _get_artists(artists)
    by_id = {a["id"]: a for a in roster}
    low = (text or "").lower()

    matched_members: list[str] = []
    matched_groups: list[str] = []

    for ent in roster:
        aid = ent["id"]
        if is_noise_for_artist(text, aid):
            continue
        names = [ent["name"]] + list(ent.get("aliases") or [])
        hit = False
        for alias in names:
            if not alias or alias in AMBIGUOUS_ALIASES:
                continue
            if len(alias) < 2:
                continue
            if alias.lower() in low:
                hit = True
                break
        if hit:
            if ent.get("is_group"):
                matched_groups.append(aid)
            else:
                matched_members.append(aid)

    # Combine matched members first, then group entities if no members or explicitly matched
    matched_ids: list[str] = []
    for x in matched_members + matched_groups:
        if x not in matched_ids:
            matched_ids.append(x)

    if default_artist_id and default_artist_id in by_id:
        if not matched_ids:
            matched_ids = [default_artist_id]
        elif default_artist_id not in matched_ids:
            # Keep default artist attribution when fetched from that artist's own official account
            matched_ids.insert(0, default_artist_id)

    if not matched_ids:
        return "", "", "", []

    groups_seen = {by_id[aid]["group"] for aid in matched_ids if aid in by_id}
    if len(groups_seen) > 1:
        group_name = "跨团"
    elif len(groups_seen) == 1:
        group_name = next(iter(groups_seen))
    else:
        group_name = "0713"

    # Choose primary display entity: prefer default_artist_id if present, else group if >=3 members from same group, else first match
    if default_artist_id and default_artist_id in matched_ids and not (len(matched_members) >= 3 and by_id[default_artist_id].get("is_group")):
        primary_id = default_artist_id
    elif matched_groups and (not matched_members or len(matched_members) >= 3):
        primary_id = matched_groups[0]
    else:
        primary_id = matched_ids[0]

    primary_name = by_id[primary_id]["name"] if primary_id in by_id else primary_id
    if len(matched_members) >= 3 and group_name == "0713" and primary_id == "0713":
        primary_name = "0713 / 厚米团"
    elif len(matched_members) >= 3 and group_name == "十个勤天" and primary_id == "sgqt":
        primary_name = "十个勤天"

    return group_name, primary_id, primary_name, matched_ids


def classify_category(text: str) -> str:
    t = (text or "").replace("微博演出", "")
    has_merch = any(k in t for k in MERCH_TERMS)
    has_presale = any(k in t for k in PRESALE_TERMS)
    has_ticket = any(k in t for k in TICKET_TERMS) or any(k in t for k in ("演唱会", "演出", "音乐节", "巡演", "门票"))

    if has_merch and (has_presale or any(k in t for k in ("周边", "呆呆鸟", "盲盒", "小卡", "玩偶", "文创", "十个勤天店", "官方商城", "周边礼盒"))):
        return "周边预售"
    if has_ticket and any(k in t for k in ("开票", "二开", "抢票", "售票", "预售", "开售", "补票", "加票", "放票", "优先购", "抢先购")):
        return "开票"
    if any(k in t for k in ("路演", "见面会", "签售", "映后见面", "主创见面", "首映礼", "粉丝见面")):
        return "路演"
    if any(k in t for k in ("演唱会", "演出", "巡演", "音乐节", "演艺", "歌友会", "巡回", "专场", "体育场", "体育馆", "音乐嘉年华", "跨年晚会", "跨年演唱会", "Livehouse", "LIVEHOUSE")):
        return "演出"
    if any(k in t for k in ("快闪", "线下活动", "生日会", "盛典", "红毯", "发布会", "站台", "打卡活动", "助农", "公益活动", "开业", "音乐会")):
        return "活动"
    if any(k in t for k in ("直播", "扫楼", "空降", "连麦", "电台")):
        return "直播"
    if any(k in t for k in ("路透", "上下班", "机场", "接机", "送机", "彩排", "偶遇", "上班图", "下班图", "开机")):
        return "路透"
    if any(k in t for k in ("代言", "快闪店", "品牌大使", "品牌挚友", "商务", "夸迪", "利郎", "联名", "品牌活动")):
        return "商务"
    if any(k in t for k in ("今天好好吃", "音乐缘计划", "你好星期六", "声生不息")):
        return "综艺"
    if any(k in t for k in ("新单曲", "新歌", "专辑", "EP", "OST", "主题曲", "守护曲", "片尾曲", "插曲", "音源", "打歌", "MV上线")):
        if not any(k in t for k in ("番外篇", "正片", "播出")):
            return "音乐"
    if any(k in t for k in ("电视剧", "电影", "网剧", "新剧", "剧集", "追剧日历", "大结局", "上映", "点映", "剧宣")):
        return "影视"
    if not any(k in t for k in ("综艺", "节目", "晚会")) and any(k in t for k in ("定档", "开播", "首播", "独播")):
        return "影视"
    if any(k in t for k in ("综艺", "录制", "播出", "CCTV", "央视", "卫视", "晚会", "春晚", "声生不息", "此生要去的100个地方", "快乐再出发", "快乐老友记", "种地吧", "你好种地少年", "天赐的声音", "歌手")):
        return "综艺"
    if has_merch:
        return "周边预售"
    if any(k in t for k in ("直拍", "出发图", "精修", "写真", "杂志", "造型", "妆发", "摄影", "Vlog", "花絮", "Focus", "PGM")):
        return "物料"
    return "物料"


def compute_priority(category: str, text: str, sale_status: str = "") -> int:
    t = text or ""
    if category in ("开票", "周边预售"):
        return 2
    if sale_status in ("即将开票", "再次开票", "预售中", "售票中", "抢票中"):
        return 2
    if any(k in t for k in ("即将开票", "正式开票", "再次开票", "二开", "抢票", "预售开启", "开启预售", "限时发售", "限量上新", "限时抢购")):
        return 2
    if category in ("路演", "演出", "活动"):
        return 1
    if any(k in t for k in ("路演", "见面会", "签售", "快闪", "扫楼", "音乐节", "巡演定档", "审批通过", "官宣")):
        return 1
    return 0


def detect_media_type(text: str, explicit_type: str = "") -> str:
    if explicit_type in ("视频", "音源", "演出", "图文"):
        return explicit_type
    if any(k in text for k in ("直拍", "视频", "Vlog", "Focus", "PGM", "播出", "直播", "番外", "预告", "MV")):
        return "视频"
    if any(k in text for k in ("新单曲", "新歌", "音源", "OST", "守护曲", "专辑", "EP")):
        return "音源"
    if any(k in text for k in ("演唱会", "巡演", "音乐节", "路演")):
        return "演出"
    return "图文"


def extract_date_time(
    text: str,
    fallback_year: int | None = None,
    fallback_month: int | None = None,
) -> tuple[str, str]:
    now = datetime.now()
    ref_year = fallback_year or now.year
    ref_month = fallback_month or now.month

    def date_and_time(year, month, day, after):
        try:
            date = datetime(year, month, day).date().isoformat()
        except ValueError:
            return "", ""
        # Do not attach the clock from a different date in the same announcement.
        suffix = re.split(r"(?<!\d)(?:20\d{2}[年./-])?\d{1,2}\s*[月/]\s*\d{1,2}(?!\d)", after, 1)[0]
        return date, _extract_time(suffix)

    m = re.search(r"(?<!\d)(20\d{2})\s*[年./\-]\s*(\d{1,2})\s*[月./\-]\s*(\d{1,2})(?!\d)\s*日?", text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return date_and_time(y, mo, d, text[m.end():])

    # Check if text contains an explicit campaign/tour year like '2026荒芜之境'
    explicit_years = [int(y) for y in re.findall(r"(?<!\d)(202[5-9])(?!\d)", text)]

    m = re.search(r"(?<!\d)(\d{1,2})\s*[月/]\s*(\d{1,2})\s*(?:日|号)?(?!\d)", text)
    if m:
        mo, d = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            # A New Year's Eve announcement often mentions both the outgoing and incoming year.
            if (mo, d) == (12, 31) and "跨年" in text and set(explicit_years) == {ref_year, ref_year + 1}:
                y = ref_year
            elif ref_month >= 10 and mo <= 4:
                y = max(explicit_years) if (explicit_years and max(explicit_years) > ref_year) else (ref_year + 1)
            elif explicit_years and min(explicit_years) <= ref_year:
                y = max(explicit_years) if max(explicit_years) <= ref_year + 1 else ref_year
            else:
                y = ref_year
            return date_and_time(y, mo, d, text[m.end():])

    return "", ""


def _extract_time(text: str) -> str:
    m = re.search(r"(?<!\d)(上午|下午|中午|晚上|晚)?\s*([01]?\d|2[0-3])(?:\s*[:：]\s*([0-5]\d)(?!\d)|点(?:([0-5]?\d)分?)?)", text)
    if m:
        hour = int(m[2])
        if 1 <= hour < 12 and (m[1] in ("下午", "晚上", "晚") or (m[1] == "中午" and hour <= 2)):
            hour += 12
        return f"{hour:02d}:{int(m[3] or m[4] or 0):02d}"
    return ""


def extract_city(text: str) -> str:
    for c in CITIES:
        if c in text:
            return c
    if any(k in text for k in ("CCTV", "央视", "卫视", "爱奇艺", "芒果TV", "bilibili", "B站", "优酷", "腾讯视频", "TME", "网易云", "QQ音乐", "全网", "直播", "淘宝", "官方商城")):
        return "线上"
    return ""


def extract_venue(text: str) -> str:
    m = VENUE_RE.search(text)
    if m:
        return m.group(1)
    platforms = [
        p
        for p in (
            "大麦", "猫眼", "纷玩岛", "秀动", "淘宝", "官方商城",
            "CCTV-3", "央视三套", "江苏卫视", "湖南卫视", "浙江卫视", "芒果TV",
            "爱奇艺", "腾讯视频", "优酷", "bilibili", "QQ音乐", "网易云音乐", "TME",
        )
        if p in text
    ]
    if platforms:
        return " / ".join(platforms[:3])
    return ""


def clean_title(raw_title: str, content: str, category: str, city: str, artist_name: str = "") -> str:
    title = (raw_title or "").strip()
    title = re.sub(r"^#[^#]{1,20}\[超话\]#\s*", "", title).strip()
    title = re.sub(r"\s*[-|_—]\s*(新浪|搜狐|网易|百度|本地宝|腾讯|小红书|澎湃|头条|新华网|凤凰网).*$", "", title).strip()
    if title and 4 <= len(title) <= 52 and not title.startswith("来自"):
        return title

    cleaned = re.sub(r"#[^#]{1,22}#", " ", content)
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    cleaned = re.sub(r"@[\w\u4e00-\u9fa5\-]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    first_sentence = re.split(r"[。！!\n]", cleaned)[0].strip()
    if 6 <= len(first_sentence) <= 44:
        return first_sentence
    prefix = f"{artist_name} · " if artist_name else ""
    if city:
        return f"{prefix}{city}{category}"
    return first_sentence[:38] or f"{prefix}{category}动态"


def _extract_action_date_time(
    text: str,
    category: str,
    fallback_year: int | None,
    fallback_month: int | None,
) -> tuple[str, str]:
    """For ticket/presale posts mentioning both show date and sale date, prefer the sale date."""
    moved = RESCHEDULE_RE.search(text)
    if moved and category != "周边预售":
        return extract_date_time(moved[1], fallback_year, fallback_month)
    if category in ("开票", "周边预售"):
        sale_date = ""
        for m_trig in SALE_TIME_RE.finditer(text):
            value = re.sub(r"(?<![\d.-])(\d{1,2})[.-](\d{1,2})(?![.\d-])", r"\1月\2日", m_trig.group(0))
            d, t = extract_date_time(value, fallback_year=fallback_year, fallback_month=fallback_month)
            if d and (not sale_date or d == sale_date):
                if t:
                    return d, t
                sale_date = d
        if sale_date:
            return sale_date, ""
    return extract_date_time(text, fallback_year=fallback_year, fallback_month=fallback_month)


def extract_price(text: str) -> str:
    match = PRICE_RE.search(text)
    return f"{match.group(1) or match.group(2)} 元" if match else ""


def _feed_text(title: str, content: str) -> str:
    # Sina uses the beginning of the post as its title, sometimes cutting a time in half.
    return content if content.startswith(title) else f"{title}\n{content}".strip()


def _ticket_status(text: str) -> str:
    if any(term in text for term in ("二开", "二次开票", "再次开票", "第二轮开票", "再次开售", "二次开售")):
        return "二次开票"
    if any(term in text for term in ("补票", "加票", "再次放票", "余票释放")):
        return "补票"
    if "售票中" in text:
        return "售票中"
    if SALE_TIME_RE.search(text):
        return "开票提醒"
    return "即将开票" if any(k in text for k in ("即将", "将于", "开启", "待定")) else "票务信息"


def _notice_status(text: str) -> str:
    subject = r"(?:本场|本站|演出|演唱会|活动|音乐节|见面会|巡演|开票)"
    if re.search(subject + r"(?:现已|已|将|正式|宣布|决定|遗憾|因故)?取消|取消(?:本场|本站)(?:演出|活动)|取消公告", text):
        return "已取消"
    if RESCHEDULE_RE.search(text):
        return "已改期"
    if re.search(subject + r"(?:确定|宣布|将|已|因故)?(?:延期|推迟)|延期公告", text):
        return "已延期"
    return ""


def _popup_interval(event: dict, text: str) -> None:
    """Recover the explicit opening span only for a labelled pop-up, not ticket sales."""
    period = re.search(
        r"快闪时间[：:\s]*(20\d\d[.年/-]\d\d?[.月/-]\d\d?)日?\s*[-~至—]\s*"
        r"(20\d\d[.年/-]\d\d?[.月/-]\d\d?)日?\s*(\d\d?[:：]\d\d)?", text)
    if not period:
        return
    start, end = (extract_date_time(value)[0] for value in period.groups()[:2])
    if start and end and start == event.get("event_date") and end > start:
        event["end_date"] = end
        if period[3]:
            event["event_time"] = _extract_time(period[3])


def repair_event_details(event: dict) -> None:
    """Correct legacy parsed fields without overwriting manual or structured ticket data."""
    if event.get("is_manual"):
        return
    if event.get("source_platform") == "猫眼":
        # Earlier merges sometimes gave date-only multi-day shows the time of a related post.
        span = re.search(r"｜时间：([^｜]+)｜", event.get("description") or "")
        if event.get("end_date") and span and not _extract_time(span.group(1)):
            event["event_time"] = ""
        return
    if not (event.get("uid") or "").startswith("ev-") or (event.get("action_url") or "").startswith("https://show.maoyan.com/qqw"):
        return
    text = _feed_text(event.get("title") or "", event.get("description") or "")
    date = event.get("event_date") or ""
    if event.get("source_platform") == "微博":
        if event.get("category") in ("物料", "影视") and classify_category(text) == "综艺":
            event["category"] = "综艺"
        if (event.get("venue") or "").startswith("衢州市"):
            event["city"] = "衢州"
        if "快闪时间" in text and "快闪地址" in text:
            _popup_interval(event, text)
            event["category"] = "活动"
        # Some older builds copied the sale clock and platform to an unrelated
        # performance post on the same day. Only reset the unsupported generic fields.
        if (event.get("category") == "演出" and event.get("venue") in ("大麦", "猫眼")
                and event.get("sale_status") == "即将开票" and not _extract_time(text)
                and event.get("ticket_url") in ("https://www.damai.cn/", "https://show.maoyan.com/")
                and not any(k in text for k in TICKET_TERMS)):
            event.update(venue="", ticket_url="", action_url="", sale_status="", event_time="")
    if re.fullmatch(r"\d{4}-12-31", date) and "跨年" in text:
        year = int(date[:4])
        # Legacy events don't carry a post date. Only backdate an explicit welcome to the incoming year.
        if re.search(rf"(?<!\d){year - 1}(?!\d)", text) and re.search(rf"(?:去往|迎接|迈向|奔赴)\s*{year}(?!\d)", text):
            inferred, _ = extract_date_time(text, year - 1, 12)
            if inferred == f"{year - 1}-12-31":
                date = event["event_date"] = inferred
    price = (event.get("price_info") or "").removesuffix(" 元")
    if re.fullmatch(r"\d{2,4}(?:[-/]\d{2,4}){1,2}", price) and any(
        price in match.group() for match in DATE_OR_HOURS_RE.finditer(text)
    ):
        event["price_info"] = extract_price(text)

    if event.get("category") != "开票" or not SALE_TIME_RE.search(text):
        return
    if event.get("sale_status") == "售票中":
        event["sale_status"] = _ticket_status(text)
    if not event.get("event_time") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        sale_date, time = _extract_action_date_time(text, "开票", int(date[:4]), int(date[5:7]))
        if date == sale_date and time:
            event["event_time"] = time


def extract_event_from_feed(feed: dict, artists: list[dict] | None = None) -> dict | None:
    full_text = _feed_text(feed.get("title") or "", feed.get("content") or "")
    default_artist_id = str(feed.get("artist_id") or "").strip()
    if default_artist_id and is_noise_for_artist(full_text, default_artist_id):
        return None

    group_name, artist_id, artist_name, matched_ids = match_artists(
        full_text, default_artist_id=default_artist_id, artists=artists
    )
    if not artist_id or not matched_ids:
        return None
    if is_noise_for_artist(full_text, artist_id):
        return None

    schedule_signals = (
        "演唱会", "演出", "巡演", "开票", "二开", "补票", "加票", "放票", "预售", "开售", "上新", "发售", "抢票",
        "音乐节", "嘉年华", "路演", "见面会", "签售", "生日会", "快闪",
        "开播", "首播", "独播", "上映", "点映", "首映礼", "追剧日历", "大结局",
        "录制", "播出", "上线", "直播", "定档", "审批通过", "官宣", "专场",
        "晚会", "扫楼", "体育场", "体育馆", "体育中心", "CCTV", "卫视", "应援",
    )
    schedule_text = full_text.replace("微博演出", "")
    if not any(sig in schedule_text for sig in schedule_signals):
        return None

    pub = feed.get("published_at", "")
    ref_year = None
    ref_month = None
    m_pub = re.match(r"(202[5-9])-(\d{2})", pub)
    if m_pub:
        ref_year = int(m_pub.group(1))
        ref_month = int(m_pub.group(2))

    category = classify_category(full_text)
    ticket_notice = category == "开票"
    if ticket_notice and not SALE_TIME_RE.search(full_text):
        # A post can say "演出时间 1月30日19:00，开票时间待定".
        # In that case only the show has a known date.
        if any(word in full_text for word in ("演出", "演唱会", "巡演", "音乐节", "体育场", "体育馆")):
            category = "演出"
        elif not any(word in full_text for word in ("今天", "今日", "今晚")):
            return None
    event_date, event_time = _extract_action_date_time(
        full_text, category, fallback_year=ref_year, fallback_month=ref_month
    )
    if not event_date:
        if any(k in full_text for k in ("今晚", "今日", "今天")) and re.match(r"\d{4}-\d{2}-\d{2}", pub):
            event_date = pub[:10]
            event_time = _extract_time(full_text)
        else:
            return None

    city = extract_city(full_text)
    venue = extract_venue(full_text)
    price_info = extract_price(full_text)
    title = clean_title(feed.get("title", ""), feed.get("content", ""), category, city, artist_name=artist_name)

    ticket_url = ""
    action_url = ""
    if "大麦" in full_text and any(k in full_text for k in ("开票", "抢票", "预售", "购票", "售票")):
        ticket_url = "https://www.damai.cn/"
        action_url = ticket_url
    elif "猫眼" in full_text and any(k in full_text for k in ("开票", "抢票", "预售", "购票", "售票")):
        ticket_url = "https://show.maoyan.com/"
        action_url = ticket_url

    sale_status = ""
    if ticket_notice:
        sale_status = _ticket_status(full_text)
    elif category == "周边预售":
        sale_status = "预售中" if "预售" in full_text else "周边上新"

    sale_status = _notice_status(full_text) or sale_status
    priority = compute_priority(category, full_text, sale_status)

    return {
        "uid": make_uid("ev", artist_id, event_date, title[:18]),
        "title": title,
        "category": category,
        "event_date": event_date,
        "event_time": event_time,
        "end_date": "",
        "city": city,
        "venue": venue,
        "price_info": price_info,
        "ticket_url": ticket_url,
        "action_url": action_url,
        "sale_status": sale_status,
        "source_platform": feed.get("platform", "全网"),
        "source_name": feed.get("author", ""),
        "source_url": feed.get("url", ""),
        "description": feed.get("content", "")[:260],
        "cover_url": feed.get("cover_url", ""),
        "media_type": detect_media_type(full_text, feed.get("media_type", "")),
        "group_name": group_name,
        "artist_id": artist_id,
        "artist_name": artist_name,
        "artists": matched_ids,
        "priority": priority,
        "is_featured": 0,
        "is_manual": 0,
    }
