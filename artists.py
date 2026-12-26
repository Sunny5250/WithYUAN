"""Artist & multi-platform account registry for WithYUAN."""

from __future__ import annotations

import hashlib
import json
import os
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

    roster = load_artists(path)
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
