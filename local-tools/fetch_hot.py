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
- Vibe Coding 榜：数据源为 Hacker News Show HN（Algolia API），聚焦个人创作者使用 Claude Code / Cursor 等
  AI Agent 亲手做出来的 Vibe Coding 独立作品/小产品，同时产出「总热度排行（历史总赞）」与「周增长量排行（近 7 天新晋与周增量）」。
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
HN_API = "https://hn.algolia.com/api/v1/search"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "myblog-hot-board",
}
LIMIT = 10

# Show HN 个人 Vibe Coding 作品检索词（聚焦「个人用 Agent 做出来的作品/应用/玩具」）
VIBE_HN_QUERIES = [
    "vibe coding",
    "vibecoded",
    "built with claude code",
    "with claude code",
    "built with cursor",
]

# 排除纯编程引擎/通用大厂 CLI 本身，聚焦个人创作者做出来的具体作品
VIBE_EXCLUDE_RE = re.compile(
    r"\b(official|benchmark|sdk|framework|wrapper for all)\b",
    re.I,
)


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


def detect_vibe_tool(title: str) -> str:
    low = title.lower()
    if "claude code" in low:
        return "Claude Code"
    if "cursor" in low:
        return "Cursor"
    if "codex" in low:
        return "Codex"
    if "claude" in low:
        return "Claude"
    if "bolt" in low or "lovable" in low or "v0" in low:
        return "AI Builder"
    return "Vibe Coding"


def clean_show_hn_title(title: str) -> str:
    return re.sub(r"^Show HN:\s*", "", (title or "").strip(), flags=re.I)


def fetch_vibe_coding(prev: dict[str, int], notes: dict[str, str]) -> tuple[list[dict], list[dict], dict[str, int]]:
    """从 Hacker News Show HN 抓取个人用 Agent 做的 Vibe Coding 作品，产出总热度 Top10 与本周热榜/周增长 Top10。"""
    import time

    now = int(time.time())
    week_ago = now - 7 * 86400
    all_pool: dict[str, dict] = {}
    week_pool: dict[str, dict] = {}

    def ingest(hits: list[dict], target: dict[str, dict]):
        for h in hits:
            oid = str(h.get("objectID") or "").strip()
            raw_title = (h.get("title") or "").strip()
            if not oid or not raw_title:
                continue
            pts = int(h.get("points") or 0)
            if pts < 2:
                continue
            title = clean_show_hn_title(raw_title)
            if VIBE_EXCLUDE_RE.search(title):
                continue
            hn_url = f"https://news.ycombinator.com/item?id={oid}"
            url = (h.get("url") or "").strip() or hn_url
            created_at = (h.get("created_at") or "")[:10]
            if oid not in target or pts > target[oid]["points"]:
                target[oid] = {
                    "id": f"hn:{oid}",
                    "title": title[:140],
                    "author": (h.get("author") or "maker").strip(),
                    "url": url,
                    "discussUrl": hn_url,
                    "tool": detect_vibe_tool(title),
                    "points": pts,
                    "comments": int(h.get("num_comments") or 0),
                    "date": created_at,
                }

    # 1) 历史总热度池（Show HN 全时段高赞个人 Vibe Coding 作品）
    for q in VIBE_HN_QUERIES:
        try:
            u = f"{HN_API}?query={urllib.parse.quote(q)}&tags=show_hn&hitsPerPage=15"
            data = json.loads(get(u, {"Accept": "application/json"}, timeout=20))
            ingest(data.get("hits") or [], all_pool)
        except Exception as e:
            print(f"[vibe-all] 查询失败 {q}: {e}")

    # 2) 近 7 天周榜池（最近一周新发布并获得热度的个人 Vibe Coding 作品）
    for q in ["vibe coding", "claude code", "cursor", "claude", "codex"]:
        try:
            u = (
                f"{HN_API}?query={urllib.parse.quote(q)}&tags=show_hn"
                f"&numericFilters=created_at_i>{week_ago}&hitsPerPage=15"
            )
            data = json.loads(get(u, {"Accept": "application/json"}, timeout=20))
            ingest(data.get("hits") or [], week_pool)
        except Exception as e:
            print(f"[vibe-week] 查询失败 {q}: {e}")

    if not all_pool and not week_pool:
        raise RuntimeError("Show HN Vibe Coding 作品未抓取到任何数据")

    # 合并快照并计算真实周增量：
    # - 若在过去 7 天新发布，其全部 points 即为本周新增热度（isNew=True）
    # - 否则若上周快照已有记录，用 curr - prev 作为周增量
    merged = {**all_pool, **week_pool}
    curr: dict[str, int] = {item["id"]: item["points"] for item in merged.values()}

    def enrich(item: dict, is_recent_week: bool) -> dict:
        vid = item["id"]
        pts = item["points"]
        if is_recent_week:
            growth = pts
            growth_text = f"+{fmt(pts)}"
        elif vid in prev:
            growth = max(0, pts - prev[vid])
            growth_text = f"+{fmt(growth)}"
        else:
            growth = None
            growth_text = "历史高赞"
        return {
            **item,
            "pointsText": fmt(pts),
            "growth": growth,
            "growthText": growth_text,
            "note": notes.get(vid, ""),
        }

    total_enriched = [enrich(v, k in week_pool) for k, v in merged.items()]
    by_total = sorted(total_enriched, key=lambda x: (x["points"], x["comments"]), reverse=True)[:LIMIT]

    # 周增长榜优先展示近 7 天新晋高赞作品 + 历史作品本周有明显增量的条目
    weekly_candidates = [
        enrich(v, k in week_pool)
        for k, v in merged.items()
        if (k in week_pool) or (v["id"] in prev and v["points"] > prev[v["id"]])
    ]
    if not weekly_candidates:
        weekly_candidates = total_enriched
    by_weekly = sorted(
        weekly_candidates,
        key=lambda x: (x["growth"] or 0, x["comments"], x["points"]),
        reverse=True,
    )[:LIMIT]
    return by_total, by_weekly, curr


def render_vibe_list(const_name: str, items: list[dict]) -> str:
    lines = []
    for rank, item in enumerate(items, 1):
        lines.append("\n".join([
            "  {",
            f"    rank: {rank},",
            f"    id: '{esc(item['id'])}',",
            f"    title: '{esc(item['title'])}',",
            f"    author: '{esc(item['author'])}',",
            f"    url: '{esc(item['url'])}',",
            f"    discussUrl: '{esc(item['discussUrl'])}',",
            f"    tool: '{esc(item['tool'])}',",
            f"    date: '{esc(item['date'])}',",
            f"    points: {item['points']},",
            f"    pointsText: '{esc(item['pointsText'])}',",
            f"    comments: {item['comments']},",
            f"    growth: {item['growth'] if item['growth'] is not None else 'null'},",
            f"    growthText: '{esc(item['growthText'])}',",
            f"    note: '{esc(item['note'])}',",
            "  },",
        ]))
    return f"export const {const_name}: VibeProject[] = [\n" + "\n".join(lines) + "\n];\n"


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
        "export interface VibeProject {\n"
        "  rank: number;\n"
        "  id: string;\n"
        "  title: string;\n"
        "  author: string;\n"
        "  url: string;\n"
        "  discussUrl: string;\n"
        "  tool: string;\n"
        "  date: string;\n"
        "  points: number;\n"
        "  pointsText: string;\n"
        "  comments: number;\n"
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
