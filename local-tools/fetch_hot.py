"""抓取 GitHub Trending 本周榜 + skills.sh 生态 Skills 周增长榜 + Vibe Coding 热度双榜（总热度 / 周增长），生成 src/data/hot.ts。

用法：
  python local-tools/fetch_hot.py                # 完整更新全部榜单
  python local-tools/fetch_hot.py --skills-only  # 只刷新 Skills 榜
  python local-tools/fetch_hot.py --vibe-only    # 只刷新 Vibe Coding 榜（保留现有 GitHub 周榜与 Skills 榜）
  python local-tools/fetch_hot.py --trending-file <html>  # 从本地 HTML 解析 GitHub Trending（离线调试）

说明：
- GitHub 周榜：数据源为 github.com/trending?since=weekly，取真实的「stars this week」作为增长量。
- Skills 榜：数据源为 skills-rank.com/api/skills（累计安装量）+ src/data/hot_snapshot.json（上周快照），
  两者相减得到本周安装增量并按增量排序；首期无快照时以累计量兜底并标注。
- Vibe Coding 榜：结合精选核心 Vibe Coding 开源项目池 + GitHub Search API 动态发现（vibe-coding / coding agent），
  同时产出「总热度排行（累计 Star）」与「周增长量排行（对比 src/data/hot_vibe_snapshot.json）」。
- 路径基于脚本位置计算，本地与 CI 均可直接运行；CI 中配置 GITHUB_TOKEN 可提升 API 速率上限。
- note 字段为人工标注的中文看点，重跑时按 repo / skill id 自动保留。
"""
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src/data/hot.ts"
SNAPSHOT = ROOT / "src/data/hot_snapshot.json"
VIBE_SNAPSHOT = ROOT / "src/data/hot_vibe_snapshot.json"
TRENDING_URL = "https://github.com/trending?since=weekly"
SKILLS_API = "https://skills-rank.com/api/skills?limit=200"
GITHUB_API = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "myblog-hot-board",
}
LIMIT = 10

# 精选核心 Vibe Coding / AI 编程 Agent 开源项目池（确保头部代表项目稳定跟踪，并附带默认中文看点）
VIBE_SEED_REPOS: dict[str, tuple[str, str]] = {
    "anthropics/claude-code": ("CLI Agent", "Anthropic 官方终端编码 Agent，Vibe Coding 与 Agentic Engineering 的标杆"),
    "openai/codex": ("CLI Agent", "OpenAI 官方开源终端编码 Agent，轻量本地沙箱执行"),
    "google-gemini/gemini-cli": ("CLI Agent", "Google 官方开源终端 AI 编程助手，原生集成 Gemini 长上下文"),
    "cline/cline": ("IDE 插件", "VS Code 最火的自主编程 Agent 插件，支持读写文件、跑命令与 MCP"),
    "RooCodeInc/Roo-Code": ("IDE 插件", "多模式 AI 编程团队插件（Architect / Code / Debug），社区极度活跃"),
    "Aider-AI/aider": ("CLI Agent", "老牌极客最爱的终端 AI 结对编程工具，Git 自动提交体验极佳"),
    "All-Hands-AI/OpenHands": ("自主 Agent", "全自主软件工程 Agent 平台，能独立浏览网页、写代码并跑通测试"),
    "anomalyco/opencode": ("CLI Agent", "开源终端 AI 编程助手，精致 TUI 交互与多模型自由切换"),
    "continuedev/continue": ("IDE 插件", "开源 AI 代码助手底座，支持 VS Code / JetBrains 与任意本地模型"),
    "stackblitz-labs/bolt.diy": ("全栈生成", "开源版 Bolt.new，一句话在浏览器里生成、预览并部署全栈应用"),
    "zed-industries/zed": ("AI 编辑器", "Rust 打造的高性能现代编辑器，深度内置 Agentic Coding 工作流"),
    "TabbyML/tabby": ("自托管补全", "可私有化部署的开源 AI 代码补全引擎，注重隐私与团队内网使用"),
    "Plandex-AI/plandex": ("CLI Agent", "面向大型代码库的终端 AI 编程引擎，支持多文件分步规划与 diff 审阅"),
    "BrowserOS-ai/BrowserOS": ("AI 工具", "开源 AI 原生浏览器，常与 Vibe Coding Agent 配合做前端联调"),
    "shanraisshan/claude-code-best-practice": ("实践指南", "从 Vibe Coding 走向 Agentic Engineering 的高星实战手册"),
}

VIBE_SEARCH_QUERIES = [
    "topic:vibe-coding stars:>500",
    '"vibe coding" in:name,description stars:>1000',
]


def github_headers(extra: dict | None = None) -> dict[str, str]:
    h = {**HEADERS, **(extra or {})}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def get(url: str, headers: dict | None = None, timeout: int = 40) -> str:
    h = github_headers(headers)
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
    sign = "-" if n < 0 else ""
    v = abs(n)
    if v >= 1_000_000:
        return f"{sign}{v / 1_000_000:.1f}M"
    if v >= 1000:
        return f"{sign}{v / 1000:.1f}k"
    return f"{sign}{int(v)}"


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
        if m_key and m_note and m_note.group(1):
            notes[m_key.group(1)] = m_note.group(1)
    return notes


def extract_existing_export(export_name: str) -> str | None:
    """部分刷新模式（如 --vibe-only）时保留未刷新榜单的原代码块。"""
    if not OUT.exists():
        return None
    text = OUT.read_text(encoding="utf-8")
    m = re.search(rf"(export const {export_name}\b[\s\S]*?\n\];)", text)
    return m.group(1) if m else None


def extract_existing_const(const_name: str, fallback: str) -> str:
    if not OUT.exists():
        return fallback
    text = OUT.read_text(encoding="utf-8")
    m = re.search(rf"export const {const_name}\s*=\s*'([^']+)'", text)
    return m.group(1) if m else fallback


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


def fetch_vibe_coding(prev: dict[str, int], notes: dict[str, str]) -> tuple[list[dict], list[dict], dict[str, int]]:
    """抓取 Vibe Coding 项目实时 Star 数，生成「总热度 Top10」与「周增长量 Top10」。"""
    pool: dict[str, dict] = {}

    # 1) 单次批量查询精选核心跟踪池（大幅减少 API 请求次数，避免匿名限流）
    seed_keys = list(VIBE_SEED_REPOS.keys())
    for i in range(0, len(seed_keys), 8):
        batch = seed_keys[i : i + 8]
        q_batch = " ".join(f"repo:{r}" for r in batch)
        try:
            url = f"{GITHUB_API}/search/repositories?q={urllib.parse.quote(q_batch)}&per_page=20"
            data = json.loads(get(url, timeout=25))
            for item in data.get("items") or []:
                repo = item.get("full_name") or ""
                if not repo:
                    continue
                # 按不区分大小写匹配回 seed 元信息
                meta = next((v for k, v in VIBE_SEED_REPOS.items() if k.lower() == repo.lower()), ("Vibe Coding", ""))
                pool[repo.lower()] = {
                    "repo": repo,
                    "url": item.get("html_url") or f"https://github.com/{repo}",
                    "description": re.sub(r"\s+", " ", (item.get("description") or "").strip())[:180],
                    "language": item.get("language") or "Other",
                    "tag": meta[0],
                    "stars": int(item.get("stargazers_count") or 0),
                    "default_note": meta[1],
                }
        except Exception as e:
            print(f"[vibe] 批量查询失败: {e}")

    # 2) 动态发现 GitHub 上高星 Vibe Coding 项目
    for q in VIBE_SEARCH_QUERIES:
        try:
            url = f"{GITHUB_API}/search/repositories?q={urllib.parse.quote(q)}&sort=stars&order=desc&per_page=15"
            data = json.loads(get(url, timeout=25))
            for item in data.get("items") or []:
                repo = item.get("full_name") or ""
                if not repo or repo.lower() in pool:
                    continue
                pool[repo.lower()] = {
                    "repo": repo,
                    "url": item.get("html_url") or f"https://github.com/{repo}",
                    "description": re.sub(r"\s+", " ", (item.get("description") or "").strip())[:180],
                    "language": item.get("language") or "Other",
                    "tag": "Vibe Coding",
                    "stars": int(item.get("stargazers_count") or 0),
                    "default_note": "",
                }
        except Exception as e:
            print(f"[vibe] 搜索失败 {q}: {e}")

    if not pool:
        raise RuntimeError("Vibe Coding 榜单未抓取到任何仓库")

    curr: dict[str, int] = {}
    enriched: list[dict] = []
    for entry in pool.values():
        repo = entry["repo"]
        stars = entry["stars"]
        curr[repo] = stars
        growth = stars - prev[repo] if repo in prev else None
        enriched.append({
            "repo": repo,
            "url": entry["url"],
            "description": entry["description"],
            "language": entry["language"],
            "tag": entry["tag"],
            "stars": stars,
            "starsText": fmt(stars),
            "growth": growth,
            "growthText": (f"+{fmt(growth)}" if growth is not None else "首期基线"),
            "note": notes.get(repo) or entry["default_note"],
        })

    by_total = sorted(enriched, key=lambda x: x["stars"], reverse=True)[:LIMIT]
    by_weekly = sorted(
        enriched,
        key=lambda x: (x["growth"] is not None, x["growth"] if x["growth"] is not None else x["stars"]),
        reverse=True,
    )[:LIMIT]
    return by_total, by_weekly, curr


def render_vibe_list(const_name: str, items: list[dict]) -> str:
    lines = []
    for rank, item in enumerate(items, 1):
        lines.append("\n".join([
            "  {",
            f"    rank: {rank},",
            f"    repo: '{esc(item['repo'])}',",
            f"    url: '{esc(item['url'])}',",
            f"    description: '{esc(item['description'])}',",
            f"    language: '{esc(item['language'])}',",
            f"    tag: '{esc(item['tag'])}',",
            f"    stars: {item['stars']},",
            f"    starsText: '{esc(item['starsText'])}',",
            f"    growth: {item['growth'] if item['growth'] is not None else 'null'},",
            f"    growthText: '{esc(item['growthText'])}',",
            f"    note: '{esc(item['note'])}',",
            "  },",
        ]))
    return f"export const {const_name}: VibeRepo[] = [\n" + "\n".join(lines) + "\n];\n"


def render(
    today: str,
    trending: list[dict] | None,
    skills: list[dict] | None,
    vibe_total: list[dict] | None,
    vibe_weekly: list[dict] | None,
    notes: dict[str, str],
    prefix: str,
) -> str:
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
        blocks.append("export const GITHUB_WEEKLY: TrendingRepo[] = [\n" + "\n".join(lines) + "\n];\n")
    else:
        existing = extract_existing_export("GITHUB_WEEKLY")
        if existing:
            blocks.append(existing + "\n")

    if skills is not None:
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
        blocks.append(
            f"export const SKILLS_UPDATED_AT = '{today}';\n\n"
            + "export const SKILLS_TOP: SkillItem[] = [\n"
            + "\n".join(skill_lines)
            + "\n];\n"
        )
    else:
        skills_date = extract_existing_const("SKILLS_UPDATED_AT", today)
        existing = extract_existing_export("SKILLS_TOP")
        if existing:
            blocks.append(f"export const SKILLS_UPDATED_AT = '{skills_date}';\n\n{existing}\n")

    if vibe_total is not None and vibe_weekly is not None:
        blocks.append(
            f"export const VIBE_UPDATED_AT = '{today}';\n\n"
            + render_vibe_list("VIBE_TOTAL", vibe_total)
            + "\n"
            + render_vibe_list("VIBE_WEEKLY", vibe_weekly)
        )
    else:
        vibe_date = extract_existing_const("VIBE_UPDATED_AT", today)
        ex_t = extract_existing_export("VIBE_TOTAL")
        ex_w = extract_existing_export("VIBE_WEEKLY")
        if ex_t and ex_w:
            blocks.append(f"export const VIBE_UPDATED_AT = '{vibe_date}';\n\n{ex_t}\n\n{ex_w}\n")

    return prefix + "\n".join(blocks)


def main():
    skills_only = "--skills-only" in sys.argv
    vibe_only = "--vibe-only" in sys.argv
    trending_file = None
    if "--trending-file" in sys.argv:
        i = sys.argv.index("--trending-file")
        trending_file = Path(sys.argv[i + 1]).read_text(encoding="utf-8")

    notes = read_notes()
    today = datetime.now(timezone.utc).date().isoformat()
    prev_skills = json.loads(SNAPSHOT.read_text(encoding="utf-8")) if SNAPSHOT.exists() else {}
    prev_vibe = json.loads(VIBE_SNAPSHOT.read_text(encoding="utf-8")) if VIBE_SNAPSHOT.exists() else {}

    trending = None
    if not skills_only and not vibe_only:
        trending = fetch_trending_weekly(trending_file)
        print(f"GitHub 周榜: {len(trending)} 项（按本周新增 star）")

    top_skills = None
    curr_skills = None
    if not vibe_only:
        raw_skills = fetch_skills_raw()
        top_skills, curr_skills = build_skills(raw_skills, prev_skills, notes)
        print(f"Skills 周增长榜: {len(top_skills)} 项（有基线 {sum(1 for s in top_skills if s['growth'] is not None)} 项）")

    vibe_total = None
    vibe_weekly = None
    curr_vibe = None
    if not skills_only:
        vibe_total, vibe_weekly, curr_vibe = fetch_vibe_coding(prev_vibe, notes)
        print(
            f"Vibe Coding 榜: 总榜 {len(vibe_total)} 项 / 周增长 {len(vibe_weekly)} 项"
            f"（有基线 {sum(1 for s in vibe_weekly if s['growth'] is not None)} 项）"
        )

    hot_date = today if not vibe_only else extract_existing_const("HOT_UPDATED_AT", today)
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
        "export interface VibeRepo {\n"
        "  rank: number;\n"
        "  repo: string;\n"
        "  url: string;\n"
        "  description: string;\n"
        "  language: string;\n"
        "  tag: string;\n"
        "  stars: number;\n"
        "  starsText: string;\n"
        "  growth: number | null;\n"
        "  growthText: string;\n"
        "  note: string;\n"
        "}\n\n"
        f"export const HOT_UPDATED_AT = '{hot_date}';\n\n"
    )
    OUT.write_text(render(today, trending, top_skills, vibe_total, vibe_weekly, notes, prefix), encoding="utf-8")
    if curr_skills is not None:
        SNAPSHOT.write_text(json.dumps(curr_skills, ensure_ascii=False, indent=2), encoding="utf-8")
    if curr_vibe is not None:
        VIBE_SNAPSHOT.write_text(json.dumps(curr_vibe, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {OUT}")


if __name__ == "__main__":
    main()
