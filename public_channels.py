"""Editorial source identities shared by ingestion and schedule attribution."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from artists import SGQT_MEMBER_IDS, get_artist_map

# Public Sina timeline IDs. These channels cover many unrelated people. Unlike
# an artist's own account, they never supply a default credit to the parser.
CHANNELS = {
    "1722647874": ("大麦APP", "票务"),
    "1589934555": ("大麦广佛", "票务"),
    "1644150884": ("猫眼演出旗舰店", "票务"),
    "7736375999": ("声生不息官微", "团体官号"),
    "5926613262": ("音乐缘计划", "团体官号"),
    "6456359414": ("湖南卫视你好星期六", "团体官号"),
    "1575527140": ("江苏卫视", "团体官号"),
    "2591595652": ("腾讯视频", "团体官号"),
}

CHANNEL_NAMES = {name for name, _ in CHANNELS.values()}
OFFICIAL_ROLES = {
    "本人": "本人发布", "工作室": "艺人工作室发布", "团体官号": "团体官号发布",
    "周边/IP": "官方周边账号发布", "音乐": "音乐项目官号发布", "票务": "票务官号发布",
}


def channel_artists(body: str, roster: list[dict]) -> list[dict]:
    """Only accept direct names in a channel post, not nicknames or work titles."""
    credited = []
    for artist in roster:
        name = artist["name"]
        aid = artist["id"]
        if aid == "0713":
            if re.search(r"再就业男团|厚米团|(?<!\d)0713(?!\d)", body):
                credited.append(artist)
        elif aid == "sgqt":
            if "十个勤天" not in body or re.search(
                r"十个勤天[”」’\s]*(?:成员|[1-9一二三四五六七八九两]个?[人位])|个巡|个人巡演", body
            ):
                continue
            registry = get_artist_map()
            if not any(re.search(r"十个勤天[·\s_-]*" + re.escape(registry[member]["name"]), body)
                       for member in SGQT_MEMBER_IDS.intersection(registry)):
                credited.append(artist)
        elif name in body:
            if aid == "suxing" and re.search(r"万物苏醒|从.{1,8}中苏醒|逐渐苏醒|苏醒过来", body) and "@苏醒" not in body:
                continue
            credited.append(artist)
    return credited


def source_verification(ev: dict, registry: dict) -> tuple[str, str]:
    """The badge describes the publishing source, not an inferred date guarantee."""
    if ev.get("is_manual"):
        return "", ""
    platform = ev.get("source_platform") or ""
    author = ev.get("source_name") or ""
    url = ev.get("source_url") or ""
    if ev.get("sale_status") == "已审批" or "审批通过" in (ev.get("description") or ""):
        return "待确认", "演出审批信息"
    if re.search(r"网传|拟邀|爆料|待官宣|暂未官宣|尚未官宣|疑似|具体发布时间以实际为准|以官方最终公布为准",
                 ev.get("description") or ""):
        return "待确认", "原文未确认安排"
    if re.search(r"非官方|后援会|粉丝团|传声", author):
        return "待确认", "歌迷或影迷发布"
    if platform == "猫眼" and re.match(r"https://show\.maoyan\.com/", url):
        return "官宣", "票务项目已上线"
    if platform == "微博" and re.fullmatch(
        r"https://(?:www\.sina\.cn/(?:news/detail/\d+\.html|media/\d+)|m\.weibo\.cn/detail/\d+)", url
    ):
        if author in CHANNEL_NAMES and ev.get("uid", "").startswith("ev-"):
            if "/media/" not in url or CHANNELS.get(urlsplit(url).path.split("/")[-1], ("", ""))[0] == author:
                if author in ("腾讯视频", "江苏卫视"):
                    return "官宣", "播出平台发布"
                return "官宣", "票务官微发布" if author.startswith(("大麦", "猫眼")) else "节目官微发布"
        for aid in [ev.get("artist_id"), *(ev.get("artists") or [])]:
            for account in registry.get(aid, {}).get("accounts", []):
                if (account.get("name") == author and account.get("platform") == platform
                        and account.get("is_verified_profile") and account.get("role") in OFFICIAL_ROLES):
                    if "/media/" in url and urlsplit(url).path.split("/")[-1] != account.get("sina_media_id"):
                        continue
                    return "官宣", OFFICIAL_ROLES[account["role"]]
    return "待确认", "媒体报道" if platform == "新闻" else "第三方信息"
