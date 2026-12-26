#!/usr/bin/env python3
"""
雪上加霜 · 随笔管理台 (Time-Based Essays CRUD Manager)
零外部依赖（纯 Python 标准库），基于时间线提供完整的随笔【增 / 删 / 改 / 查】：
  - 查：按发布时间（精确到分钟）倒序/正序排列、按年月分组、支持关键词/年月/带图/听歌/草稿筛选
  - 增：可视化写随笔、自定义发布时间、拖拽选本地图片（自动归档）、智能解析 B站/网易云/直链、
        支持直接从七牛云 music-self 空间歌单选歌或上传本地 MP3
  - 改：点击时间轴任意随笔回填全部字段与真实图片预览、支持调图顺序/增删图/修改发布时间并原地保存
  - 删：安全删除随笔，可选自动清理仅被该随笔引用的专属本地图片与音频
  - 推：一键执行 npm run build + 仅提交随笔相关目录并推送到 GitHub (orgin main)

用法：
  双击根目录「写随笔.bat」或运行 npm run essay
"""

from __future__ import annotations

import argparse
import base64
import datetime
import http.server
import json
import mimetypes
import os
import pathlib
import re
import socket
import subprocess
import urllib.parse
import urllib.request
import webbrowser

ROOT = pathlib.Path(__file__).resolve().parent.parent
BLOG_DIR = ROOT / "src" / "content" / "blog"
ESSAYS_DIR = BLOG_DIR / "essays"
PUBLIC_DIR = ROOT / "public"
IMG_DIR = PUBLIC_DIR / "images" / "essays"
AUDIO_DIR = PUBLIC_DIR / "audio" / "essays"
QINIU_PLAYLIST_FILE = ROOT / "src" / "data" / "music_playlist.json"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


# -------------------- YAML Frontmatter 读写 --------------------

def unquote_yaml(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        inner = s[1:-1]
        if s[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner
    return s


def quote_yaml(val: str) -> str:
    s = val.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", " ").strip()
    return f'"{s}"'


def parse_pub_date(raw: str, fallback_mtime: float) -> tuple[datetime.datetime, str]:
    """Parse frontmatter pubDate into (datetime, 'YYYY-MM-DD HH:MM')."""
    s = unquote_yaml(raw).replace("T", " ").replace("/", "-").strip()
    s = re.sub(r"[Zz]$", "", s)
    s = re.sub(r"[+-]\d{2}:?\d{2}$", "", s).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.datetime.strptime(s, fmt)
            return dt, dt.strftime("%Y-%m-%d %H:%M")
        except ValueError:
            continue
    dt = datetime.datetime.fromtimestamp(fallback_mtime)
    return dt, dt.strftime("%Y-%m-%d %H:%M")


def parse_essay_file(path: pathlib.Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    fm_text = ""
    body = text
    m = re.match(r"^---\n([\s\S]*?)\n---\n?([\s\S]*)$", text)
    if m:
        fm_text = m.group(1)
        body = m.group(2).strip()

    data: dict = {
        "title": path.stem,
        "description": "",
        "pubDate": "",
        "updatedDate": "",
        "type": "essay",
        "mood": "",
        "location": "",
        "cover": "",
        "featured": False,
        "draft": False,
        "tags": [],
        "images": [],
        "music": None,
    }

    lines = fm_text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        # Nested block: images
        if re.match(r"^images:\s*$", stripped):
            imgs: list[str] = []
            i += 1
            while i < len(lines) and (lines[i].startswith("  ") or lines[i].startswith("\t") or not lines[i].strip()):
                s = lines[i].strip()
                if s.startswith("- "):
                    val = unquote_yaml(s[2:])
                    if val:
                        imgs.append(val)
                i += 1
            data["images"] = imgs
            continue

        # Nested block: tags (block list)
        if re.match(r"^tags:\s*$", stripped):
            tags: list[str] = []
            i += 1
            while i < len(lines) and (lines[i].startswith("  ") or lines[i].startswith("\t") or not lines[i].strip()):
                s = lines[i].strip()
                if s.startswith("- "):
                    val = unquote_yaml(s[2:])
                    if val:
                        tags.append(val)
                i += 1
            data["tags"] = tags
            continue

        # Nested block: music
        if re.match(r"^music:\s*$", stripped):
            music: dict[str, str] = {}
            i += 1
            while i < len(lines) and (lines[i].startswith("  ") or lines[i].startswith("\t") or not lines[i].strip()):
                s = lines[i].strip()
                if ":" in s and not s.startswith("#"):
                    mk, mv = s.split(":", 1)
                    music[mk.strip()] = unquote_yaml(mv)
                i += 1
            if music:
                data["music"] = music
            continue

        # Key: Value
        if ":" in line and not line[0].isspace():
            key, val = line.split(":", 1)
            key = key.strip()
            val_s = val.strip()
            if key == "tags" and val_s.startswith("[") and val_s.endswith("]"):
                inner = val_s[1:-1].strip()
                data["tags"] = [unquote_yaml(x) for x in inner.split(",") if unquote_yaml(x)] if inner else []
            elif key == "images" and val_s.startswith("[") and val_s.endswith("]"):
                inner = val_s[1:-1].strip()
                data["images"] = [unquote_yaml(x) for x in inner.split(",") if unquote_yaml(x)] if inner else []
            elif key in ("featured", "draft"):
                data[key] = val_s.lower() == "true"
            elif key in ("title", "description", "pubDate", "updatedDate", "type", "mood", "location", "cover"):
                data[key] = unquote_yaml(val_s)
        i += 1

    dt, pub_fmt = parse_pub_date(data["pubDate"], path.stat().st_mtime)
    plain = re.sub(r"```[\s\S]*?```", "", body)
    plain = re.sub(r"[#>*_`~\[\]()!]", "", plain)
    plain_clean = re.sub(r"\s+", " ", plain).strip()
    word_count = len(re.findall(r"[\u4e00-\u9fa5]", plain)) + len(re.findall(r"[A-Za-z0-9]+", plain))

    music_obj = data["music"]
    music_mode = ""
    if isinstance(music_obj, dict):
        if music_obj.get("src"):
            music_mode = "src"
        elif music_obj.get("neteaseId"):
            music_mode = "netease"
        elif music_obj.get("bvid"):
            music_mode = "bili"

    return {
        "slug": path.stem,
        "file": path.name,
        "relPath": f"src/content/blog/essays/{path.name}",
        "title": data["title"] or path.stem,
        "description": data["description"],
        "pubDate": pub_fmt,
        "pubDateInput": dt.strftime("%Y-%m-%dT%H:%M"),
        "timestamp": dt.timestamp(),
        "monthKey": dt.strftime("%Y-%m"),
        "monthLabel": f"{dt.year} 年 {dt.month:02d} 月",
        "shortDate": dt.strftime("%m-%d %H:%M"),
        "updatedDate": data["updatedDate"],
        "mood": data["mood"],
        "location": data["location"],
        "cover": data["cover"],
        "featured": bool(data["featured"]),
        "draft": bool(data["draft"]),
        "tags": data["tags"],
        "images": data["images"],
        "music": {**music_obj, "mode": music_mode} if isinstance(music_obj, dict) else None,
        "body": body,
        "excerpt": (plain_clean[:76] + ("…" if len(plain_clean) > 76 else "")),
        "wordCount": word_count,
    }


def serialize_essay(
    *,
    title: str,
    description: str,
    pub_date: str,
    updated_date: str,
    mood: str,
    location: str,
    cover: str,
    featured: bool,
    draft: bool,
    images: list[str],
    music: dict | None,
    tags: list[str],
    body: str,
) -> str:
    lines = ["---", f"title: {quote_yaml(title)}"]
    if description:
        lines.append(f"description: {quote_yaml(description)}")
    lines.append(f"pubDate: {pub_date}")
    if updated_date:
        lines.append(f"updatedDate: {updated_date}")
    lines.append("type: essay")
    if featured:
        lines.append("featured: true")
    if draft:
        lines.append("draft: true")
    if cover:
        lines.append(f"cover: {quote_yaml(cover)}")
    if mood:
        lines.append(f"mood: {quote_yaml(mood)}")
    if location:
        lines.append(f"location: {quote_yaml(location)}")
    if images:
        lines.append("images:")
        for img in images:
            lines.append(f"  - {img}")
    if isinstance(music, dict) and music.get("title"):
        lines.append("music:")
        lines.append(f"  title: {quote_yaml(music['title'])}")
        if music.get("artist"):
            lines.append(f"  artist: {quote_yaml(music['artist'])}")
        if music.get("cover"):
            lines.append(f"  cover: {quote_yaml(music['cover'])}")
        if music.get("src"):
            lines.append(f"  src: {quote_yaml(music['src'])}")
        elif music.get("neteaseId"):
            lines.append(f"  neteaseId: {quote_yaml(music['neteaseId'])}")
        elif music.get("bvid"):
            lines.append(f"  bvid: {quote_yaml(music['bvid'])}")
        if music.get("note"):
            lines.append(f"  note: {quote_yaml(music['note'])}")
    if tags:
        quoted = ", ".join(quote_yaml(t) for t in tags)
        lines.append(f"tags: [{quoted}]")
    lines.append("---")
    lines.append("")
    lines.append(body.strip() or "记录一个此刻的瞬间。")
    lines.append("")
    return "\n".join(lines)


# -------------------- 文件与媒体工具 --------------------

def safe_slug(raw: str, dt: datetime.datetime) -> str:
    s = raw.strip()
    s = re.sub(r'[\\/:*?"<>|\s]+', "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-.")
    if not s:
        s = dt.strftime("moment-%Y%m%d-%H%M")
    return s[:64]


def validate_slug(slug: str) -> pathlib.Path:
    if not slug or "/" in slug or "\\" in slug or ".." in slug:
        raise ValueError("非法的随笔标识")
    target = (ESSAYS_DIR / f"{slug}.md").resolve()
    if target.parent != ESSAYS_DIR.resolve():
        raise ValueError("路径越界")
    return target


def decode_data_url(data_url: str, fallback_name: str = "file.bin") -> tuple[bytes, str]:
    if "," not in data_url:
        raise ValueError("无效的 Base64 文件数据")
    header, b64 = data_url.split(",", 1)
    mime = ""
    m = re.match(r"data:([^;]+);base64", header)
    if m:
        mime = m.group(1).lower()
    raw = base64.b64decode(b64)
    ext_map = {
        "image/jpeg": "jpg",
        "image/jpg": "jpg",
        "image/png": "png",
        "image/webp": "webp",
        "image/gif": "gif",
        "image/avif": "avif",
        "audio/mpeg": "mp3",
        "audio/mp3": "mp3",
        "audio/mp4": "m4a",
        "audio/x-m4a": "m4a",
        "audio/ogg": "ogg",
        "audio/wav": "wav",
        "audio/flac": "flac",
        "audio/aac": "aac",
    }
    ext = ext_map.get(mime, "")
    if not ext and "." in fallback_name:
        ext = fallback_name.rsplit(".", 1)[-1].lower()
    ext = re.sub(r"[^a-z0-9]", "", ext) or "bin"
    return raw, ext


def next_media_path(directory: pathlib.Path, prefix: str, ext: str) -> pathlib.Path:
    directory.mkdir(parents=True, exist_ok=True)
    idx = 1
    while True:
        cand = directory / f"{prefix}-{idx}.{ext}"
        if not cand.exists():
            return cand
        idx += 1


def load_qiniu_tracks() -> dict:
    if not QINIU_PLAYLIST_FILE.exists():
        return {"domain": "", "proxyPrefix": "/qiniu-music", "tracks": []}
    try:
        return json.loads(QINIU_PLAYLIST_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"domain": "", "proxyPrefix": "/qiniu-music", "tracks": []}


def get_essay_git_pending() -> list[str]:
    try:
        p = subprocess.run(
            ["git", "status", "--porcelain", "--", "src/content/blog/essays", "public/images/essays", "public/audio/essays"],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return [ln.strip() for ln in p.stdout.splitlines() if ln.strip()]
    except Exception:
        return []


# -------------------- 歌曲链接智能解析 --------------------

def fetch_json(url: str, timeout: int = 8) -> dict | list | None:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return None


def resolve_redirect(url: str, timeout: int = 8) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.geturl()
    except Exception:
        return url


def parse_music_link(raw_url: str) -> dict:
    text = raw_url.strip()
    if not text:
        return {"ok": False, "error": "请输入歌曲链接或 BV 号 / 网易云 ID"}

    url_match = re.search(r"https?://[^\s<>\"']+", text)
    target = url_match.group(0) if url_match else text

    if any(host in target.lower() for host in ("b23.tv", "163cn.tv", "163cn.link")):
        target = resolve_redirect(target)

    bv_match = re.search(r"(BV[0-9A-Za-z]{10})", target) or re.search(r"(BV[0-9A-Za-z]{10})", text)
    if bv_match:
        bvid = bv_match.group(1)
        info = {"ok": True, "mode": "bili", "bvid": bvid, "title": "", "artist": "", "cover": ""}
        data = fetch_json(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}")
        if isinstance(data, dict) and data.get("code") == 0:
            d = data.get("data") or {}
            info["title"] = (d.get("title") or "").strip()
            info["artist"] = ((d.get("owner") or {}).get("name") or "").strip()
            pic = (d.get("pic") or "").strip()
            if pic.startswith("http://"):
                pic = "https://" + pic[7:]
            info["cover"] = pic
        return info

    ne_match = re.search(r"music\.163\.com[^\s]*?[?&]id=(\d+)", target)
    if not ne_match:
        ne_match = re.search(r"163\.com/song/(\d+)", target)
    if not ne_match and re.fullmatch(r"\d{5,12}", text):
        ne_match = re.match(r"(\d+)", text)

    if ne_match:
        song_id = ne_match.group(1)
        info = {"ok": True, "mode": "netease", "neteaseId": song_id, "title": "", "artist": "", "cover": ""}
        for api in (
            f"https://api.injahow.cn/meting/?type=song&id={song_id}",
            f"https://meting.qjqq.cn/?type=song&id={song_id}",
        ):
            data = fetch_json(api)
            item = data[0] if isinstance(data, list) and data else (data if isinstance(data, dict) else None)
            if item and (item.get("name") or item.get("title")):
                info["title"] = str(item.get("name") or item.get("title") or "").strip()
                info["artist"] = str(item.get("artist") or item.get("author") or "").strip()
                info["cover"] = str(item.get("pic") or item.get("cover") or "").strip()
                break
        return info

    if target.startswith(("http://", "https://", "/")):
        parsed = urllib.parse.urlparse(target)
        filename = urllib.parse.unquote(pathlib.Path(parsed.path).stem)
        return {
            "ok": True,
            "mode": "src",
            "src": target,
            "title": filename if filename and filename not in ("index", "song") else "",
            "artist": "",
            "cover": "",
        }

    return {"ok": False, "error": "未能识别该链接：请粘贴 B 站链接 / BV 号、网易云单曲链接，或音频直链"}


# -------------------- CRUD 核心业务 --------------------

def api_list_essays() -> dict:
    ESSAYS_DIR.mkdir(parents=True, exist_ok=True)
    essays: list[dict] = []
    tags_set: set[str] = set()
    months_map: dict[str, str] = {}

    for p in ESSAYS_DIR.glob("*.md"):
        try:
            item = parse_essay_file(p)
        except Exception:
            continue
        essays.append(item)
        months_map[item["monthKey"]] = item["monthLabel"]
        for t in item["tags"]:
            tags_set.add(t)

    essays.sort(key=lambda x: x["timestamp"], reverse=True)
    months = [{"key": k, "label": months_map[k]} for k in sorted(months_map.keys(), reverse=True)]
    default_tags = ["日常", "听歌", "随想", "读书", "摄影", "折腾"]
    all_tags = list(dict.fromkeys(sorted(tags_set) + default_tags))

    return {
        "ok": True,
        "essays": essays,
        "months": months,
        "tags": all_tags,
        "qiniu": load_qiniu_tracks(),
        "gitPending": get_essay_git_pending(),
    }


def save_essay(payload: dict, existing_slug: str | None = None) -> dict:
    now = datetime.datetime.now()
    raw_pub = (payload.get("pubDate") or "").strip()
    if raw_pub:
        dt, pub_date = parse_pub_date(raw_pub, now.timestamp())
    else:
        dt = now
        pub_date = now.strftime("%Y-%m-%d %H:%M")

    body = (payload.get("body") or "").strip()
    title = (payload.get("title") or "").strip()
    if not title:
        first_line = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
        first_line = re.sub(r"^[#>*\-\s]+", "", first_line)
        title = (first_line[:24] + ("…" if len(first_line) > 24 else "")) if first_line else dt.strftime("%Y年%m月%d日随笔")

    desc = (payload.get("description") or "").strip()
    if not desc and body:
        plain = re.sub(r"[#>*`\[\]()!]", "", body).replace("\n", " ").strip()
        desc = plain[:60] + ("…" if len(plain) > 60 else "")

    mood = (payload.get("mood") or "").strip()
    location = (payload.get("location") or "").strip()
    cover = (payload.get("cover") or "").strip()
    featured = bool(payload.get("featured", False))
    draft = bool(payload.get("draft", False))
    tags = [str(t).strip() for t in (payload.get("tags") or []) if str(t).strip()]

    ESSAYS_DIR.mkdir(parents=True, exist_ok=True)
    updated_date = ""

    if existing_slug:
        md_path = validate_slug(existing_slug)
        if not md_path.exists():
            raise FileNotFoundError(f"随笔不存在：{existing_slug}")
        final_slug = existing_slug
        if payload.get("recordUpdatedDate"):
            updated_date = now.strftime("%Y-%m-%d %H:%M")
    else:
        custom_slug = (payload.get("slug") or "").strip()
        base_slug = safe_slug(custom_slug or f"{dt.strftime('%Y%m%d')}-{title}", dt)
        md_path = ESSAYS_DIR / f"{base_slug}.md"
        suffix = 2
        while md_path.exists():
            md_path = ESSAYS_DIR / f"{base_slug}-{suffix}.md"
            suffix += 1
        final_slug = md_path.stem

    # Process images (preserve existing paths & save newly added base64 images in exact order)
    saved_images: list[str] = []
    for item in (payload.get("images") or [])[:9]:
        if isinstance(item, dict) and item.get("existing"):
            saved_images.append(str(item["existing"]).strip())
        elif isinstance(item, dict) and item.get("dataUrl"):
            raw, ext = decode_data_url(item["dataUrl"], item.get("name", "img.jpg"))
            img_path = next_media_path(IMG_DIR, final_slug, ext)
            img_path.write_bytes(raw)
            saved_images.append(f"/images/essays/{img_path.name}")
        elif isinstance(item, str) and item.strip():
            saved_images.append(item.strip())

    # Process music
    music_out: dict | None = None
    music_in = payload.get("music")
    if isinstance(music_in, dict) and music_in.get("enabled"):
        m_title = (music_in.get("title") or "").strip() or "正在听的歌"
        m_artist = (music_in.get("artist") or "").strip()
        m_note = (music_in.get("note") or "").strip()
        m_mode = (music_in.get("mode") or "bili").strip()
        m_cover = (music_in.get("coverUrl") or "").strip()

        cover_file = music_in.get("coverFile")
        if isinstance(cover_file, dict) and cover_file.get("dataUrl"):
            raw, ext = decode_data_url(cover_file["dataUrl"], cover_file.get("name", "cover.jpg"))
            c_path = next_media_path(IMG_DIR, f"{final_slug}-cover", ext)
            c_path.write_bytes(raw)
            m_cover = f"/images/essays/{c_path.name}"
        elif not m_cover and saved_images:
            m_cover = saved_images[0]

        m_src = (music_in.get("src") or "").strip()
        audio_file = music_in.get("audioFile")
        if isinstance(audio_file, dict) and audio_file.get("dataUrl"):
            raw, ext = decode_data_url(audio_file["dataUrl"], audio_file.get("name", "song.mp3"))
            a_path = next_media_path(AUDIO_DIR, final_slug, ext)
            a_path.write_bytes(raw)
            m_src = f"/audio/essays/{a_path.name}"
            m_mode = "src"

        m_netease = (music_in.get("neteaseId") or "").strip()
        m_bvid = (music_in.get("bvid") or "").strip()

        music_out = {"title": m_title, "artist": m_artist, "cover": m_cover, "note": m_note}
        if m_mode == "src" and m_src:
            music_out["src"] = m_src
        elif m_mode == "netease" and m_netease:
            music_out["neteaseId"] = m_netease
        elif m_mode == "bili" and m_bvid:
            music_out["bvid"] = m_bvid
        elif m_src:
            music_out["src"] = m_src
        elif m_netease:
            music_out["neteaseId"] = m_netease
        elif m_bvid:
            music_out["bvid"] = m_bvid

    md_text = serialize_essay(
        title=title,
        description=desc,
        pub_date=pub_date,
        updated_date=updated_date,
        mood=mood,
        location=location,
        cover=cover,
        featured=featured,
        draft=draft,
        images=saved_images,
        music=music_out,
        tags=tags,
        body=body,
    )
    md_path.write_text(md_text, encoding="utf-8")

    parsed = parse_essay_file(md_path)
    return {
        "ok": True,
        "action": "update" if existing_slug else "create",
        "essay": parsed,
        "gitPending": get_essay_git_pending(),
    }


def delete_essay(slug: str, clean_media: bool = True) -> dict:
    md_path = validate_slug(slug)
    if not md_path.exists():
        raise FileNotFoundError(f"随笔不存在：{slug}")

    parsed = parse_essay_file(md_path)
    candidate_media: set[str] = set()
    for img in parsed.get("images") or []:
        if isinstance(img, str) and img.startswith(("/images/essays/", "/audio/essays/")):
            candidate_media.add(img)
    music = parsed.get("music")
    if isinstance(music, dict):
        for k in ("cover", "src"):
            v = music.get(k) or ""
            if isinstance(v, str) and v.startswith(("/images/essays/", "/audio/essays/")):
                candidate_media.add(v)

    md_path.unlink()

    removed_media: list[str] = []
    if clean_media and candidate_media:
        # Check whether any remaining markdown file still references each asset
        other_texts = []
        for other in BLOG_DIR.rglob("*.md"):
            try:
                other_texts.append(other.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                pass
        joined = "\n".join(other_texts)
        for rel_web in sorted(candidate_media):
            if rel_web in joined:
                continue
            fs_path = (PUBLIC_DIR / rel_web.lstrip("/")).resolve()
            if str(fs_path).startswith(str(PUBLIC_DIR.resolve())) and fs_path.is_file():
                fs_path.unlink()
                removed_media.append(rel_web)

    return {
        "ok": True,
        "deletedSlug": slug,
        "deletedTitle": parsed["title"],
        "removedMedia": removed_media,
        "gitPending": get_essay_git_pending(),
    }


def run_build_and_push(commit_note: str = "") -> dict:
    pending = get_essay_git_pending()
    if not pending:
        return {"ok": False, "error": "随笔目录目前没有待提交的改动"}

    logs: list[str] = []

    def run_cmd(cmd: list[str]) -> tuple[int, str]:
        p = subprocess.run(
            cmd,
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=(os.name == "nt" and cmd[0] == "npm"),
        )
        return p.returncode, p.stdout

    rc, out = run_cmd(["npm", "run", "build"])
    logs.append("$ npm run build\n" + out[-1200:])
    if rc != 0:
        return {"ok": False, "error": "构建失败，请检查日志", "log": "\n".join(logs)}

    # Strictly stage ONLY essay markdown & essay media directories (never touches .gitignore or .env)
    paths = [p for p in ("src/content/blog/essays", "public/images/essays", "public/audio/essays") if (ROOT / p).exists()]
    rc, out = run_cmd(["git", "add", "-A", "--", *paths])
    logs.append("$ git add -A -- " + " ".join(paths) + "\n" + out)
    if rc != 0:
        return {"ok": False, "error": "git add 失败", "log": "\n".join(logs)}

    note = commit_note.strip() or f"更新随笔内容 ({len(pending)} 项变更)"
    msg = f"feat(essays): {note} / Update essays via manager"
    rc, out = run_cmd(["git", "commit", "-m", msg])
    logs.append(f'$ git commit -m "{msg}"\n' + out)
    if rc != 0:
        return {"ok": False, "error": "git commit 失败", "log": "\n".join(logs)}

    rc, out = run_cmd(["git", "push", "orgin", "main"])
    logs.append("$ git push orgin main\n" + out)
    if rc != 0:
        logs.append("首次推送失败，自动重试一次...")
        rc, out = run_cmd(["git", "push", "orgin", "main"])
        logs.append("$ git push orgin main (retry)\n" + out)
        if rc != 0:
            return {
                "ok": False,
                "error": "本地已构建并提交，但推送 GitHub 连接重置（网络波动），可稍后手动执行 git push orgin main",
                "log": "\n".join(logs),
                "gitPending": get_essay_git_pending(),
            }

    return {
        "ok": True,
        "message": "构建并推送到 GitHub 成功！Vercel 将自动更新线上博客。",
        "log": "\n".join(logs),
        "gitPending": get_essay_git_pending(),
    }


# -------------------- 可视化管理台页面 --------------------

HTML_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>雪上加霜 · 随笔管理台</title>
  <style>
    :root {
      --bg: #f5f7fb;
      --card: rgba(255, 255, 255, 0.88);
      --surface: #eef2f8;
      --border: rgba(23, 35, 62, 0.10);
      --border-strong: rgba(23, 35, 62, 0.18);
      --text: #1b2434;
      --soft: #4e5b73;
      --muted: #7c8aa3;
      --brand: #3b82f6;
      --brand-soft: rgba(59, 130, 246, 0.10);
      --pink: #e1658c;
      --pink-soft: rgba(225, 101, 140, 0.11);
      --green: #10b981;
      --danger: #ef4444;
      --radius: 18px;
      --shadow: 0 12px 32px rgba(23, 35, 62, 0.08);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      color: var(--text);
      background:
        radial-gradient(circle at 10% 8%, rgba(59, 130, 246, 0.14), transparent 34%),
        radial-gradient(circle at 90% 15%, rgba(225, 101, 140, 0.12), transparent 34%),
        var(--bg);
      min-height: 100vh;
      padding: 18px 16px 48px;
    }
    .wrap { max-width: 1280px; margin: 0 auto; }

    /* 顶栏 */
    .topbar {
      display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
      padding: 12px 18px; border-radius: 999px; margin-bottom: 18px;
      background: var(--card); backdrop-filter: blur(18px); border: 1px solid var(--border);
      box-shadow: var(--shadow);
    }
    .brand { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 16px; }
    .brand-dot {
      width: 12px; height: 12px; border-radius: 50%;
      background: linear-gradient(135deg, var(--brand), var(--pink));
    }
    .brand-sub { font-size: 12px; font-weight: 600; color: var(--muted); padding: 2px 9px; border-radius: 999px; background: var(--surface); }
    .top-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .pending-badge {
      font-size: 12px; font-weight: 600; color: #b45309; background: rgba(245, 158, 11, 0.15);
      border: 1px solid rgba(245, 158, 11, 0.35); padding: 4px 10px; border-radius: 999px;
    }
    .pending-badge[hidden] { display: none; }

    /* 双栏工作台 */
    .layout {
      display: grid;
      grid-template-columns: 380px minmax(0, 1fr);
      gap: 18px;
      align-items: start;
    }
    @media (max-width: 960px) { .layout { grid-template-columns: 1fr; } }

    .card {
      background: var(--card); backdrop-filter: blur(18px);
      border: 1px solid var(--border); border-radius: var(--radius);
      padding: 18px 20px; box-shadow: var(--shadow);
    }

    /* 按钮 */
    .btn {
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
      border: 1px solid var(--border); background: #fff; color: var(--text);
      padding: 8px 14px; border-radius: 11px; font: inherit; font-size: 13px; font-weight: 600;
      cursor: pointer; transition: all 150ms; white-space: nowrap;
    }
    .btn:hover { border-color: var(--brand); color: var(--brand); }
    .btn:disabled { opacity: 0.5; cursor: not-allowed; }
    .btn--sm { padding: 5px 10px; font-size: 12px; border-radius: 8px; }
    .btn--primary {
      background: linear-gradient(135deg, #4b90ff, #2563eb); color: #fff; border: none;
      box-shadow: 0 6px 18px rgba(37, 99, 235, 0.22);
    }
    .btn--primary:hover { filter: brightness(1.06); color: #fff; }
    .btn--green { background: linear-gradient(135deg, #10b981, #059669); color: #fff; border: none; }
    .btn--green:hover { filter: brightness(1.06); color: #fff; }
    .btn--danger { color: var(--danger); border-color: rgba(239, 68, 68, 0.30); background: rgba(239, 68, 68, 0.05); }
    .btn--danger:hover { background: var(--danger); color: #fff; border-color: var(--danger); }

    /* 左侧时间轴管理列表 */
    .sidebar { position: sticky; top: 16px; max-height: calc(100vh - 32px); display: flex; flex-direction: column; }
    @media (max-width: 960px) { .sidebar { position: static; max-height: none; } }
    .search-box { display: flex; gap: 8px; margin-bottom: 10px; }
    .filter-row { display: flex; gap: 8px; margin-bottom: 10px; }
    .filter-row select { flex: 1; }
    .type-pills { display: flex; gap: 6px; margin-bottom: 12px; flex-wrap: wrap; }
    .pill {
      padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
      border: 1px solid var(--border); background: #fff; color: var(--soft); cursor: pointer;
    }
    .pill.is-active { background: var(--brand); color: #fff; border-color: var(--brand); }

    .timeline-scroll { overflow-y: auto; padding-right: 4px; flex: 1; min-height: 240px; }
    .month-group { margin-bottom: 14px; }
    .month-head {
      display: flex; align-items: center; justify-content: space-between;
      font-size: 12px; font-weight: 700; color: var(--muted);
      padding: 4px 6px 6px; border-bottom: 1px dashed var(--border); margin-bottom: 8px;
    }
    .timeline-list { display: flex; flex-direction: column; gap: 8px; }
    .e-item {
      position: relative; padding: 11px 12px; border-radius: 13px;
      background: #fff; border: 1px solid var(--border); cursor: pointer;
      transition: all 160ms;
    }
    .e-item:hover { border-color: rgba(59, 130, 246, 0.42); transform: translateY(-1px); }
    .e-item.is-selected {
      border-color: var(--brand); background: rgba(59, 130, 246, 0.05);
      box-shadow: 0 0 0 3px var(--brand-soft);
    }
    .e-item__top { display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 4px; }
    .e-item__date { font-size: 11.5px; font-weight: 700; color: var(--brand); font-variant-numeric: tabular-nums; }
    .e-item__ops { display: flex; gap: 4px; }
    .e-item__title { font-size: 14px; font-weight: 700; color: var(--text); margin-bottom: 4px; line-height: 1.35; }
    .e-item__excerpt {
      font-size: 12px; color: var(--soft); line-height: 1.45;
      display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
      margin-bottom: 6px;
    }
    .e-item__meta { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; font-size: 11px; color: var(--muted); }
    .mini-tag { padding: 1px 7px; border-radius: 999px; background: var(--surface); color: var(--soft); }
    .mini-tag--mood { background: var(--pink-soft); color: var(--pink); font-weight: 600; }
    .mini-tag--draft { background: rgba(245, 158, 11, 0.14); color: #b45309; font-weight: 600; }

    /* 表单 */
    .editor-head {
      display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
      padding-bottom: 12px; margin-bottom: 16px; border-bottom: 1px solid var(--border);
    }
    .editor-title { font-size: 16px; font-weight: 700; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .slug-badge { font-size: 11.5px; font-weight: 600; color: var(--muted); background: var(--surface); padding: 2px 8px; border-radius: 7px; font-family: monospace; }

    .field { margin-bottom: 14px; }
    label.lbl { display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; font-weight: 700; color: var(--soft); margin-bottom: 5px; }
    input[type="text"], input[type="datetime-local"], select, textarea {
      width: 100%; font: inherit; font-size: 13.5px; color: var(--text);
      background: #fff; border: 1px solid var(--border); border-radius: 11px;
      padding: 9px 12px; outline: none; transition: border-color 160ms, box-shadow 160ms;
    }
    input:focus, select:focus, textarea:focus { border-color: var(--brand); box-shadow: 0 0 0 3px var(--brand-soft); }
    textarea { min-height: 150px; resize: vertical; line-height: 1.7; }
    .row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .row-3 { display: grid; grid-template-columns: 1.2fr 1fr 1fr; gap: 12px; }
    @media (max-width: 640px) { .row-2, .row-3 { grid-template-columns: 1fr; } }

    .inline-row { display: flex; gap: 8px; align-items: center; }
    .inline-row > input, .inline-row > select { flex: 1; }
    .chips { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 6px; }
    .chip {
      border: 1px solid var(--border); background: var(--surface); color: var(--soft);
      border-radius: 999px; padding: 3px 9px; font-size: 11.5px; cursor: pointer;
    }
    .chip:hover { background: var(--brand-soft); color: var(--brand); border-color: rgba(59, 130, 246, 0.35); }
    .checks { display: flex; gap: 16px; align-items: center; font-size: 13px; color: var(--soft); margin: 4px 0 12px; }
    .checks label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }

    /* 图片管理 */
    .dropzone {
      border: 1.5px dashed rgba(59, 130, 246, 0.38); border-radius: 13px;
      background: rgba(59, 130, 246, 0.03); padding: 14px; text-align: center; cursor: pointer;
    }
    .dropzone:hover, .dropzone.is-over { border-color: var(--brand); background: var(--brand-soft); }
    .dropzone p { margin: 0; font-size: 13px; color: var(--soft); }
    .dropzone small { color: var(--muted); font-size: 11.5px; }
    .previews { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-top: 10px; }
    .thumb {
      position: relative; aspect-ratio: 4/3; border-radius: 10px; overflow: hidden;
      border: 1px solid var(--border); background: var(--surface);
    }
    .thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
    .thumb__bar {
      position: absolute; left: 0; right: 0; bottom: 0;
      display: flex; justify-content: space-between; padding: 4px 6px;
      background: linear-gradient(transparent, rgba(15, 23, 42, 0.78));
    }
    .thumb__btn {
      border: none; background: rgba(255, 255, 255, 0.22); color: #fff;
      width: 22px; height: 22px; border-radius: 6px; font-size: 12px; cursor: pointer;
      display: grid; place-items: center;
    }
    .thumb__btn:hover { background: var(--brand); }
    .thumb__btn--del:hover { background: var(--danger); }
    .thumb__badge {
      position: absolute; top: 5px; left: 5px; font-size: 10px; font-weight: 700;
      padding: 1px 6px; border-radius: 999px; background: rgba(15, 23, 42, 0.68); color: #fff;
    }

    /* 歌曲区 */
    .music-box {
      border: 1px solid var(--border); border-radius: 14px; padding: 13px 15px;
      background: rgba(238, 242, 248, 0.55); margin-bottom: 14px;
    }
    .music-toggle { display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 13.5px; cursor: pointer; }
    .music-body { margin-top: 12px; }
    .music-body[hidden] { display: none; }
    .mode-pills { display: flex; gap: 6px; margin: 10px 0 12px; flex-wrap: wrap; }
    .mode-pill {
      padding: 5px 11px; border-radius: 999px; font-size: 12px; font-weight: 600;
      border: 1px solid var(--border); background: #fff; color: var(--soft); cursor: pointer;
    }
    .mode-pill.is-active { background: var(--brand); color: #fff; border-color: var(--brand); }

    .actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 14px; }
    .toast {
      margin-top: 12px; padding: 12px 14px; border-radius: 12px; font-size: 13px; line-height: 1.6;
      background: rgba(16, 185, 129, 0.10); border: 1px solid rgba(16, 185, 129, 0.30);
    }
    .toast.is-err { background: rgba(239, 68, 68, 0.08); border-color: rgba(239, 68, 68, 0.30); color: #b91c1c; }
    .toast[hidden] { display: none; }
    pre.log {
      margin: 8px 0 0; padding: 10px 12px; border-radius: 10px; background: #141923;
      color: #d6e1f2; font-size: 11.5px; overflow-x: auto; max-height: 220px; white-space: pre-wrap;
    }

    /* 删除确认弹窗 */
    .modal {
      position: fixed; inset: 0; z-index: 100; display: grid; place-items: center;
      background: rgba(15, 23, 42, 0.45); backdrop-filter: blur(6px); padding: 16px;
    }
    .modal[hidden] { display: none; }
    .modal__box {
      width: min(440px, 100%); background: #fff; border-radius: 18px;
      padding: 20px 22px; box-shadow: 0 24px 60px rgba(0, 0, 0, 0.22);
    }
    .modal__title { margin: 0 0 8px; font-size: 16px; font-weight: 700; }
    .modal__desc { margin: 0 0 12px; font-size: 13px; color: var(--soft); line-height: 1.6; }
    .modal__ops { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
    .hint { font-size: 12px; color: var(--muted); }
    .badge-ok { font-size: 12px; color: var(--green); font-weight: 600; }
    .badge-err { font-size: 12px; color: var(--danger); font-weight: 600; }
  </style>
</head>
<body>
  <div class="wrap">
    <header class="topbar">
      <div class="brand">
        <span class="brand-dot"></span>
        <span>雪上加霜 · 随笔管理台</span>
        <span class="brand-sub" id="total-count">加载中…</span>
      </div>
      <div class="top-actions">
        <span class="pending-badge" id="pending-badge" hidden>有待推送改动</span>
        <button type="button" class="btn btn--primary" id="btn-new-top">+ 新建随笔</button>
        <button type="button" class="btn btn--green" id="btn-push-top">🚀 构建并推送上线</button>
      </div>
    </header>

    <div class="layout">
      <!-- 左侧：基于时间轴的查询 / 筛选 / 管理 -->
      <aside class="card sidebar">
        <div class="search-box">
          <input id="q-search" type="text" placeholder="🔍 搜索标题、正文、心情、歌名、标签…" />
        </div>
        <div class="filter-row">
          <select id="q-month" aria-label="按年月筛选">
            <option value="all">📅 全部时间</option>
          </select>
          <button type="button" class="btn btn--sm" id="q-sort" title="切换时间排序">↓ 最新</button>
        </div>
        <div class="type-pills" id="q-types">
          <button type="button" class="pill is-active" data-type="all">全部</button>
          <button type="button" class="pill" data-type="photo">📷 带图</button>
          <button type="button" class="pill" data-type="music">🎵 听歌</button>
          <button type="button" class="pill" data-type="draft">📝 草稿</button>
        </div>
        <div class="timeline-scroll" id="timeline-scroll">加载中…</div>
      </aside>

      <!-- 右侧：新建 / 编辑工作台 -->
      <main class="card">
        <div class="editor-head">
          <div class="editor-title">
            <span id="editor-mode-label">✨ 新建随笔</span>
            <span class="slug-badge" id="editor-slug-badge" hidden></span>
          </div>
          <div class="inline-row">
            <button type="button" class="btn btn--sm" id="btn-cancel-edit" hidden>回到新建</button>
            <button type="button" class="btn btn--sm btn--danger" id="btn-delete-cur" hidden>🗑️ 删除这篇</button>
          </div>
        </div>

        <div class="row-3">
          <div class="field">
            <label class="lbl" for="f-pubdate">
              <span>发布时间（排序依据）</span>
              <button type="button" class="chip" id="btn-now" style="padding:1px 7px;">设为此刻</button>
            </label>
            <input id="f-pubdate" type="datetime-local" />
          </div>
          <div class="field">
            <label class="lbl" for="f-title">标题（可留空自动取首句）</label>
            <input id="f-title" type="text" placeholder="例如：今晚的晚风很舒服" />
          </div>
          <div class="field">
            <label class="lbl" for="f-location">地点（可选）</label>
            <input id="f-location" type="text" placeholder="例如：窗边桌前" />
          </div>
        </div>

        <div class="field">
          <label class="lbl" for="f-body">
            <span>正文内容（支持 Markdown）</span>
            <span class="hint" id="word-count">0 字</span>
          </label>
          <textarea id="f-body" placeholder="像发朋友圈一样写下此刻的想法…"></textarea>
        </div>

        <div class="row-2">
          <div class="field">
            <label class="lbl" for="f-mood">心情胶囊</label>
            <input id="f-mood" type="text" placeholder="例如：🌧️ 雨夜听歌" />
            <div class="chips" id="mood-chips">
              <button type="button" class="chip" data-mood="🌧️ 雨夜听歌">🌧️ 雨夜听歌</button>
              <button type="button" class="chip" data-mood="☕ 午后摸鱼">☕ 午后摸鱼</button>
              <button type="button" class="chip" data-mood="📖 读书摘记">📖 读书摘记</button>
              <button type="button" class="chip" data-mood="✨ 灵感瞬间">✨ 灵感瞬间</button>
              <button type="button" class="chip" data-mood="🎧 单曲循环">🎧 单曲循环</button>
              <button type="button" class="chip" data-mood="🌅 日常记录">🌅 日常记录</button>
            </div>
          </div>
          <div class="field">
            <label class="lbl" for="f-tags">标签（逗号分隔）</label>
            <input id="f-tags" type="text" placeholder="日常, 听歌" />
            <div class="chips" id="tag-chips"></div>
          </div>
        </div>

        <div class="field">
          <label class="lbl" for="f-desc">摘要（可选，留空自动提取正文前 60 字）</label>
          <input id="f-desc" type="text" placeholder="一句话概括这条随笔" />
        </div>

        <div class="checks">
          <label><input id="f-featured" type="checkbox" /> 设为精选（首页优先展示）</label>
          <label><input id="f-draft" type="checkbox" /> 存为草稿（构建时隐藏）</label>
        </div>

        <!-- 本地图片管理 -->
        <div class="field">
          <label class="lbl">配图（最多 9 张，支持拖拽本地图片、←/→ 调序、删除）</label>
          <div class="dropzone" id="img-drop">
            <p>📷 点击选择本地图片，或直接拖入图片</p>
            <small>新图片自动归档到 public/images/essays/，编辑时可保留或删改旧图</small>
            <input id="img-input" type="file" accept="image/*" multiple hidden />
          </div>
          <div class="previews" id="img-previews"></div>
        </div>

        <!-- 歌曲分享 -->
        <div class="music-box">
          <label class="music-toggle">
            <input id="m-enable" type="checkbox" />
            🎵 附带一首在线听的歌（七牛云空间 / B站 / 网易云 / 直链 / 本地 MP3）
          </label>
          <div class="music-body" id="m-body" hidden>
            <div class="field" id="qiniu-pick-wrap" hidden>
              <label class="lbl" for="m-qiniu-select">☁️ 从我的七牛云 music-self 空间快速选歌</label>
              <div class="inline-row">
                <select id="m-qiniu-select">
                  <option value="">-- 选择一首七牛云空间里的歌 --</option>
                </select>
                <button type="button" class="btn btn--sm" id="m-qiniu-apply">填入</button>
              </div>
            </div>

            <div class="field">
              <label class="lbl" for="m-paste">或粘贴任意歌曲链接（B站视频 / BV号 / 网易云单曲 / MP3直链）</label>
              <div class="inline-row">
                <input id="m-paste" type="text" placeholder="粘贴链接后自动识别，或点右侧按钮" />
                <button type="button" class="btn btn--sm" id="m-parse-btn">✨ 自动识别</button>
              </div>
              <div id="m-parse-msg" style="margin-top:5px;"></div>
            </div>

            <div class="mode-pills" id="m-modes">
              <button type="button" class="mode-pill is-active" data-mode="bili">B站 BV（免VIP）</button>
              <button type="button" class="mode-pill" data-mode="src">直链 / 七牛 / 本地 MP3</button>
              <button type="button" class="mode-pill" data-mode="netease">网易云单曲 ID</button>
            </div>

            <div class="row-2">
              <div class="field">
                <label class="lbl" for="m-title">歌名</label>
                <input id="m-title" type="text" placeholder="例如：圣诞结" />
              </div>
              <div class="field">
                <label class="lbl" for="m-artist">歌手 / UP主</label>
                <input id="m-artist" type="text" placeholder="例如：陈奕迅" />
              </div>
            </div>

            <div class="field" id="m-field-bili">
              <label class="lbl" for="m-bvid">B站 BV 号</label>
              <input id="m-bvid" type="text" placeholder="例如：BV1XR4y1q7su" />
            </div>

            <div class="field" id="m-field-src" hidden>
              <label class="lbl" for="m-src">音频直链 URL（或选本地 MP3）</label>
              <input id="m-src" type="text" placeholder="/qiniu-music/... 或 https://.../song.mp3" />
              <div class="inline-row" style="margin-top:7px;">
                <button type="button" class="btn btn--sm" id="m-audio-pick">📂 选择本地音频 (MP3/M4A)</button>
                <input id="m-audio-input" type="file" accept="audio/*" hidden />
                <span id="m-audio-name" class="hint">未选择本地文件</span>
              </div>
            </div>

            <div class="field" id="m-field-netease" hidden>
              <label class="lbl" for="m-netease">网易云单曲 ID</label>
              <input id="m-netease" type="text" placeholder="例如：186016" />
            </div>

            <div class="row-2">
              <div class="field">
                <label class="lbl" for="m-note">听歌感言（可选）</label>
                <input id="m-note" type="text" placeholder="一句话分享感受" />
              </div>
              <div class="field">
                <label class="lbl" for="m-cover">歌曲封面（留空自动用首张配图）</label>
                <div class="inline-row">
                  <input id="m-cover" type="text" placeholder="封面 URL 或选本地图" />
                  <button type="button" class="btn btn--sm" id="m-cover-pick">选图</button>
                  <input id="m-cover-input" type="file" accept="image/*" hidden />
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="actions">
          <button type="button" class="btn btn--primary" id="btn-save">✨ 发布新随笔</button>
          <span id="save-status" class="hint"></span>
        </div>

        <div class="toast" id="toast" hidden></div>
      </main>
    </div>
  </div>

  <!-- 删除确认框 -->
  <div class="modal" id="del-modal" hidden>
    <div class="modal__box">
      <h3 class="modal__title">确认删除这条随笔？</h3>
      <p class="modal__desc" id="del-desc"></p>
      <label style="display:flex;align-items:center;gap:8px;font-size:13px;color:var(--soft);cursor:pointer;">
        <input id="del-clean-media" type="checkbox" checked />
        同时清理仅被这条随笔使用的本地图片 / 音频文件
      </label>
      <div class="modal__ops">
        <button type="button" class="btn" id="del-cancel">取消</button>
        <button type="button" class="btn btn--danger" id="del-confirm">确认删除</button>
      </div>
    </div>
  </div>

  <script>
    const state = {
      essays: [],
      months: [],
      tags: [],
      qiniu: { domain: '', proxyPrefix: '/qiniu-music', tracks: [] },
      gitPending: [],
      // 筛选条件
      search: '',
      month: 'all',
      typeFilter: 'all',
      sortDesc: true,
      // 编辑状态（editingSlug 为 null 表示新建）
      editingSlug: null,
      existingCover: '',
      images: [], // { existing?: string, name?: string, dataUrl?: string }
      musicMode: 'bili',
      audioFile: null,
      coverFile: null,
      pendingDelete: null,
    };

    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

    function nowLocalInput() {
      const d = new Date();
      const pad = (n) => String(n).padStart(2, '0');
      return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }

    function previewSrc(pathOrData) {
      if (!pathOrData) return '';
      if (pathOrData.startsWith('data:') || /^https?:\/\//i.test(pathOrData)) return pathOrData;
      return '/local-public' + (pathOrData.startsWith('/') ? pathOrData : '/' + pathOrData);
    }

    function showToast(html, isErr = false) {
      const el = $('toast');
      el.hidden = false;
      el.classList.toggle('is-err', isErr);
      el.innerHTML = html;
    }

    function updateWordCount() {
      const t = $('f-body').value;
      const cn = (t.match(/[\u4e00-\u9fa5]/g) || []).length;
      const en = (t.match(/[A-Za-z0-9]+/g) || []).length;
      $('word-count').textContent = `${cn + en} 字`;
    }

    function updatePendingBadge() {
      const n = state.gitPending.length;
      const b = $('pending-badge');
      b.hidden = n === 0;
      b.textContent = `待推送变更：${n} 项`;
    }

    async function loadAll(keepSelection = true) {
      const res = await fetch('/api/essays');
      const data = await res.json();
      state.essays = data.essays || [];
      state.months = data.months || [];
      state.tags = data.tags || [];
      state.qiniu = data.qiniu || state.qiniu;
      state.gitPending = data.gitPending || [];

      $('total-count').textContent = `共 ${state.essays.length} 篇随笔`;
      updatePendingBadge();

      // 年月下拉
      const prevMonth = $('q-month').value || 'all';
      $('q-month').innerHTML = '<option value="all">📅 全部时间</option>' +
        state.months.map((m) => `<option value="${esc(m.key)}">${esc(m.label)}</option>`).join('');
      if ([...$('q-month').options].some((o) => o.value === prevMonth)) $('q-month').value = prevMonth;
      state.month = $('q-month').value;

      // 标签快选
      $('tag-chips').innerHTML = state.tags.map((t) => `<button type="button" class="chip" data-tag="${esc(t)}">#${esc(t)}</button>`).join('');
      $('tag-chips').querySelectorAll('.chip').forEach((btn) => {
        btn.addEventListener('click', () => {
          const cur = $('f-tags').value.split(/[,，]/).map((s) => s.trim()).filter(Boolean);
          if (!cur.includes(btn.dataset.tag)) cur.push(btn.dataset.tag);
          $('f-tags').value = cur.join(', ');
        });
      });

      // 七牛云歌单快选
      const qt = state.qiniu.tracks || [];
      $('qiniu-pick-wrap').hidden = qt.length === 0;
      $('m-qiniu-select').innerHTML = '<option value="">-- 选择一首七牛云空间里的歌 --</option>' +
        qt.map((t, idx) => `<option value="${idx}">${esc(t.name)} · ${esc(t.artist)}</option>`).join('');

      if (!keepSelection) enterCreateMode();
      renderTimeline();
    }

    function renderTimeline() {
      const q = state.search.trim().toLowerCase();
      let list = state.essays.filter((e) => {
        if (state.month !== 'all' && e.monthKey !== state.month) return false;
        if (state.typeFilter === 'photo' && !(e.images && e.images.length)) return false;
        if (state.typeFilter === 'music' && !e.music) return false;
        if (state.typeFilter === 'draft' && !e.draft) return false;
        if (q) {
          const hay = [
            e.title, e.body, e.mood, e.location,
            (e.tags || []).join(' '),
            e.music ? `${e.music.title || ''} ${e.music.artist || ''}` : '',
          ].join(' ').toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      list = [...list].sort((a, b) => state.sortDesc ? b.timestamp - a.timestamp : a.timestamp - b.timestamp);

      const wrap = $('timeline-scroll');
      if (!list.length) {
        wrap.innerHTML = '<p class="hint" style="text-align:center;padding:24px 0;">没有匹配的随笔记录</p>';
        return;
      }

      // 按年月分组
      const groups = new Map();
      for (const e of list) {
        if (!groups.has(e.monthKey)) groups.set(e.monthKey, { label: e.monthLabel, items: [] });
        groups.get(e.monthKey).items.push(e);
      }

      wrap.innerHTML = [...groups.values()].map((g) => `
        <section class="month-group">
          <div class="month-head">
            <span>${esc(g.label)}</span>
            <span>${g.items.length} 条</span>
          </div>
          <div class="timeline-list">
            ${g.items.map((e) => `
              <div class="e-item ${state.editingSlug === e.slug ? 'is-selected' : ''}" data-slug="${esc(e.slug)}">
                <div class="e-item__top">
                  <span class="e-item__date">${esc(e.pubDate)}</span>
                  <div class="e-item__ops">
                    <button type="button" class="btn btn--sm" data-act="edit" data-slug="${esc(e.slug)}">编辑</button>
                    <button type="button" class="btn btn--sm btn--danger" data-act="del" data-slug="${esc(e.slug)}">删</button>
                  </div>
                </div>
                <div class="e-item__title">${esc(e.title)}</div>
                <div class="e-item__excerpt">${esc(e.excerpt || '（无文字内容）')}</div>
                <div class="e-item__meta">
                  ${e.draft ? '<span class="mini-tag mini-tag--draft">草稿</span>' : ''}
                  ${e.mood ? `<span class="mini-tag mini-tag--mood">${esc(e.mood)}</span>` : ''}
                  ${e.images?.length ? `<span class="mini-tag">📷 ${e.images.length}</span>` : ''}
                  ${e.music ? `<span class="mini-tag">🎵 ${esc(e.music.title || '歌曲')}</span>` : ''}
                  ${(e.tags || []).slice(0, 2).map((t) => `<span class="mini-tag">#${esc(t)}</span>`).join('')}
                </div>
              </div>
            `).join('')}
          </div>
        </section>
      `).join('');

      wrap.querySelectorAll('.e-item').forEach((card) => {
        card.addEventListener('click', (ev) => {
          const btn = ev.target.closest('button[data-act]');
          const slug = card.dataset.slug;
          if (btn && btn.dataset.act === 'del') {
            ev.stopPropagation();
            openDeleteModal(slug);
            return;
          }
          enterEditMode(slug);
        });
      });
    }

    function setMusicMode(mode) {
      state.musicMode = mode;
      $('m-modes').querySelectorAll('.mode-pill').forEach((p) => {
        p.classList.toggle('is-active', p.dataset.mode === mode);
      });
      $('m-field-bili').hidden = mode !== 'bili';
      $('m-field-src').hidden = mode !== 'src';
      $('m-field-netease').hidden = mode !== 'netease';
    }

    function resetMusicForm() {
      $('m-enable').checked = false;
      $('m-body').hidden = true;
      $('m-paste').value = '';
      $('m-parse-msg').innerHTML = '';
      $('m-title').value = '';
      $('m-artist').value = '';
      $('m-bvid').value = '';
      $('m-src').value = '';
      $('m-netease').value = '';
      $('m-note').value = '';
      $('m-cover').value = '';
      $('m-audio-name').textContent = '未选择本地文件';
      state.audioFile = null;
      state.coverFile = null;
      setMusicMode('bili');
    }

    function enterCreateMode() {
      state.editingSlug = null;
      state.existingCover = '';
      state.images = [];
      $('editor-mode-label').textContent = '✨ 新建随笔';
      $('editor-slug-badge').hidden = true;
      $('btn-cancel-edit').hidden = true;
      $('btn-delete-cur').hidden = true;
      $('btn-save').textContent = '✨ 发布新随笔';

      $('f-pubdate').value = nowLocalInput();
      $('f-title').value = '';
      $('f-location').value = '';
      $('f-body').value = '';
      $('f-mood').value = '';
      $('f-tags').value = '';
      $('f-desc').value = '';
      $('f-featured').checked = false;
      $('f-draft').checked = false;
      resetMusicForm();
      renderPreviews();
      updateWordCount();
      renderTimeline();
    }

    function enterEditMode(slug) {
      const e = state.essays.find((x) => x.slug === slug);
      if (!e) return;
      state.editingSlug = slug;
      state.existingCover = e.cover || '';
      $('editor-mode-label').textContent = `✏️ 正在编辑`;
      $('editor-slug-badge').hidden = false;
      $('editor-slug-badge').textContent = e.file;
      $('btn-cancel-edit').hidden = false;
      $('btn-delete-cur').hidden = false;
      $('btn-save').textContent = '💾 保存修改';

      $('f-pubdate').value = e.pubDateInput || nowLocalInput();
      $('f-title').value = e.title || '';
      $('f-location').value = e.location || '';
      $('f-body').value = e.body || '';
      $('f-mood').value = e.mood || '';
      $('f-tags').value = (e.tags || []).join(', ');
      $('f-desc').value = e.description || '';
      $('f-featured').checked = !!e.featured;
      $('f-draft').checked = !!e.draft;

      state.images = (e.images || []).map((p) => ({ existing: p }));
      renderPreviews();

      resetMusicForm();
      if (e.music) {
        $('m-enable').checked = true;
        $('m-body').hidden = false;
        setMusicMode(e.music.mode || (e.music.src ? 'src' : e.music.neteaseId ? 'netease' : 'bili'));
        $('m-title').value = e.music.title || '';
        $('m-artist').value = e.music.artist || '';
        $('m-bvid').value = e.music.bvid || '';
        $('m-src').value = e.music.src || '';
        $('m-netease').value = e.music.neteaseId || '';
        $('m-note').value = e.music.note || '';
        $('m-cover').value = e.music.cover || '';
      }
      updateWordCount();
      renderTimeline();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }

    // 图片管理（调序 / 删除 / 拖拽上传）
    function renderPreviews() {
      const box = $('img-previews');
      box.innerHTML = state.images.map((img, i) => {
        const src = img.dataUrl ? img.dataUrl : previewSrc(img.existing);
        const label = img.dataUrl ? '新图' : '已存';
        return `
          <div class="thumb">
            <img src="${src}" alt="" />
            <span class="thumb__badge">${i + 1} · ${label}</span>
            <div class="thumb__bar">
              <div style="display:flex;gap:4px;">
                <button type="button" class="thumb__btn" data-mv="-1" data-idx="${i}" title="前移">←</button>
                <button type="button" class="thumb__btn" data-mv="1" data-idx="${i}" title="后移">→</button>
              </div>
              <button type="button" class="thumb__btn thumb__btn--del" data-rm="${i}" title="删除">×</button>
            </div>
          </div>
        `;
      }).join('');

      box.querySelectorAll('button[data-rm]').forEach((b) => {
        b.addEventListener('click', () => {
          state.images.splice(Number(b.dataset.rm), 1);
          renderPreviews();
        });
      });
      box.querySelectorAll('button[data-mv]').forEach((b) => {
        b.addEventListener('click', () => {
          const i = Number(b.dataset.idx);
          const j = i + Number(b.dataset.mv);
          if (j < 0 || j >= state.images.length) return;
          [state.images[i], state.images[j]] = [state.images[j], state.images[i]];
          renderPreviews();
        });
      });
    }

    function readAsDataUrl(file) {
      return new Promise((resolve, reject) => {
        const fr = new FileReader();
        fr.onload = () => resolve(fr.result);
        fr.onerror = reject;
        fr.readAsDataURL(file);
      });
    }

    async function addImages(fileList) {
      for (const file of [...fileList]) {
        if (!file.type.startsWith('image/')) continue;
        if (state.images.length >= 9) break;
        state.images.push({ name: file.name, dataUrl: await readAsDataUrl(file) });
      }
      renderPreviews();
    }

    const drop = $('img-drop');
    const imgInput = $('img-input');
    drop.addEventListener('click', () => imgInput.click());
    drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('is-over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('is-over'));
    drop.addEventListener('drop', (e) => { e.preventDefault(); drop.classList.remove('is-over'); addImages(e.dataTransfer.files); });
    imgInput.addEventListener('change', () => { addImages(imgInput.files); imgInput.value = ''; });

    // 删除弹窗
    function openDeleteModal(slug) {
      const e = state.essays.find((x) => x.slug === slug);
      if (!e) return;
      state.pendingDelete = e;
      $('del-desc').innerHTML = `即将删除 <strong>「${esc(e.title)}」</strong><br/>时间：${esc(e.pubDate)} · 文件：<code>${esc(e.file)}</code>`;
      $('del-clean-media').checked = true;
      $('del-modal').hidden = false;
    }

    $('del-cancel').addEventListener('click', () => { $('del-modal').hidden = true; state.pendingDelete = null; });
    $('del-modal').addEventListener('click', (ev) => { if (ev.target === $('del-modal')) { $('del-modal').hidden = true; state.pendingDelete = null; } });
    $('del-confirm').addEventListener('click', async () => {
      if (!state.pendingDelete) return;
      const slug = state.pendingDelete.slug;
      const cleanMedia = $('del-clean-media').checked;
      $('del-confirm').disabled = true;
      try {
        const res = await fetch(`/api/essays/${encodeURIComponent(slug)}`, {
          method: 'DELETE',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ cleanMedia }),
        });
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || '删除失败');
        $('del-modal').hidden = true;
        if (state.editingSlug === slug) enterCreateMode();
        const cleanedInfo = data.removedMedia?.length ? `，同时清理了 ${data.removedMedia.length} 个专属媒体文件` : '';
        showToast(`🗑️ 已删除随笔 <strong>「${esc(data.deletedTitle)}」</strong>${cleanedInfo}。如需同步到线上，请点击右上角「🚀 构建并推送上线」。`);
        await loadAll(true);
      } catch (err) {
        showToast(`删除失败：${esc(err.message)}`, true);
      } finally {
        $('del-confirm').disabled = false;
        state.pendingDelete = null;
      }
    });

    // 保存（新建或修改）
    $('btn-save').addEventListener('click', async () => {
      const body = $('f-body').value.trim();
      if (!body && state.images.length === 0 && !$('m-enable').checked) {
        alert('请至少写点文字、选一张图或分享一首歌哦！');
        return;
      }
      $('btn-save').disabled = true;
      $('save-status').textContent = '正在保存…';
      try {
        const tags = $('f-tags').value.split(/[,，]/).map((s) => s.trim()).filter(Boolean);
        const musicEnabled = $('m-enable').checked;
        const coverVal = $('m-cover').value.trim();
        const payload = {
          pubDate: $('f-pubdate').value.replace('T', ' '),
          title: $('f-title').value.trim(),
          description: $('f-desc').value.trim(),
          mood: $('f-mood').value.trim(),
          location: $('f-location').value.trim(),
          cover: state.existingCover,
          featured: $('f-featured').checked,
          draft: $('f-draft').checked,
          tags,
          body,
          images: state.images,
          music: musicEnabled ? {
            enabled: true,
            mode: state.musicMode,
            title: $('m-title').value.trim(),
            artist: $('m-artist').value.trim(),
            note: $('m-note').value.trim(),
            bvid: $('m-bvid').value.trim(),
            neteaseId: $('m-netease').value.trim(),
            src: $('m-src').value.trim(),
            audioFile: state.audioFile,
            coverUrl: coverVal.startsWith('[本地图片]') ? '' : coverVal,
            coverFile: state.coverFile,
          } : null,
        };

        const isEdit = !!state.editingSlug;
        const url = isEdit ? `/api/essays/${encodeURIComponent(state.editingSlug)}` : '/api/essays';
        const method = isEdit ? 'PUT' : 'POST';
        const res = await fetch(url, {
          method,
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || '保存失败');

        await loadAll(true);
        if (isEdit) {
          enterEditMode(data.essay.slug);
          showToast(`✅ 已更新随笔 <strong>「${esc(data.essay.title)}」</strong>（${esc(data.essay.pubDate)}）。点右上角「🚀 构建并推送上线」即可发布。`);
        } else {
          enterEditMode(data.essay.slug);
          showToast(`🎉 新随笔 <strong>「${esc(data.essay.title)}」</strong> 已保存到 <code>${esc(data.essay.relPath)}</code>！可继续微调，或点右上角「🚀 构建并推送上线」。`);
        }
        $('save-status').textContent = '已保存';
      } catch (err) {
        showToast(`保存失败：${esc(err.message)}`, true);
        $('save-status').textContent = '';
      } finally {
        $('btn-save').disabled = false;
      }
    });

    // 构建并推送
    $('btn-push-top').addEventListener('click', async () => {
      $('btn-push-top').disabled = true;
      showToast('⏳ 正在执行 <code>npm run build</code> 并推送随笔变更到 GitHub，请稍候…');
      try {
        const res = await fetch('/api/git-push', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ note: '' }),
        });
        const data = await res.json();
        if (data.gitPending) { state.gitPending = data.gitPending; updatePendingBadge(); }
        showToast(
          `<div><strong>${data.ok ? '🎉 ' + esc(data.message) : '⚠ ' + esc(data.error)}</strong></div>` +
          (data.log ? `<pre class="log">${esc(data.log)}</pre>` : ''),
          !data.ok
        );
      } catch (err) {
        showToast(`推送出错：${esc(err.message)}`, true);
      } finally {
        $('btn-push-top').disabled = false;
      }
    });

    // 控件事件
    $('btn-new-top').addEventListener('click', enterCreateMode);
    $('btn-cancel-edit').addEventListener('click', enterCreateMode);
    $('btn-delete-cur').addEventListener('click', () => { if (state.editingSlug) openDeleteModal(state.editingSlug); });
    $('btn-now').addEventListener('click', () => { $('f-pubdate').value = nowLocalInput(); });
    $('f-body').addEventListener('input', updateWordCount);

    $('q-search').addEventListener('input', (e) => { state.search = e.target.value; renderTimeline(); });
    $('q-month').addEventListener('change', (e) => { state.month = e.target.value; renderTimeline(); });
    $('q-sort').addEventListener('click', () => {
      state.sortDesc = !state.sortDesc;
      $('q-sort').textContent = state.sortDesc ? '↓ 最新' : '↑ 最早';
      renderTimeline();
    });
    $('q-types').querySelectorAll('.pill').forEach((p) => {
      p.addEventListener('click', () => {
        state.typeFilter = p.dataset.type;
        $('q-types').querySelectorAll('.pill').forEach((x) => x.classList.toggle('is-active', x === p));
        renderTimeline();
      });
    });

    $('mood-chips').querySelectorAll('.chip').forEach((c) => {
      c.addEventListener('click', () => { $('f-mood').value = c.dataset.mood; });
    });

    $('m-enable').addEventListener('change', (e) => { $('m-body').hidden = !e.target.checked; });
    $('m-modes').querySelectorAll('.mode-pill').forEach((p) => {
      p.addEventListener('click', () => setMusicMode(p.dataset.mode));
    });

    // 七牛云空间快选填歌
    $('m-qiniu-apply').addEventListener('click', () => {
      const idx = $('m-qiniu-select').value;
      if (idx === '') return;
      const t = (state.qiniu.tracks || [])[Number(idx)];
      if (!t) return;
      setMusicMode('src');
      $('m-title').value = t.name || '';
      $('m-artist').value = t.artist || '';
      const prefix = (state.qiniu.proxyPrefix || '/qiniu-music').replace(/\/+$/, '');
      const encKey = String(t.key || '').split('/').map(encodeURIComponent).join('/');
      $('m-src').value = `${prefix}/${encKey}`;
      if (t.picKey) {
        const encPic = String(t.picKey).split('/').map(encodeURIComponent).join('/');
        $('m-cover').value = `${prefix}/${encPic}`;
      }
      $('m-parse-msg').innerHTML = `<span class="badge-ok">✓ 已选用七牛云曲目：${esc(t.name)} · ${esc(t.artist)}（线上 HTTPS 自动代理播放）</span>`;
    });

    // 链接智能解析
    async function parseLink() {
      const raw = $('m-paste').value.trim();
      if (!raw) return;
      $('m-parse-msg').innerHTML = '<span class="hint">正在识别链接…</span>';
      try {
        const res = await fetch('/api/parse-music', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url: raw }),
        });
        const data = await res.json();
        if (!data.ok) {
          $('m-parse-msg').innerHTML = `<span class="badge-err">⚠ ${esc(data.error)}</span>`;
          return;
        }
        setMusicMode(data.mode);
        if (data.bvid) $('m-bvid').value = data.bvid;
        if (data.neteaseId) $('m-netease').value = data.neteaseId;
        if (data.src) $('m-src').value = data.src;
        if (data.title && !$('m-title').value.trim()) $('m-title').value = data.title;
        if (data.artist && !$('m-artist').value.trim()) $('m-artist').value = data.artist;
        if (data.cover && !$('m-cover').value.trim()) $('m-cover').value = data.cover;
        const label = data.mode === 'bili' ? 'B站视频' : data.mode === 'netease' ? '网易云单曲' : '音频直链';
        $('m-parse-msg').innerHTML = `<span class="badge-ok">✓ 已识别为【${label}】${data.title ? '：' + esc(data.title) : ''}</span>`;
      } catch (err) {
        $('m-parse-msg').innerHTML = `<span class="badge-err">解析出错：${esc(err.message)}</span>`;
      }
    }
    $('m-parse-btn').addEventListener('click', parseLink);
    $('m-paste').addEventListener('paste', () => setTimeout(parseLink, 60));

    $('m-audio-pick').addEventListener('click', () => $('m-audio-input').click());
    $('m-audio-input').addEventListener('change', async () => {
      const f = $('m-audio-input').files[0];
      if (!f) return;
      state.audioFile = { name: f.name, dataUrl: await readAsDataUrl(f) };
      $('m-audio-name').textContent = `已选择：${f.name} (${(f.size / 1024 / 1024).toFixed(2)} MB)`;
      if (!$('m-title').value.trim()) $('m-title').value = f.name.replace(/\.[^.]+$/, '');
    });

    $('m-cover-pick').addEventListener('click', () => $('m-cover-input').click());
    $('m-cover-input').addEventListener('change', async () => {
      const f = $('m-cover-input').files[0];
      if (!f) return;
      state.coverFile = { name: f.name, dataUrl: await readAsDataUrl(f) };
      $('m-cover').value = `[本地图片] ${f.name}`;
    });

    // 启动初始化
    enterCreateMode();
    loadAll(true);
  </script>
</body>
</html>
"""


class StudioHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        pass

    def send_json(self, obj: dict, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8")) if raw else {}

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/essays":
            self.send_json(api_list_essays())
            return

        if path.startswith("/api/essays/"):
            slug = urllib.parse.unquote(path[len("/api/essays/"):]).strip("/")
            try:
                p = validate_slug(slug)
                if not p.exists():
                    self.send_json({"ok": False, "error": "随笔不存在"}, status=404)
                    return
                self.send_json({"ok": True, "essay": parse_essay_file(p)})
            except Exception as exc:
                self.send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path.startswith("/local-public/"):
            rel = urllib.parse.unquote(path[len("/local-public/"):]).lstrip("/")
            fs_path = (PUBLIC_DIR / rel).resolve()
            if not str(fs_path).startswith(str(PUBLIC_DIR.resolve())) or not fs_path.is_file():
                self.send_error(404)
                return
            mime, _ = mimetypes.guess_type(str(fs_path))
            raw = fs_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        self.send_error(404)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        try:
            payload = self.read_json()
            if path == "/api/essays":
                self.send_json(save_essay(payload, existing_slug=None))
            elif path == "/api/parse-music":
                self.send_json(parse_music_link(str(payload.get("url", ""))))
            elif path == "/api/git-push":
                self.send_json(run_build_and_push(str(payload.get("note", ""))))
            else:
                self.send_error(404)
        except Exception as exc:
            self.send_json({"ok": False, "error": str(exc)}, status=400)

    def do_PUT(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if not path.startswith("/api/essays/"):
            self.send_error(404)
            return
        slug = urllib.parse.unquote(path[len("/api/essays/"):]).strip("/")
        try:
            payload = self.read_json()
            self.send_json(save_essay(payload, existing_slug=slug))
        except Exception as exc:
            self.send_json({"ok": False, "error": str(exc)}, status=400)

    def do_DELETE(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if not path.startswith("/api/essays/"):
            self.send_error(404)
            return
        slug = urllib.parse.unquote(path[len("/api/essays/"):]).strip("/")
        try:
            payload = self.read_json()
            clean_media = bool(payload.get("cleanMedia", True))
            self.send_json(delete_essay(slug, clean_media=clean_media))
        except Exception as exc:
            self.send_json({"ok": False, "error": str(exc)}, status=400)


def pick_port(preferred: int = 4322) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return preferred


def main() -> None:
    parser = argparse.ArgumentParser(description="雪上加霜 · 随笔管理台（增删改查）")
    parser.add_argument("--port", type=int, default=4322, help="监听端口（默认 4322）")
    parser.add_argument("--no-open", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args()

    port = pick_port(args.port)
    url = f"http://127.0.0.1:{port}"
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), StudioHandler)
    print(f"\n  ✨ 雪上加霜 · 随笔管理台已启动：{url}")
    print("  支持基于时间的随笔增 / 删 / 改 / 查与一键推送，按 Ctrl+C 退出\n", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出随笔管理台。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
