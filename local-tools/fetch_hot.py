"""抓取 GitHub Trending 本周榜（按本周新增 star）+ skills.sh 生态 Skills 周增长榜，生成 src/data/hot.ts。

用法：
  python local-tools/fetch_hot.py                # 完整更新 GitHub 周榜 + Skills 周增长榜
  python local-tools/fetch_hot.py --skills-only  # 只刷新 Skills 榜
  python local-tools/fetch_hot.py --trending-file <html>  # 从本地 HTML 解析 GitHub Trending（离线调试）

说明：
- GitHub 数据源为 github.com/trending?since=weekly，取真实的「stars this week」作为增长量。
- Skills 数据源为 skills-rank.com/api/skills（累计安装量）+ src/data/hot_snapshot.json（上周快照），
  两者相减得到本周安装增量并按增量排序；首期无快照时以累计量兜底并标注。
- 路径基于脚本位置计算，本地与 CI 均可直接运行。
- note 字段为人工标注的中文看点，重跑时按 repo / skill id 自动保留。
"""
import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src/data/hot.ts"
SNAPSHOT = ROOT / "src/data/hot_snapshot.json"
TRENDING_URL = "https://github.com/trending?since=weekly"
SKILLS_API = "https://skills-rank.com/api/skills?limit=200"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "myblog-hot-board",
}
LIMIT = 10


def get(url: str, headers: dict | None = None, timeout: int = 40) -> str:
    h = {**HEADERS, **(headers or {})}
    last = None
    for _ in range(3):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as e:
            last = e
    raise RuntimeError(f"抓取失败 {url}: {last}")


def fmt(n: float) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(int(n))


def parse_installs(raw: str) -> int:
    m = re.fullmatch(r"([\d.]+)\s*([KkMm])?", (raw or "").strip())
    if not m:
        return 0
    n, unit = float(m.group(1)), (m.group(2) or "").upper()
    return int(n * {"": 1, "K": 1000, "M": 1_000_000}[unit])


def esc(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ").strip()


def read_notes() -> dict[str, str]:
    """从现有 hot.ts 中按 repo / id 保留人工标注的 note。"""
    if not OUT.exists():
        return {}
    text = OUT.read_text(encoding="utf-8")
    notes = {}
    for block in re.split(r"\n\s*\{\n\s*rank:", text):
        m_key = re.search(r"(?:repo|id): '([^']+)'", block)
        m_note = re.search(r"note: '([^']*)'", block)
        if m_key and m_note:
            notes[m_key.group(1)] = m_note.group(1)
    return notes


def fetch_trending_weekly(source_html: str | None = None) -> list[dict]:
    """解析 GitHub Trending 周榜，取仓库名、简介、语言、总 star、本周新增 star。"""
    page = source_html if source_html is not None else get(TRENDING_URL, {"Accept": "text/html"})
    rows = re.split(r'<article class="Box-row"', page)[1:]
    items = []
    for row in rows[:LIMIT]:
        m_repo = re.search(r'<h2[^>]*>\s*<a[^>]*href="/([^"]+)"', row)
        if not m_repo:
            continue
        repo = m_repo.group(1).strip()
        desc_m = re.search(r'<p[^>]*class="col-9[^"]*"[^>]*>(.*?)</p>', row, re.S)
        desc = html.unescape(re.sub(r"<[^>]+>", "", desc_m.group(1))).strip() if desc_m else ""
        desc = re.sub(r"\s+", " ", desc)
        lang_m = re.search(r'itemprop="programmingLanguage"[^>]*>([^<]+)<', row)
        language = lang_m.group(1).strip() if lang_m else "Other"
        stars_m = re.search(r'href="/[^"]+/stargazers"[^>]*>(.*?)</a>', row, re.S)
        stars = int(re.sub(r"[^\d]", "", stars_m.group(1))) if stars_m else 0
        week_m = re.search(r"([\d,]+)\s+stars this week", row)
        weekly = int(week_m.group(1).replace(",", "")) if week_m else 0
        items.append({
            "repo": repo,
            "url": f"https://github.com/{repo}",
            "description": desc[:180],
            "language": language,
            "stars": stars,
            "weeklyStars": weekly,
        })
    if not items:
        raise RuntimeError("GitHub Trending 解析不到任何仓库")
    items.sort(key=lambda x: x["weeklyStars"], reverse=True)
    return items


def fetch_skills_raw() -> list[dict]:
    data = json.loads(get(SKILLS_API, {"Accept": "application/json"}))
    items = data.get("data")
    if not items:
        raise RuntimeError(f"Skills 榜单返回异常: {data}")
    return items


def build_skills(items: list[dict], prev: dict[str, int], notes: dict[str, str]) -> tuple[list[dict], dict[str, int]]:
    """按周安装增量排序；无上周快照者按累计量排在后面，growth 为 None。"""
    curr = {}
    for s in items:
        sid = f"{s['owner']}/{s['repo']}::{s['skill_name']}"
        curr[sid] = parse_installs(s.get("installs"))
    enriched = []
    for s in items:
        sid = f"{s['owner']}/{s['repo']}::{s['skill_name']}"
        installs = curr[sid]
        growth = installs - prev[sid] if sid in prev else None
        desc = re.sub(r"\s+", " ", (s.get("description") or "").strip())
        desc = desc[:130].rsplit(" ", 1)[0].rstrip(" ,;:") + ("…" if len(desc) > 130 else "")
        enriched.append({
            "id": sid,
            "name": s["skill_name"],
            "source": f"{s['owner']}/{s['repo']}",
            "url": s["url"],
            "description": desc,
            "installs": (s.get("installs") or "").strip(),
            "growth": growth,
            "growthText": (f"+{fmt(growth)}" if growth is not None else "首期基线"),
            "note": notes.get(sid, ""),
        })
    enriched.sort(key=lambda x: (x["growth"] is not None, x["growth"] if x["growth"] is not None else curr[x["id"]]), reverse=True)
    return enriched[:LIMIT], curr


def render(today: str, trending: list[dict] | None, skills: list[dict], notes: dict[str, str], prefix: str) -> str:
    blocks = []
    if trending is not None:
        lines = []
        for rank, item in enumerate(trending, 1):
            lines.append("\n".join([
                "  {",
                f"    rank: {rank},",
                f"    repo: '{esc(item['repo'])}',",
                f"    url: '{esc(item['url'])}',",
                f"    description: '{esc(item['description'])}',",
                f"    language: '{esc(item['language'])}',",
                f"    stars: {item['stars']},",
                f"    starsText: '{fmt(item['stars'])}',",
                f"    weeklyStars: {item['weeklyStars']},",
                f"    weeklyText: '{fmt(item['weeklyStars'])}',",
                f"    note: '{esc(notes.get(item['repo'], ''))}',",
                "  },",
            ]))
        blocks.append(f"export const GITHUB_WEEKLY: TrendingRepo[] = [\n" + "\n".join(lines) + "\n];\n")
    skill_lines = []
    for rank, item in enumerate(skills, 1):
        skill_lines.append("\n".join([
            "  {",
            f"    rank: {rank},",
            f"    id: '{esc(item['id'])}',",
            f"    name: '{esc(item['name'])}',",
            f"    source: '{esc(item['source'])}',",
            f"    url: '{esc(item['url'])}',",
            f"    description: '{esc(item['description'])}',",
            f"    installs: '{esc(item['installs'])}',",
            f"    growth: {item['growth'] if item['growth'] is not None else 'null'},",
            f"    growthText: '{esc(item['growthText'])}',",
            f"    note: '{esc(item['note'])}',",
            "  },",
        ]))
    blocks.append(f"export const SKILLS_UPDATED_AT = '{today}';\n\nexport const SKILLS_TOP: SkillItem[] = [\n" + "\n".join(skill_lines) + "\n];\n")
    return prefix + "\n".join(blocks)


def main():
    skills_only = "--skills-only" in sys.argv
    trending_file = None
    if "--trending-file" in sys.argv:
        i = sys.argv.index("--trending-file")
        trending_file = Path(sys.argv[i + 1]).read_text(encoding="utf-8")

    notes = read_notes()
    today = datetime.now(timezone.utc).date().isoformat()
    prev = json.loads(SNAPSHOT.read_text(encoding="utf-8")) if SNAPSHOT.exists() else {}

    trending = None
    if not skills_only:
        trending = fetch_trending_weekly(trending_file)
        print(f"GitHub 周榜: {len(trending)} 项（按本周新增 star）")

    raw_skills = fetch_skills_raw()
    top_skills, curr = build_skills(raw_skills, prev, notes)
    print(f"Skills 周增长榜: {len(top_skills)} 项（有基线 {sum(1 for s in top_skills if s['growth'] is not None)} 项）")

    prefix = (
        "/** 由 local-tools/fetch_hot.py 自动生成，note 字段为人工标注，重跑时按 repo / skill id 保留。 */\n"
        "export interface TrendingRepo {\n"
        "  rank: number;\n"
        "  repo: string;\n"
        "  url: string;\n"
        "  description: string;\n"
        "  language: string;\n"
        "  stars: number;\n"
        "  starsText: string;\n"
        "  weeklyStars: number;\n"
        "  weeklyText: string;\n"
        "  note: string;\n"
        "}\n\n"
        "export interface SkillItem {\n"
        "  rank: number;\n"
        "  id: string;\n"
        "  name: string;\n"
        "  source: string;\n"
        "  url: string;\n"
        "  description: string;\n"
        "  installs: string;\n"
        "  growth: number | null;\n"
        "  growthText: string;\n"
        "  note: string;\n"
        "}\n\n"
        f"export const HOT_UPDATED_AT = '{today}';\n\n"
    )
    OUT.write_text(render(today, trending, top_skills, notes, prefix), encoding="utf-8")
    SNAPSHOT.write_text(json.dumps(curr, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {OUT} 与 {SNAPSHOT}")


if __name__ == "__main__":
    main()
