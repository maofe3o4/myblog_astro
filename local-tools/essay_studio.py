#!/usr/bin/env python3
"""
雪上加霜 · 本地随笔发布台 (Local Moments Composer)
零外部依赖（仅用 Python 标准库），在浏览器中可视化撰写朋友圈式随笔：
  - 点击或拖拽选择本地图片 → 自动保存到 public/images/essays/
  - 粘贴 B站 / 网易云 / 直链 URL 自动解析歌曲信息，或直接选择本地 MP3/M4A 音频
  - 一键生成 Markdown 随笔到 src/content/blog/essays/
  - 可选一键构建并推送到 GitHub (orgin main)

用法：
  python local-tools/essay_studio.py
  或双击根目录「写随笔.bat」/ 运行 npm run essay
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
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

ROOT = pathlib.Path(__file__).resolve().parent.parent
ESSAYS_DIR = ROOT / "src" / "content" / "blog" / "essays"
IMG_DIR = ROOT / "public" / "images" / "essays"
AUDIO_DIR = ROOT / "public" / "audio" / "essays"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def yaml_quote(val: str) -> str:
    """Safely quote a single-line YAML string."""
    s = val.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", " ").strip()
    return f'"{s}"'


def safe_slug(raw: str, dt: datetime.datetime) -> str:
    """Build a clean ASCII/Chinese filename slug."""
    s = raw.strip()
    s = re.sub(r'[\\/:*?"<>|\s]+', "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-.")
    if not s:
        s = dt.strftime("moment-%Y%m%d-%H%M")
    return s[:64]


def decode_data_url(data_url: str, fallback_name: str = "file.bin") -> tuple[bytes, str]:
    """Decode base64 data URL -> (raw_bytes, ext_without_dot)."""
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

    # Extract URL if user pasted share text like "【xxx】 https://b23.tv/xxxx"
    url_match = re.search(r"https?://[^\s<>\"']+", text)
    target = url_match.group(0) if url_match else text

    # Resolve short links (b23.tv / 163cn.tv)
    if any(host in target.lower() for host in ("b23.tv", "163cn.tv", "163cn.link")):
        target = resolve_redirect(target)

    # 1) Bilibili BV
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

    # 2) Netease Cloud Music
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

    # 3) Direct audio URL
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

    return {"ok": False, "error": "未能识别该链接：请粘贴 B 站链接 / BV 号、网易云单曲链接，或 .mp3/.m4a 直链"}


def list_existing_essays() -> dict:
    ESSAYS_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    tags_set = set()
    for p in sorted(ESSAYS_DIR.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            content = p.read_text(encoding="utf-8")
        except Exception:
            continue
        fm = ""
        m = re.match(r"^---\s*\n([\s\S]*?)\n---", content)
        if m:
            fm = m.group(1)
        title_m = re.search(r"^title:\s*(.+)$", fm, re.M)
        date_m = re.search(r"^pubDate:\s*(.+)$", fm, re.M)
        mood_m = re.search(r"^mood:\s*(.+)$", fm, re.M)
        tags_m = re.search(r"^tags:\s*\[([^\]]*)\]", fm, re.M)
        if tags_m:
            for t in tags_m.group(1).split(","):
                t = t.strip().strip("'\"")
                if t:
                    tags_set.add(t)
        items.append({
            "file": p.name,
            "slug": p.stem,
            "title": (title_m.group(1).strip().strip("'\"") if title_m else p.stem),
            "pubDate": (date_m.group(1).strip().strip("'\"") if date_m else ""),
            "mood": (mood_m.group(1).strip().strip("'\"") if mood_m else ""),
            "hasImages": bool(re.search(r"^images:", fm, re.M)),
            "hasMusic": bool(re.search(r"^music:", fm, re.M)),
        })
    default_tags = ["日常", "听歌", "随想", "读书", "摄影", "折腾"]
    all_tags = list(dict.fromkeys(list(sorted(tags_set)) + default_tags))
    return {"essays": items[:15], "tags": all_tags}


def publish_essay(payload: dict) -> dict:
    now = datetime.datetime.now()
    pub_date = (payload.get("pubDate") or "").strip() or now.strftime("%Y-%m-%d %H:%M")
    body = (payload.get("body") or "").strip()
    title = (payload.get("title") or "").strip()
    if not title:
        first_line = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
        first_line = re.sub(r"^[#>*\-\s]+", "", first_line)
        title = (first_line[:24] + ("…" if len(first_line) > 24 else "")) if first_line else now.strftime("%Y年%m月%d日随笔")

    desc = (payload.get("description") or "").strip()
    if not desc and body:
        plain = re.sub(r"[#>*`\[\]()!]", "", body).replace("\n", " ").strip()
        desc = plain[:60] + ("…" if len(plain) > 60 else "")

    mood = (payload.get("mood") or "").strip()
    location = (payload.get("location") or "").strip()
    tags = [str(t).strip() for t in (payload.get("tags") or []) if str(t).strip()]

    custom_slug = (payload.get("slug") or "").strip()
    base_slug = safe_slug(custom_slug or f"{now.strftime('%Y%m%d')}-{title}", now)

    ESSAYS_DIR.mkdir(parents=True, exist_ok=True)
    md_path = ESSAYS_DIR / f"{base_slug}.md"
    suffix = 2
    while md_path.exists():
        md_path = ESSAYS_DIR / f"{base_slug}-{suffix}.md"
        suffix += 1
    final_slug = md_path.stem

    created_rel: list[str] = []

    # Save uploaded local images
    saved_images: list[str] = []
    images_in = payload.get("images") or []
    if images_in:
        IMG_DIR.mkdir(parents=True, exist_ok=True)
        for idx, item in enumerate(images_in[:9], 1):
            if isinstance(item, dict) and item.get("dataUrl"):
                raw, ext = decode_data_url(item["dataUrl"], item.get("name", f"img-{idx}.jpg"))
                img_name = f"{final_slug}-{idx}.{ext}"
                img_path = IMG_DIR / img_name
                img_path.write_bytes(raw)
                saved_images.append(f"/images/essays/{img_name}")
                created_rel.append(f"public/images/essays/{img_name}")
            elif isinstance(item, dict) and item.get("url"):
                saved_images.append(str(item["url"]).strip())

    # Process music section
    music_in = payload.get("music")
    music_yaml: list[str] = []
    if isinstance(music_in, dict) and music_in.get("enabled"):
        m_title = (music_in.get("title") or "").strip() or "正在听的歌"
        m_artist = (music_in.get("artist") or "").strip()
        m_note = (music_in.get("note") or "").strip()
        m_mode = (music_in.get("mode") or "bili").strip()
        m_cover = (music_in.get("coverUrl") or "").strip()

        # Optional local cover upload
        cover_file = music_in.get("coverFile")
        if isinstance(cover_file, dict) and cover_file.get("dataUrl"):
            IMG_DIR.mkdir(parents=True, exist_ok=True)
            raw, ext = decode_data_url(cover_file["dataUrl"], cover_file.get("name", "cover.jpg"))
            c_name = f"{final_slug}-cover.{ext}"
            (IMG_DIR / c_name).write_bytes(raw)
            m_cover = f"/images/essays/{c_name}"
            created_rel.append(f"public/images/essays/{c_name}")
        elif not m_cover and saved_images:
            m_cover = saved_images[0]

        m_src = (music_in.get("src") or "").strip()
        audio_file = music_in.get("audioFile")
        if isinstance(audio_file, dict) and audio_file.get("dataUrl"):
            AUDIO_DIR.mkdir(parents=True, exist_ok=True)
            raw, ext = decode_data_url(audio_file["dataUrl"], audio_file.get("name", "song.mp3"))
            a_name = f"{final_slug}.{ext}"
            (AUDIO_DIR / a_name).write_bytes(raw)
            m_src = f"/audio/essays/{a_name}"
            m_mode = "src"
            created_rel.append(f"public/audio/essays/{a_name}")

        m_netease = (music_in.get("neteaseId") or "").strip()
        m_bvid = (music_in.get("bvid") or "").strip()

        music_yaml.append("music:")
        music_yaml.append(f"  title: {yaml_quote(m_title)}")
        if m_artist:
            music_yaml.append(f"  artist: {yaml_quote(m_artist)}")
        if m_cover:
            music_yaml.append(f"  cover: {yaml_quote(m_cover)}")
        if m_mode == "src" and m_src:
            music_yaml.append(f"  src: {yaml_quote(m_src)}")
        elif m_mode == "netease" and m_netease:
            music_yaml.append(f"  neteaseId: {yaml_quote(m_netease)}")
        elif m_mode == "bili" and m_bvid:
            music_yaml.append(f"  bvid: {yaml_quote(m_bvid)}")
        elif m_src:
            music_yaml.append(f"  src: {yaml_quote(m_src)}")
        elif m_netease:
            music_yaml.append(f"  neteaseId: {yaml_quote(m_netease)}")
        elif m_bvid:
            music_yaml.append(f"  bvid: {yaml_quote(m_bvid)}")
        if m_note:
            music_yaml.append(f"  note: {yaml_quote(m_note)}")

    # Assemble Markdown file
    lines = [
        "---",
        f"title: {yaml_quote(title)}",
    ]
    if desc:
        lines.append(f"description: {yaml_quote(desc)}")
    lines.append(f"pubDate: {pub_date}")
    lines.append("type: essay")
    if mood:
        lines.append(f"mood: {yaml_quote(mood)}")
    if location:
        lines.append(f"location: {yaml_quote(location)}")
    if saved_images:
        lines.append("images:")
        for img in saved_images:
            lines.append(f"  - {img}")
    if music_yaml:
        lines.extend(music_yaml)
    if tags:
        quoted_tags = ", ".join(yaml_quote(t) for t in tags)
        lines.append(f"tags: [{quoted_tags}]")
    lines.append("---")
    lines.append("")
    lines.append(body or "记录一个此刻的瞬间。")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    rel_md = f"src/content/blog/essays/{md_path.name}"
    created_rel.insert(0, rel_md)

    return {
        "ok": True,
        "slug": final_slug,
        "title": title,
        "filePath": str(md_path),
        "relPath": rel_md,
        "createdFiles": created_rel,
        "urlPath": f"/blog/essays/{final_slug}/",
    }


def run_build_and_push(files: list[str], title: str) -> dict:
    """Safely build and commit/push ONLY the newly created essay files."""
    if not files:
        return {"ok": False, "error": "没有待提交的文件"}

    # Security check: only allow paths under essays / public images & audio
    safe_files = []
    for f in files:
        norm = f.replace("\\", "/").lstrip("/")
        if norm.startswith(("src/content/blog/essays/", "public/images/essays/", "public/audio/essays/")):
            safe_files.append(norm)
    if not safe_files:
        return {"ok": False, "error": "文件路径校验未通过"}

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

    rc, out = run_cmd(["git", "add", "--", *safe_files])
    logs.append("$ git add " + " ".join(safe_files) + "\n" + out)
    if rc != 0:
        return {"ok": False, "error": "git add 失败", "log": "\n".join(logs)}

    msg = f"feat(essay): 发布随笔「{title}」 / Publish essay moment"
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
                "error": "本地已构建并提交成功，但推送到 GitHub 连接失败（网络波动），可稍后手动执行 git push orgin main",
                "log": "\n".join(logs),
            }

    return {"ok": True, "message": "构建并推送到 GitHub 成功！Vercel 将自动更新线上站点。", "log": "\n".join(logs)}


HTML_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>雪上加霜 · 随笔发布台</title>
  <style>
    :root {
      --bg: #f6f8fc;
      --card: rgba(255, 255, 255, 0.86);
      --surface: #f0f4fa;
      --border: rgba(23, 35, 62, 0.10);
      --text: #1c2434;
      --soft: #4e5b73;
      --muted: #7f8ca4;
      --brand: #3b82f6;
      --brand-soft: rgba(59, 130, 246, 0.10);
      --pink: #e1658c;
      --green: #10b981;
      --radius: 18px;
      --shadow: 0 12px 32px rgba(23, 35, 62, 0.08);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      color: var(--text);
      background:
        radial-gradient(circle at 12% 10%, rgba(59, 130, 246, 0.14), transparent 36%),
        radial-gradient(circle at 88% 18%, rgba(225, 101, 140, 0.11), transparent 34%),
        var(--bg);
      min-height: 100vh;
      padding: 24px 16px 56px;
    }
    .wrap { max-width: 1040px; margin: 0 auto; }
    .topbar {
      display: flex; align-items: center; justify-content: space-between; gap: 16px;
      padding: 14px 20px; border-radius: 999px; margin-bottom: 22px;
      background: var(--card); backdrop-filter: blur(16px); border: 1px solid var(--border);
      box-shadow: var(--shadow);
    }
    .brand { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 16px; }
    .brand-dot {
      width: 12px; height: 12px; border-radius: 50%;
      background: linear-gradient(135deg, var(--brand), var(--pink));
    }
    .top-hint { font-size: 13px; color: var(--muted); }
    .grid { display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(260px, 0.75fr); gap: 20px; align-items: start; }
    @media (max-width: 860px) { .grid { grid-template-columns: 1fr; } }

    .card {
      background: var(--card); backdrop-filter: blur(18px);
      border: 1px solid var(--border); border-radius: var(--radius);
      padding: 22px 24px; box-shadow: var(--shadow);
    }
    .section-title {
      font-size: 14px; font-weight: 700; color: var(--soft);
      margin: 0 0 12px; display: flex; align-items: center; justify-content: space-between;
    }
    .field { margin-bottom: 16px; }
    label.lbl { display: block; font-size: 13px; font-weight: 600; color: var(--soft); margin-bottom: 6px; }
    input[type="text"], input[type="url"], textarea {
      width: 100%; font: inherit; font-size: 14px; color: var(--text);
      background: #fff; border: 1px solid var(--border); border-radius: 12px;
      padding: 10px 13px; outline: none; transition: border-color 180ms, box-shadow 180ms;
    }
    input:focus, textarea:focus {
      border-color: var(--brand); box-shadow: 0 0 0 3px var(--brand-soft);
    }
    textarea { min-height: 135px; resize: vertical; line-height: 1.68; }
    .row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    @media (max-width: 560px) { .row-2 { grid-template-columns: 1fr; } }

    .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 7px; }
    .chip {
      border: 1px solid var(--border); background: var(--surface); color: var(--soft);
      border-radius: 999px; padding: 4px 11px; font-size: 12px; cursor: pointer;
      transition: all 150ms;
    }
    .chip:hover, .chip.is-on {
      background: var(--brand-soft); color: var(--brand); border-color: rgba(59, 130, 246, 0.35);
    }

    /* 图片拖拽区 */
    .dropzone {
      border: 1.5px dashed rgba(59, 130, 246, 0.38); border-radius: 14px;
      background: rgba(59, 130, 246, 0.03); padding: 18px; text-align: center;
      cursor: pointer; transition: all 180ms;
    }
    .dropzone:hover, .dropzone.is-over {
      border-color: var(--brand); background: var(--brand-soft);
    }
    .dropzone p { margin: 0; font-size: 13px; color: var(--soft); }
    .dropzone small { color: var(--muted); font-size: 12px; }
    .previews {
      display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-top: 12px;
    }
    .thumb {
      position: relative; aspect-ratio: 4/3; border-radius: 10px; overflow: hidden;
      border: 1px solid var(--border); background: #fff;
    }
    .thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
    .thumb button {
      position: absolute; top: 6px; right: 6px; width: 24px; height: 24px;
      border-radius: 50%; border: none; background: rgba(15, 23, 42, 0.72);
      color: #fff; font-size: 13px; cursor: pointer; display: grid; place-items: center;
    }
    .thumb button:hover { background: #ef4444; }

    /* 歌曲区 */
    .music-box {
      border: 1px solid var(--border); border-radius: 14px; padding: 14px 16px;
      background: rgba(240, 244, 250, 0.55); margin-bottom: 16px;
    }
    .music-toggle { display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 14px; cursor: pointer; }
    .music-body { margin-top: 12px; }
    .music-body[hidden] { display: none; }
    .parse-row { display: flex; gap: 8px; }
    .parse-row input { flex: 1; }
    .btn {
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
      border: 1px solid var(--border); background: #fff; color: var(--text);
      padding: 9px 15px; border-radius: 12px; font: inherit; font-size: 13px; font-weight: 600;
      cursor: pointer; transition: all 160ms; white-space: nowrap;
    }
    .btn:hover { border-color: var(--brand); color: var(--brand); }
    .btn:disabled { opacity: 0.55; cursor: not-allowed; }
    .btn--primary {
      background: linear-gradient(135deg, #4b90ff, #2563eb); color: #fff; border: none;
      box-shadow: 0 6px 18px rgba(37, 99, 235, 0.25); padding: 11px 22px; font-size: 14px;
    }
    .btn--primary:hover { filter: brightness(1.05); color: #fff; }
    .btn--green {
      background: linear-gradient(135deg, #10b981, #059669); color: #fff; border: none;
    }
    .btn--green:hover { filter: brightness(1.05); color: #fff; }

    .mode-pills { display: flex; gap: 6px; margin: 10px 0 12px; flex-wrap: wrap; }
    .mode-pill {
      padding: 5px 12px; border-radius: 999px; font-size: 12px; font-weight: 600;
      border: 1px solid var(--border); background: #fff; color: var(--soft); cursor: pointer;
    }
    .mode-pill.is-active { background: var(--brand); color: #fff; border-color: var(--brand); }

    .audio-file-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 8px; }
    .badge-ok { font-size: 12px; color: var(--green); font-weight: 600; }
    .badge-err { font-size: 12px; color: #ef4444; font-weight: 600; }

    .actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 18px; }
    .result-box {
      margin-top: 16px; padding: 14px 16px; border-radius: 14px;
      background: rgba(16, 185, 129, 0.08); border: 1px solid rgba(16, 185, 129, 0.28);
      font-size: 13px; line-height: 1.65;
    }
    .result-box[hidden] { display: none; }
    .result-box code {
      background: rgba(255, 255, 255, 0.8); padding: 2px 6px; border-radius: 6px; font-size: 12px;
    }
    pre.log {
      margin: 10px 0 0; padding: 10px 12px; border-radius: 10px; background: #141923;
      color: #d6e1f2; font-size: 12px; overflow-x: auto; max-height: 220px; white-space: pre-wrap;
    }

    /* 右侧已有随笔 */
    .recent-list { display: flex; flex-direction: column; gap: 8px; }
    .recent-item {
      padding: 10px 12px; border-radius: 12px; background: var(--surface);
      border: 1px solid transparent; font-size: 13px;
    }
    .recent-item__t { font-weight: 600; color: var(--text); margin-bottom: 3px; }
    .recent-item__m { font-size: 11.5px; color: var(--muted); display: flex; gap: 6px; flex-wrap: wrap; }
    .guide-box { margin-top: 16px; font-size: 12.5px; color: var(--soft); line-height: 1.7; }
    .guide-box ul { padding-left: 18px; margin: 6px 0 0; }
  </style>
</head>
<body>
  <div class="wrap">
    <header class="topbar">
      <div class="brand"><span class="brand-dot"></span>雪上加霜 · 朋友圈随笔发布台</div>
      <span class="top-hint">选本地图片 + 粘歌曲链接 → 一键生成随笔</span>
    </header>

    <div class="grid">
      <main class="card">
        <div class="field">
          <label class="lbl" for="f-body">此刻想说的话（支持 Markdown，可直接写碎碎念）</label>
          <textarea id="f-body" placeholder="像发朋友圈一样写几句就好…"></textarea>
        </div>

        <div class="row-2">
          <div class="field">
            <label class="lbl" for="f-title">标题（可留空，自动取第一句话）</label>
            <input id="f-title" type="text" placeholder="例如：今晚的晚风很舒服" />
          </div>
          <div class="field">
            <label class="lbl" for="f-location">地点（可选）</label>
            <input id="f-location" type="text" placeholder="例如：窗边桌前 / 图书馆" />
          </div>
        </div>

        <div class="row-2">
          <div class="field">
            <label class="lbl" for="f-mood">心情胶囊（点选或手填）</label>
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
            <label class="lbl" for="f-tags">标签（逗号分隔，可点击下方快速添加）</label>
            <input id="f-tags" type="text" placeholder="日常, 听歌" />
            <div class="chips" id="tag-chips"></div>
          </div>
        </div>

        <!-- 本地图片选择 -->
        <div class="field">
          <label class="lbl">配图（最多 9 张，点击或直接拖入本地图片，自动归档到 public/images/essays/）</label>
          <div class="dropzone" id="img-drop">
            <p>📷 点击选择本地图片，或把图片拖拽到这里</p>
            <small>支持 JPG / PNG / WebP / GIF，自动生成 1/2/3 列朋友圈九宫格</small>
            <input id="img-input" type="file" accept="image/*" multiple hidden />
          </div>
          <div class="previews" id="img-previews"></div>
        </div>

        <!-- 歌曲分享 -->
        <div class="music-box">
          <label class="music-toggle">
            <input id="m-enable" type="checkbox" />
            🎵 附带一首在线听的歌（支持 B站 / 网易云 / 音频直链 / 本地 MP3）
          </label>
          <div class="music-body" id="m-body" hidden>
            <div class="field">
              <label class="lbl" for="m-paste">粘贴任意歌曲链接（B站视频链接 / BV号 / 网易云单曲链接 / MP3直链）</label>
              <div class="parse-row">
                <input id="m-paste" type="text" placeholder="直接粘贴链接，例如 https://www.bilibili.com/video/BV... 或网易云分享链接" />
                <button type="button" class="btn" id="m-parse-btn">✨ 自动识别</button>
              </div>
              <div id="m-parse-msg" style="margin-top:6px;"></div>
            </div>

            <div class="mode-pills" id="m-modes">
              <button type="button" class="mode-pill is-active" data-mode="bili">B站 BV（免VIP）</button>
              <button type="button" class="mode-pill" data-mode="src">直链 / 本地 MP3（最稳）</button>
              <button type="button" class="mode-pill" data-mode="netease">网易云单曲 ID</button>
            </div>

            <div class="row-2">
              <div class="field">
                <label class="lbl" for="m-title">歌名</label>
                <input id="m-title" type="text" placeholder="例如：鱼仔" />
              </div>
              <div class="field">
                <label class="lbl" for="m-artist">歌手 / UP主</label>
                <input id="m-artist" type="text" placeholder="例如：卢广仲" />
              </div>
            </div>

            <div class="field" id="m-field-bili">
              <label class="lbl" for="m-bvid">B站 BV 号</label>
              <input id="m-bvid" type="text" placeholder="例如：BV1XR4y1q7su" />
            </div>

            <div class="field" id="m-field-src" hidden>
              <label class="lbl" for="m-src">音频直链 URL（或直接选择下方本地音频文件）</label>
              <input id="m-src" type="text" placeholder="https://.../song.mp3 或上传本地 MP3" />
              <div class="audio-file-row">
                <button type="button" class="btn" id="m-audio-pick">📂 选择本地音频 (MP3/M4A)</button>
                <input id="m-audio-input" type="file" accept="audio/*" hidden />
                <span id="m-audio-name" class="top-hint">未选择本地文件（将使用上方直链）</span>
              </div>
            </div>

            <div class="field" id="m-field-netease" hidden>
              <label class="lbl" for="m-netease">网易云单曲 ID</label>
              <input id="m-netease" type="text" placeholder="例如：186016" />
            </div>

            <div class="row-2">
              <div class="field">
                <label class="lbl" for="m-note">听歌感言（可选）</label>
                <input id="m-note" type="text" placeholder="例如：适合下雨天单曲循环" />
              </div>
              <div class="field">
                <label class="lbl" for="m-cover">歌曲封面（留空则自动用第一张配图）</label>
                <div class="parse-row">
                  <input id="m-cover" type="text" placeholder="封面 URL 或选本地图" />
                  <button type="button" class="btn" id="m-cover-pick">选图</button>
                  <input id="m-cover-input" type="file" accept="image/*" hidden />
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="actions">
          <button type="button" class="btn btn--primary" id="btn-publish">✨ 保存为随笔</button>
          <button type="button" class="btn btn--green" id="btn-push" hidden>🚀 构建并推送到 GitHub</button>
          <span id="pub-status" class="top-hint"></span>
        </div>

        <div class="result-box" id="result-box" hidden></div>
      </main>

      <aside class="card">
        <h2 class="section-title">最近发布的随笔 <span id="recent-count"></span></h2>
        <div class="recent-list" id="recent-list">加载中…</div>
        <div class="guide-box">
          <strong>💡 使用小贴士</strong>
          <ul>
            <li><b>找歌最省心：</b>在 B 站找到你想分享的歌（MV / 纯享版 / Live），直接复制网址粘贴点「自动识别」，免 VIP 且能自动带出歌名与封面。</li>
            <li><b>本地 MP3 听歌：</b>也可以切到「直链 / 本地 MP3」直接挑电脑里的音频文件，会自动存到 <code>public/audio/essays/</code>（建议单曲 10MB 以内）。</li>
            <li><b>本地预览：</b>保存后在终端运行 <code>npm run dev</code> 即可实时看到效果，满意后点「构建并推送到 GitHub」。</li>
          </ul>
        </div>
      </aside>
    </div>
  </div>

  <script>
    const state = {
      images: [], // { name, dataUrl }
      musicMode: 'bili',
      audioFile: null,
      coverFile: null,
      lastPublished: null,
    };

    const $ = (id) => document.getElementById(id);

    async function loadRecent() {
      const res = await fetch('/api/essays');
      const data = await res.json();
      $('recent-count').textContent = `(${data.essays.length})`;
      const list = $('recent-list');
      list.innerHTML = data.essays.map((e) => `
        <div class="recent-item">
          <div class="recent-item__t">${escapeHtml(e.title)}</div>
          <div class="recent-item__m">
            <span>${escapeHtml(e.pubDate || e.file)}</span>
            ${e.mood ? `<span>· ${escapeHtml(e.mood)}</span>` : ''}
            ${e.hasImages ? '<span>· 📷图</span>' : ''}
            ${e.hasMusic ? '<span>· 🎵歌</span>' : ''}
          </div>
        </div>
      `).join('') || '<p class="top-hint">还没有随笔</p>';

      const tagBox = $('tag-chips');
      tagBox.innerHTML = data.tags.map((t) => `<button type="button" class="chip" data-tag="${escapeHtml(t)}">#${escapeHtml(t)}</button>`).join('');
      tagBox.querySelectorAll('.chip').forEach((btn) => {
        btn.addEventListener('click', () => {
          const cur = $('f-tags').value.split(/[,，]/).map((s) => s.trim()).filter(Boolean);
          const t = btn.dataset.tag;
          if (!cur.includes(t)) cur.push(t);
          $('f-tags').value = cur.join(', ');
        });
      });
    }

    function escapeHtml(s) {
      return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }

    // 心情快速点选
    $('mood-chips').querySelectorAll('.chip').forEach((btn) => {
      btn.addEventListener('click', () => {
        $('f-mood').value = btn.dataset.mood;
      });
    });

    // 本地图片选择与拖拽
    const drop = $('img-drop');
    const imgInput = $('img-input');
    drop.addEventListener('click', () => imgInput.click());
    drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('is-over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('is-over'));
    drop.addEventListener('drop', (e) => {
      e.preventDefault();
      drop.classList.remove('is-over');
      addImages(e.dataTransfer.files);
    });
    imgInput.addEventListener('change', () => { addImages(imgInput.files); imgInput.value = ''; });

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
        const dataUrl = await readAsDataUrl(file);
        state.images.push({ name: file.name, dataUrl });
      }
      renderPreviews();
    }

    function renderPreviews() {
      const box = $('img-previews');
      box.innerHTML = state.images.map((img, i) => `
        <div class="thumb">
          <img src="${img.dataUrl}" alt="${escapeHtml(img.name)}" />
          <button type="button" data-rm="${i}" title="移除">×</button>
        </div>
      `).join('');
      box.querySelectorAll('button[data-rm]').forEach((b) => {
        b.addEventListener('click', () => {
          state.images.splice(Number(b.dataset.rm), 1);
          renderPreviews();
        });
      });
    }

    // 歌曲模块切换
    $('m-enable').addEventListener('change', (e) => {
      $('m-body').hidden = !e.target.checked;
    });

    function setMusicMode(mode) {
      state.musicMode = mode;
      $('m-modes').querySelectorAll('.mode-pill').forEach((p) => {
        p.classList.toggle('is-active', p.dataset.mode === mode);
      });
      $('m-field-bili').hidden = mode !== 'bili';
      $('m-field-src').hidden = mode !== 'src';
      $('m-field-netease').hidden = mode !== 'netease';
    }
    $('m-modes').querySelectorAll('.mode-pill').forEach((p) => {
      p.addEventListener('click', () => setMusicMode(p.dataset.mode));
    });

    // 智能解析粘贴的歌曲链接
    async function parseLink() {
      const raw = $('m-paste').value.trim();
      if (!raw) return;
      $('m-parse-msg').innerHTML = '<span class="top-hint">正在识别链接信息…</span>';
      try {
        const res = await fetch('/api/parse-music', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url: raw }),
        });
        const data = await res.json();
        if (!data.ok) {
          $('m-parse-msg').innerHTML = `<span class="badge-err">⚠ ${escapeHtml(data.error)}</span>`;
          return;
        }
        setMusicMode(data.mode);
        if (data.bvid) $('m-bvid').value = data.bvid;
        if (data.neteaseId) $('m-netease').value = data.neteaseId;
        if (data.src) $('m-src').value = data.src;
        if (data.title && !$('m-title').value.trim()) $('m-title').value = data.title;
        if (data.artist && !$('m-artist').value.trim()) $('m-artist').value = data.artist;
        if (data.cover && !$('m-cover').value.trim()) $('m-cover').value = data.cover;
        const label = data.mode === 'bili' ? 'B 站视频' : data.mode === 'netease' ? '网易云单曲' : '音频直链';
        $('m-parse-msg').innerHTML = `<span class="badge-ok">✓ 已识别为【${label}】${data.title ? '：' + escapeHtml(data.title) : ''}</span>`;
      } catch (err) {
        $('m-parse-msg').innerHTML = `<span class="badge-err">解析出错：${escapeHtml(err.message)}</span>`;
      }
    }
    $('m-parse-btn').addEventListener('click', parseLink);
    $('m-paste').addEventListener('paste', () => setTimeout(parseLink, 60));

    // 本地音频文件选择
    $('m-audio-pick').addEventListener('click', () => $('m-audio-input').click());
    $('m-audio-input').addEventListener('change', async () => {
      const f = $('m-audio-input').files[0];
      if (!f) return;
      state.audioFile = { name: f.name, dataUrl: await readAsDataUrl(f) };
      $('m-audio-name').textContent = `已选择：${f.name} (${(f.size / 1024 / 1024).toFixed(2)} MB)`;
      if (!$('m-title').value.trim()) {
        $('m-title').value = f.name.replace(/\.[^.]+$/, '');
      }
    });

    // 本地歌曲封面选择
    $('m-cover-pick').addEventListener('click', () => $('m-cover-input').click());
    $('m-cover-input').addEventListener('change', async () => {
      const f = $('m-cover-input').files[0];
      if (!f) return;
      state.coverFile = { name: f.name, dataUrl: await readAsDataUrl(f) };
      $('m-cover').value = `[本地图片] ${f.name}`;
    });

    // 保存随笔
    $('btn-publish').addEventListener('click', async () => {
      const body = $('f-body').value.trim();
      if (!body && state.images.length === 0 && !$('m-enable').checked) {
        alert('请至少写点文字、选一张图或分享一首歌哦！');
        return;
      }
      $('btn-publish').disabled = true;
      $('pub-status').textContent = '正在写入随笔与图片…';
      try {
        const tags = $('f-tags').value.split(/[,，]/).map((s) => s.trim()).filter(Boolean);
        const musicEnabled = $('m-enable').checked;
        const coverVal = $('m-cover').value.trim();
        const payload = {
          title: $('f-title').value.trim(),
          mood: $('f-mood').value.trim(),
          location: $('f-location').value.trim(),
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
        const res = await fetch('/api/publish', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || '保存失败');
        state.lastPublished = data;
        $('btn-push').hidden = false;
        $('result-box').hidden = false;
        $('result-box').innerHTML = `
          <div><strong>✅ 随笔已生成！</strong></div>
          <div>文件：<code>${escapeHtml(data.relPath)}</code></div>
          <div>创建文件共 ${data.createdFiles.length} 个（含图片/音频已自动归档到 <code>public/</code>）。</div>
          <div style="margin-top:6px;color:var(--soft);">你可以直接点击上方「🚀 构建并推送到 GitHub」上线，或先运行 <code>npm run dev</code> 预览。</div>
        `;
        $('pub-status').textContent = '保存成功';
        // Reset form for next essay
        $('f-body').value = '';
        $('f-title').value = '';
        state.images = [];
        state.audioFile = null;
        state.coverFile = null;
        renderPreviews();
        loadRecent();
      } catch (err) {
        alert('保存失败：' + err.message);
        $('pub-status').textContent = '';
      } finally {
        $('btn-publish').disabled = false;
      }
    });

    // 一键构建并推送
    $('btn-push').addEventListener('click', async () => {
      if (!state.lastPublished) return;
      $('btn-push').disabled = true;
      $('pub-status').textContent = '正在执行 npm run build 并推送到 GitHub，请稍候…';
      try {
        const res = await fetch('/api/git-push', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            files: state.lastPublished.createdFiles,
            title: state.lastPublished.title,
          }),
        });
        const data = await res.json();
        const box = $('result-box');
        box.hidden = false;
        box.innerHTML += `
          <div style="margin-top:10px;font-weight:700;color:${data.ok ? 'var(--green)' : '#ef4444'};">
            ${data.ok ? '🎉 ' + escapeHtml(data.message) : '⚠ ' + escapeHtml(data.error)}
          </div>
          ${data.log ? `<pre class="log">${escapeHtml(data.log)}</pre>` : ''}
        `;
        $('pub-status').textContent = data.ok ? '推送完成' : '推送未完成';
      } catch (err) {
        alert('推送出错：' + err.message);
      } finally {
        $('btn-push').disabled = false;
      }
    });

    loadRecent();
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
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/essays":
            self.send_json(list_existing_essays())
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        try:
            payload = self.read_json()
            if path == "/api/parse-music":
                self.send_json(parse_music_link(str(payload.get("url", ""))))
            elif path == "/api/publish":
                self.send_json(publish_essay(payload))
            elif path == "/api/git-push":
                self.send_json(run_build_and_push(payload.get("files") or [], str(payload.get("title", ""))))
            else:
                self.send_error(404)
        except Exception as exc:
            self.send_json({"ok": False, "error": str(exc)}, status=400)


def pick_port(preferred: int = 4322) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return preferred


def main() -> None:
    parser = argparse.ArgumentParser(description="雪上加霜 · 本地随笔发布台")
    parser.add_argument("--port", type=int, default=4322, help="监听端口（默认 4322）")
    parser.add_argument("--no-open", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args()

    port = pick_port(args.port)
    url = f"http://127.0.0.1:{port}"
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), StudioHandler)
    print(f"\n  ✨ 雪上加霜 · 本地随笔发布台已启动：{url}")
    print("  按 Ctrl+C 退出\n", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出随笔发布台。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
