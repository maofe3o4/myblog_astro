"""抓取 GitHub 近 7 天 / 近 30 天新建 Star Top10 + skills.sh 生态 Skills 热榜 Top10，生成 src/data/hot.ts。

用法：python local-tools/fetch_hot.py
说明：
- GitHub 数据源为 api.github.com/search/repositories（未认证限额 10 次/分钟；
  设置 GITHUB_TOKEN 环境变量后限额提升到 30 次/分钟，GitHub Actions 中自动注入）。
- Skills 数据源为 skills-rank.com/api/skills（公开免认证，按安装量排名）。
- 路径基于脚本位置计算，本地与 CI 均可直接运行。
- 生成文件的 note 字段为人工标注的中文看点，重跑脚本时按 repo / skill id 自动保留。
"""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src/data/hot.ts"
API = "https://api.github.com/search/repositories"
SKILLS_API = "https://skills-rank.com/api/skills?limit=10"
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


def fetch_skills():
    headers = {**HEADERS, "Accept": "application/json"}
    last_err = None
    for _ in range(3):
        try:
            req = urllib.request.Request(SKILLS_API, headers=headers)
            with urllib.request.urlopen(req, timeout=40) as resp:
                data = json.load(resp)
            items = data.get("data")
            if not items:
                raise RuntimeError(f"Skills 榜单返回异常: {data}")
            return items[:LIMIT]
        except Exception as e:
            last_err = e
    raise RuntimeError(f"Skills 榜单抓取失败: {last_err}")


def fmt_stars(n: int) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def fmt_installs(raw: str) -> str:
    """把 '4914.9K' 转成易读的 '4.9M'。"""
    s = (raw or "").strip()
    m = re.fullmatch(r"([\d.]+)\s*([KkMm])?", s)
    if not m:
        return s
    n, unit = float(m.group(1)), (m.group(2) or "").upper()
    if unit == "K":
        return f"{n / 1000:.1f}M" if n >= 1000 else f"{n:.1f}K"
    if unit == "M":
        return f"{n:.1f}M"
    return f"{n / 1000:.1f}k" if n >= 1000 else str(int(n))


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


def read_skill_notes() -> dict[str, str]:
    """从现有 hot.ts 中按 skill id 保留人工标注的 note。"""
    if not OUT.exists():
        return {}
    text = OUT.read_text(encoding="utf-8")
    notes = {}
    for block in re.split(r"\n\s*\{\n\s*rank:", text):
        m_id = re.search(r"id: '([^']+)'", block)
        m_note = re.search(r"note: '([^']*)'", block)
        if m_id and m_note:
            notes[m_id.group(1)] = m_note.group(1)
    return notes


def main():
    skills_only = "--skills-only" in sys.argv
    notes = {} if skills_only else read_notes()
    skill_notes = read_skill_notes()
    today = datetime.now(timezone.utc).date().isoformat()
    board_blocks = []

    for key, label, days in ([] if skills_only else BOARDS):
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

    skill_items = fetch_skills()
    skill_lines = []
    for rank, item in enumerate(skill_items, 1):
        skill_id = f"{item['owner']}/{item['repo']}::{item['skill_name']}"
        source = f"{item['owner']}/{item['repo']}"
        raw = re.sub(r"\s+", " ", (item.get("description") or "").strip())
        desc = raw[:130].rsplit(" ", 1)[0].rstrip(" ,;:") + ("…" if len(raw) > 130 else "")
        installs = (item.get("installs") or "").strip()
        skill_lines.append("\n".join([
            "  {",
            f"    rank: {rank},",
            f"    id: '{esc(skill_id)}',",
            f"    name: '{esc(item['skill_name'])}',",
            f"    source: '{esc(source)}',",
            f"    url: '{esc(item['url'])}',",
            f"    description: '{esc(desc)}',",
            f"    installs: '{esc(installs)}',",
            f"    installsText: '{esc(fmt_installs(installs))}',",
            f"    note: '{esc(skill_notes.get(skill_id, ''))}',",
            "  },",
        ]))
    print(f"Skills 热榜: {len(skill_items)} 项")

    if skills_only and OUT.exists():
        old = OUT.read_text(encoding="utf-8")
        cut = old.find("export const SKILLS_UPDATED_AT")
        if cut < 0:
            raise RuntimeError("现有 hot.ts 缺少 SKILLS_UPDATED_AT 标记")
        prefix = old[:cut].rstrip() + "\n\n"
    else:
        prefix = (
            "/** 由 local-tools/fetch_hot.py 自动生成，note 字段为人工标注，重跑时按 repo / skill id 保留。 */\n"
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
            "export interface SkillItem {\n"
            "  rank: number;\n"
            "  id: string;\n"
            "  name: string;\n"
            "  source: string;\n"
            "  url: string;\n"
            "  description: string;\n"
            "  installs: string;\n"
            "  installsText: string;\n"
            "  note: string;\n"
            "}\n\n"
            f"export const HOT_UPDATED_AT = '{today}';\n\n"
            "export const HOT_BOARDS: HotBoard[] = [\n"
            + "\n".join(board_blocks)
            + "\n];\n\n"
        )

    content = prefix + (
        f"export const SKILLS_UPDATED_AT = '{today}';\n\n"
        "export const SKILLS_TOP: SkillItem[] = [\n"
        + "\n".join(skill_lines)
        + "\n];\n"
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(content, encoding="utf-8")
    print(f"已写入 {OUT}")


if __name__ == "__main__":
    main()
