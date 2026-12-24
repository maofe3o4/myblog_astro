"""抓取 GitHub 近 7 天 / 近 30 天新建且 Star 最高的前 10 个开源项目，生成 src/data/hot.ts。

用法：python local-tools/fetch_hot.py
说明：
- 数据源为 api.github.com/search/repositories（未认证限额 10 次/分钟；
  设置 GITHUB_TOKEN 环境变量后限额提升到 5000 次/小时，GitHub Actions 中自动注入）。
- 路径基于脚本位置计算，本地与 CI 均可直接运行。
- 生成文件的 note 字段为人工标注的中文看点，重跑脚本时按 repo 自动保留。
"""
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src/data/hot.ts"
API = "https://api.github.com/search/repositories"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "myblog-hot-board",
}
if os.environ.get("GITHUB_TOKEN"):
    HEADERS["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"

BOARDS = [
    ("weekly", "本周热榜", 7),
    ("monthly", "本月热榜", 30),
]
LIMIT = 10


def fetch(since_days: int):
    since = (datetime.now(timezone.utc) - timedelta(days=since_days)).date().isoformat()
    url = f"{API}?q=created:>={since}&sort=stars&order=desc&per_page={LIMIT}"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.load(resp)
    if "items" not in data:
        raise RuntimeError(f"GitHub API 返回异常: {data}")
    return since, data["items"]


def fmt_stars(n: int) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def esc(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ").strip()


def read_notes() -> dict[str, str]:
    """从现有 hot.ts 中按 repo 保留人工标注的 note。"""
    if not OUT.exists():
        return {}
    text = OUT.read_text(encoding="utf-8")
    notes = {}
    for block in re.split(r"\n\s*\{\n\s*rank:", text):
        m_repo = re.search(r"repo: '([^']+)'", block)
        m_note = re.search(r"note: '([^']*)'", block)
        if m_repo and m_note:
            notes[m_repo.group(1)] = m_note.group(1)
    return notes


def main():
    notes = read_notes()
    today = datetime.now(timezone.utc).date().isoformat()
    board_blocks = []

    for key, label, days in BOARDS:
        since, items = fetch(days)
        lines = [
            "  {",
            f"    key: '{key}',",
            f"    label: '{label}',",
            f"    period: '{since} 起',",
            f"    updatedAt: '{today}',",
            "    items: [",
        ]
        for rank, item in enumerate(items, 1):
            repo = item["full_name"]
            desc = (item.get("description") or "").strip()
            if not desc and item.get("topics"):
                desc = "Topics: " + ", ".join(item["topics"][:5])
            language = item.get("language") or "Other"
            lines.extend([
                "      {",
                f"        rank: {rank},",
                f"        repo: '{esc(repo)}',",
                f"        url: '{esc(item['html_url'])}',",
                f"        description: '{esc(desc)}',",
                f"        language: '{esc(language)}',",
                f"        stars: {item['stargazers_count']},",
                f"        starsText: '{fmt_stars(item['stargazers_count'])}',",
                f"        createdAt: '{item['created_at'][:10]}',",
                f"        note: '{esc(notes.get(repo, ''))}',",
                "      },",
            ])
        lines.extend(["    ],", "  },"])
        board_blocks.append("\n".join(lines))
        print(f"{label}: {len(items)} 项（{since} 起）")

    content = (
        "/** 由 local-tools/fetch_hot.py 自动生成，note 字段为人工标注，重跑时按 repo 保留。 */\n"
        "export interface HotRepo {\n"
        "  rank: number;\n"
        "  repo: string;\n"
        "  url: string;\n"
        "  description: string;\n"
        "  language: string;\n"
        "  stars: number;\n"
        "  starsText: string;\n"
        "  createdAt: string;\n"
        "  note: string;\n"
        "}\n\n"
        "export interface HotBoard {\n"
        "  key: 'weekly' | 'monthly';\n"
        "  label: string;\n"
        "  period: string;\n"
        "  updatedAt: string;\n"
        "  items: HotRepo[];\n"
        "}\n\n"
        f"export const HOT_UPDATED_AT = '{today}';\n\n"
        "export const HOT_BOARDS: HotBoard[] = [\n"
        + "\n".join(board_blocks)
        + "\n];\n"
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(content, encoding="utf-8")
    print(f"已写入 {OUT}")


if __name__ == "__main__":
    main()
