#!/usr/bin/env python3
"""
七牛云音乐空间（music-self / 华南-广东 z2）歌单同步脚本
零外部依赖（纯 Python 标准库），支持两种方式更新 src/data/music_playlist.json：

方式 A（自动拉取空间内全部歌曲）：
  1. 在七牛云控制台 -> 个人中心 -> 密钥管理 获取 AccessKey (AK) 和 SecretKey (SK)
  2. 运行：python local-tools/sync_qiniu_music.py
     （也可提前写入项目根目录 .env：QINIU_AK=... 与 QINIU_SK=...，.env 已在 .gitignore 中，不会上传 Git）

方式 B（免密钥，直接传文件名列表）：
  python local-tools/sync_qiniu_music.py --names "周杰伦 - 晴天.mp3" "卢广仲 - 鱼仔.mp3"
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import hmac
import json
import os
import pathlib
import sys
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLAYLIST_FILE = ROOT / "src" / "data" / "music_playlist.json"
ENV_FILE = ROOT / ".env"

DEFAULT_BUCKET = "music-self"
DEFAULT_REGION = "z2"  # 华南-广东
DEFAULT_DOMAIN = "http://tqniewuhz.hn-bkt.clouddn.com"
DEFAULT_PROXY = "/qiniu-music"

AUDIO_EXTS = {".mp3", ".m4a", ".flac", ".ogg", ".wav", ".aac", ".opus"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def load_dotenv() -> dict[str, str]:
    vals: dict[str, str] = {}
    if not ENV_FILE.exists():
        return vals
    for line in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip().strip("'\"")
    return vals


def qbox_token(ak: str, sk: str, signing_str: str) -> str:
    digest = hmac.new(sk.encode("utf-8"), signing_str.encode("utf-8"), hashlib.sha1).digest()
    encoded = base64.urlsafe_b64encode(digest).decode("ascii")
    return f"QBox {ak}:{encoded}"


def list_qiniu_bucket(bucket: str, ak: str, sk: str, region: str = "z2") -> list[dict]:
    """List all objects in a Qiniu Kodo bucket via official rsf API."""
    hosts = [f"rsf-{region}.qiniuapi.com", "rsf.qbox.me"]
    all_items: list[dict] = []
    marker = ""

    while True:
        params = {"bucket": bucket, "limit": "1000"}
        if marker:
            params["marker"] = marker
        query = urllib.parse.urlencode(params)
        path_with_query = f"/list?{query}"
        token = qbox_token(ak, sk, path_with_query + "\n")

        data = None
        last_err = None
        for host in hosts:
            url = f"https://{host}{path_with_query}"
            req = urllib.request.Request(
                url,
                method="POST",
                headers={
                    "Authorization": token,
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    break
            except Exception as exc:
                last_err = exc
        if data is None:
            raise RuntimeError(f"调用七牛云列表接口失败：{last_err}")

        items = data.get("items") or []
        all_items.extend(items)
        marker = data.get("marker") or ""
        if not marker:
            break

    return all_items


def parse_track_meta(key: str) -> tuple[str, str]:
    """Parse 'Title_Artist.mp3', 'Artist - Title.mp3', or 'Title.mp3' -> (title, artist)."""
    stem = pathlib.PurePosixPath(key).stem.strip()
    if " - " in stem:
        left, right = stem.split(" - ", 1)
        return right.strip(), left.strip()
    if "_" in stem and not stem.startswith("_"):
        left, right = stem.rsplit("_", 1)
        if left.strip() and right.strip():
            return left.strip(), right.strip()
    if "-" in stem and not stem.startswith("-"):
        left, right = stem.split("-", 1)
        if left.strip() and right.strip():
            return right.strip(), left.strip()
    return stem, "music-self"


def build_tracks_from_keys(keys: list[str]) -> list[dict]:
    # Index cover images by stem (case-insensitive)
    covers_by_stem: dict[str, str] = {}
    default_bucket_cover = ""
    audio_keys: list[str] = []

    for k in keys:
        ext = pathlib.PurePosixPath(k).suffix.lower()
        stem = pathlib.PurePosixPath(k).stem.lower()
        if ext in IMAGE_EXTS:
            covers_by_stem[stem] = k
            if stem in ("cover", "folder", "album"):
                default_bucket_cover = k
        elif ext in AUDIO_EXTS:
            audio_keys.append(k)

    tracks: list[dict] = []
    for k in sorted(audio_keys):
        title, artist = parse_track_meta(k)
        stem = pathlib.PurePosixPath(k).stem.lower()
        pic_key = covers_by_stem.get(stem, default_bucket_cover)
        item: dict[str, str] = {"name": title, "artist": artist, "key": k}
        if pic_key:
            item["picKey"] = pic_key
        tracks.append(item)
    return tracks


def save_playlist(bucket: str, region: str, domain: str, tracks: list[dict]) -> None:
    payload = {
        "bucket": bucket,
        "region": region,
        "regionName": "华南-广东" if region == "z2" else region,
        "domain": domain.rstrip("/"),
        "proxyPrefix": DEFAULT_PROXY,
        "updatedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "tracks": tracks,
    }
    PLAYLIST_FILE.parent.mkdir(parents=True, exist_ok=True)
    PLAYLIST_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="同步七牛云 music-self 空间曲目到博客播放器")
    parser.add_argument("--bucket", default=DEFAULT_BUCKET, help="七牛云空间名（默认 music-self）")
    parser.add_argument("--region", default=DEFAULT_REGION, help="存储区域代号（默认 z2 = 华南-广东）")
    parser.add_argument("--domain", default=DEFAULT_DOMAIN, help="空间外链域名")
    parser.add_argument("--names", nargs="*", help="免密钥模式：直接传入空间里的音频文件名列表")
    args = parser.parse_args()

    if args.names:
        tracks = build_tracks_from_keys(args.names)
        save_playlist(args.bucket, args.region, args.domain, tracks)
        print(f"✅ 已写入 {len(tracks)} 首曲目到 {PLAYLIST_FILE}")
        return

    env = load_dotenv()
    ak = os.environ.get("QINIU_AK") or env.get("QINIU_AK") or ""
    sk = os.environ.get("QINIU_SK") or env.get("QINIU_SK") or ""

    if not ak or not sk:
        print("未在环境变量或 .env 中找到 QINIU_AK / QINIU_SK。")
        print("（密钥仅在本地用于列出空间文件名，不会上传 Git；也可按 Ctrl+C 后改用 --names 手动传入文件名）\n")
        ak = input("请输入七牛云 AccessKey (AK): ").strip()
        sk = input("请输入七牛云 SecretKey (SK): ").strip()

    if not ak or not sk:
        print("❌ 未提供 AK/SK，已取消。")
        sys.exit(1)

    print(f"正在连接七牛云空间 [{args.bucket}] ({args.region}) 获取歌曲列表…")
    items = list_qiniu_bucket(args.bucket, ak, sk, args.region)
    keys = [str(it.get("key", "")) for it in items if it.get("key")]
    tracks = build_tracks_from_keys(keys)
    save_playlist(args.bucket, args.region, args.domain, tracks)

    print(f"✅ 同步成功！共发现 {len(keys)} 个文件，其中音频 {len(tracks)} 首：")
    for idx, t in enumerate(tracks, 1):
        print(f"  {idx:02d}. {t['name']} - {t['artist']} ({t['key']})")
    print(f"\n已更新：{PLAYLIST_FILE}")
    print("接下来运行 npm run build 并推送到 GitHub 即可上线。")


if __name__ == "__main__":
    main()
