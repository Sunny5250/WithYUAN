"""Artist & multi-platform account registry for WithYUAN."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
ARTISTS_PATH = DATA_DIR / "artists.json"

ALLOWED_ACCOUNT_FIELDS = {
    "id",
    "platform",
    "role",
    "name",
    "handle",
    "url",
    "weibo_uid",
    "sina_media_id",
    "xhs_profile_url",
    "sync_mode",
    "is_verified_profile",
    "enabled",
}

VALID_PLATFORMS = {
    "微博",
    "小红书",
    "抖音",
    "B站",
    "网易云",
    "QQ音乐",
    "猫眼",
    "大麦",
    "商城",
    "新闻",
    "Instagram",
}

VALID_ROLES = {
    "本人",
    "工作室",
    "助理",
    "团体官号",
    "周边/IP",
    "后援/行程",
    "票务",
    "音乐",
    "商城",
}

VALID_SYNC_MODES = {"cloud_auto", "cookie_optional", "local_browser", "direct_link"}

# Keep the original registry for matching old records and distinguishing a
# member's name from a group credit. Only the group is followed and queried.
SGQT_MEMBER_IDS = frozenset({
    "jiangdunhao", "luzhuo", "ligengyun", "lihao", "zhaoyibo",
    "zhuoyuan", "zhaoxiaotong", "hehaonan", "chenshaoxi", "wangyiheng",
})


def tracked_artists(roster: list[dict]) -> list[dict]:
    return [a for a in roster if a["group"] != "十个勤天" or a["id"] == "sgqt"]


def tracked_item(item: dict, registry: dict[str, dict]) -> dict | None:
    """Project old and new credits without relabelling solo activities as group ones."""
    if item.get("is_manual"):
        return item
    primary = item.get("artist_id")
    ids = item.get("artists") or [primary]
    platform = item.get("source_platform") or item.get("platform")
    members = SGQT_MEMBER_IDS.intersection(ids)
    if not members and primary not in SGQT_MEMBER_IDS and primary != "sgqt":
        return item

    # The personal account prefix 种地吧 used to add a spurious group tag.
    # Ticket listings can still be relevant to an unrelated co-credited artist.
    if primary in SGQT_MEMBER_IDS and platform != "猫眼":
        return None
    keep = [i for i in ids if i in registry and i not in SGQT_MEMBER_IDS and i != "sgqt"]
    group_credit = "sgqt" in ids and primary not in SGQT_MEMBER_IDS
    if platform in ("新闻", "小红书", "猫眼") and group_credit:
        # Group searches also return headlines like “十个勤天”成员…个人巡演.
        title = item.get("title") or ""
        for member in SGQT_MEMBER_IDS.intersection(registry):
            title = title.replace("种地吧" + registry[member]["name"], "")
        if members or platform == "猫眼":
            group_credit = any(name in title for name in ("十个勤天", "种地吧", "你好种地少年", "展开一天"))
        if re.search(r"十个勤天[”」’\s]*(?:成员|[1-9一二三四五六七八九两]个?人|[1-9一二三四五六七八九两]位)|个人巡|个巡", title):
            group_credit = False
    elif primary != "sgqt" and members:
        group_credit = False
    if group_credit:
        keep.append("sgqt")
    if not keep:
        return None
    if keep == ids and primary in keep:
        return item

    artist_id = primary if primary in keep else keep[0]
    groups = {registry[i]["group"] for i in keep if i in registry}
    group = next(iter(groups)) if len(groups) == 1 else "跨团"
    row = dict(item, artists=keep, artists_json=json.dumps(keep, ensure_ascii=False),
               artist_id=artist_id, artist_name=registry[artist_id]["name"], group_name=group)
    if platform == "猫眼":
        names = "、".join(registry[i]["name"] for i in keep if i in registry)
        for field in ("description", "content"):
            if (row.get(field) or "").startswith("关联艺人："):
                _, separator, rest = row[field].partition("｜")
                row[field] = "关联艺人：" + names + separator + rest
    return row


def load_artists(path: Path | None = None) -> list[dict]:
    target = Path(path) if path else ARTISTS_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("artists.json must be a JSON array")
    return sorted(raw, key=lambda item: (item.get("group", ""), int(item.get("sort_order", 999))))


def get_artist_map(path: Path | None = None) -> dict[str, dict]:
    return {item["id"]: item for item in load_artists(path)}


def _sanitize_account(acc: dict) -> dict:
    clean = {k: v for k, v in acc.items() if k in ALLOWED_ACCOUNT_FIELDS}
    clean.setdefault("handle", "")
    clean.setdefault("weibo_uid", "")
    clean.setdefault("sina_media_id", "")
    clean.setdefault("xhs_profile_url", "")
    clean.setdefault("sync_mode", "direct_link")
    clean.setdefault("is_verified_profile", False)
    clean.setdefault("enabled", True)
    return clean


def save_artists_atomic(artists_list: list[dict], path: Path | None = None) -> None:
    target = Path(path) if path else ARTISTS_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    sanitized = []
    for ent in artists_list:
        row = {
            k: v
            for k, v in ent.items()
            if "cookie" not in k.lower() and "secret" not in k.lower() and "token" not in k.lower()
        }
        row["accounts"] = [_sanitize_account(a) for a in (row.get("accounts") or [])]
        sanitized.append(row)

    fd, tmp_name = tempfile.mkstemp(prefix=".artists-", suffix=".json", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(sanitized, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, str(target))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def update_artist_settings(
    enabled_map: dict[str, bool] | None = None,
    account_updates: list[dict] | None = None,
    keyword_updates: dict[str, list[str]] | None = None,
    path: Path | None = None,
) -> list[dict]:
    """Update non-secret artist/account settings atomically in artists.json."""
    items = load_artists(path)
    by_id = {a["id"]: a for a in items}

    if enabled_map:
        for artist_id, flag in enabled_map.items():
            if artist_id in by_id:
                by_id[artist_id]["enabled"] = bool(flag)

    if keyword_updates:
        for artist_id, kws in keyword_updates.items():
            if artist_id in by_id and isinstance(kws, list):
                cleaned = [str(k).strip() for k in kws if str(k).strip()]
                if cleaned:
                    by_id[artist_id]["xhs_keywords"] = cleaned[:6]

    if account_updates:
        for upd in account_updates:
            if not isinstance(upd, dict):
                continue
            artist_id = str(upd.get("artist_id", "")).strip()
            if artist_id not in by_id:
                continue
            ent = by_id[artist_id]
            accs = ent.setdefault("accounts", [])
            acc_id = str(upd.get("account_id", "")).strip()

            if acc_id:
                target_acc = next((a for a in accs if a["id"] == acc_id), None)
                if target_acc is not None:
                    for field in ("url", "xhs_profile_url"):
                        if field in upd and upd[field] is not None:
                            val = str(upd[field]).strip()
                            if val == "" or val.startswith("https://") or val.startswith("http://"):
                                target_acc[field] = val
                    for field in ("name", "handle", "weibo_uid", "sina_media_id"):
                        if field in upd and upd[field] is not None:
                            target_acc[field] = str(upd[field]).strip()
                    if "is_verified_profile" in upd:
                        target_acc["is_verified_profile"] = bool(upd["is_verified_profile"])
                    if "enabled" in upd:
                        target_acc["enabled"] = bool(upd["enabled"])
                    if "sync_mode" in upd and upd["sync_mode"] in VALID_SYNC_MODES:
                        target_acc["sync_mode"] = upd["sync_mode"]
                    continue

            # Create new custom account entry
            url = str(upd.get("url", "")).strip()
            name = str(upd.get("name", "")).strip()
            if not (url.startswith("https://") or url.startswith("http://")) or not name:
                continue
            platform = str(upd.get("platform", "微博")).strip()
            if platform not in VALID_PLATFORMS:
                platform = "微博"
            role = str(upd.get("role", "本人")).strip()
            if role not in VALID_ROLES:
                role = "本人"
            sync_mode = str(upd.get("sync_mode", "direct_link")).strip()
            if sync_mode not in VALID_SYNC_MODES:
                sync_mode = "direct_link"
            digest = hashlib.sha1(f"{artist_id}|{platform}|{name}|{url}".encode("utf-8")).hexdigest()[:8]
            new_acc = _sanitize_account(
                {
                    "id": f"custom-{artist_id}-{digest}",
                    "platform": platform,
                    "role": role,
                    "name": name,
                    "handle": str(upd.get("handle", "")).strip(),
                    "url": url,
                    "weibo_uid": str(upd.get("weibo_uid", "")).strip(),
                    "sina_media_id": str(upd.get("sina_media_id", "")).strip(),
                    "xhs_profile_url": url if platform == "小红书" and "/user/profile/" in url else "",
                    "sync_mode": sync_mode,
                    "is_verified_profile": bool(upd.get("is_verified_profile", True)),
                    "enabled": True,
                }
            )
            accs.append(new_acc)

    save_artists_atomic(items, path=path)
    return load_artists(path)


def public_artists_payload(path: Path | None = None) -> list[dict]:
    """Return sanitized artist registry safe for static site-data.json export."""
    from music_catalog import cached_works

    roster = tracked_artists(load_artists(path))
    works = cached_works(roster)
    out = []
    for ent in roster:
        out.append(
            {
                "id": ent["id"],
                "name": ent["name"],
                "avatar_url": ent.get("avatar_url", ""),
                "works": works.get(ent["id"], []),
                "group": ent["group"],
                "group_label": ent["group_label"],
                "is_group": bool(ent.get("is_group", False)),
                "sort_order": int(ent.get("sort_order", 999)),
                "enabled": bool(ent.get("enabled", True)),
                "aliases": list(ent.get("aliases") or []),
                "maoyan_keyword": ent.get("maoyan_keyword", ""),
                "netease_artist_id": ent.get("netease_artist_id", ""),
                "xhs_keywords": list(ent.get("xhs_keywords") or []),
                "accounts": [_sanitize_account(a) for a in (ent.get("accounts") or [])],
            }
        )
    return out
