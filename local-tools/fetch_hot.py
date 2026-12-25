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
- Vibe Coding 榜：数据源为 vibetrend.dev（/trending 与 /trending/week），聚焦个人与独立开发者用 AI Agent
  做出来的真实 Vibe Coding 作品，产出「总热度排行（按总 ★ 降序）」与「周增长量排行（本周趋势榜 + 快照周增量）」，
  并为每个作品提供简洁中文说明（人工标注优先，新上榜项目自动翻译兜底）。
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
VIBETREND_BASE = "https://www.vibetrend.dev"
VIBETREND_TOTAL_URL = f"{VIBETREND_BASE}/trending"
VIBETREND_WEEK_URL = f"{VIBETREND_BASE}/trending/week"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
}
LIMIT = 10

# 精选 Vibe Coding 作品中文说明（按 vibetrend slug 匹配，确保高质量中文表达；新项目自动翻译兜底）
VIBE_ZH_NOTES: dict[str, str] = {
    "taste-skill": "专治 AI 生成「廉价模板感界面」的前端审美框架，让编码 Agent 产出高质感 UI",
    "graphify": "把整个代码库转成可交互查询的知识图谱，帮助 AI 编程助手精准理解大型项目结构",
    "chimera": "基于人类声道物理建模的浏览器端语音合成器，纯网页即可把玩声学发声原理",
    "horizon": "用 Rust 100% 原版特性复刻重写的《我的世界》Java Edition 26.3 引擎",
    "ai-video-breakdown-video-to-prompt-rea-video": "将参考视频自动拆解为逐镜头分镜脚本、提示词与完整制作方案",
    "voicestudio": "开源本地语音克隆、配音、语音转文字与有声书制作一体工具，完全本地运行",
    "andee": "免 Root 直接在安卓手机端运行的开源 AI Agent，可自主操作手机完成任务",
    "open-compute": "单个 Rust 二进制即可自托管的开源 Cloudflare Workers 无服务器运行平台",
    "hindsight": "为 AI Agent 打造的长期记忆系统，让助手跨会话持续学习并记住上下文",
    "ecc": "面向 AI 编码 Agent 的操作层，集成技能管理、记忆、任务规划与安全护栏",
    "cleanyourtv": "通过 Wi-Fi 一键给安卓电视与 Google TV 去除广告和预装臃肿软件",
    "aerial": "致敬 Apple tvOS 的极简无广告国产安卓电视桌面，自带唯美航拍屏保",
    "opengym-2": "免费开源的健身训练记录 App，支持制定计划、记录组数且数据完全归自己所有",
    "ppt-master": "用 AI 将文档一键转换为原生可编辑的 PowerPoint 演示文稿，告别截图式 PPT",
    "hypit": "用 AI Agent 拆解爆款短视频结构，一条命令批量生成 100 个创意变体",
    "ui-ux-pro-max": "AI 驱动的专业级 UI/UX 设计智能工具包，内置多套高完成度设计系统规范",
    "a2o-neon-dance-ai": "AI 霓虹舞蹈与动作视觉生成小应用，轻松创作赛博感音乐律动视频",
    "audio2midi-free-local-audio-to-midi-plugin": "免费本地音频转 MIDI 插件，把人声或乐器录音直接变成可编辑乐谱轨道",
    "cleanslop": "自动检测并清理 AI 生成内容中冗余“水词”与机械套话的精炼工具",
}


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


def translate_zh_fallback(text: str) -> str:
    """新上榜英文作品的轻量中文翻译兜底（免 Key，失败时返回空字符串保留原简介）。"""
    clean = (text or "").strip()
    if not clean:
        return ""
    if re.search(r"[\u4e00-\u9fa5]", clean):
        return clean
    try:
        q = urllib.parse.quote(clean[:260])
        u = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=zh-CN&dt=t&q={q}"
        raw = get(u, {"Accept": "application/json"}, timeout=10)
        data = json.loads(raw)
        zh = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0]).strip()
        return zh
    except Exception:
        return ""


def parse_vibetrend_page(page_html: str) -> list[dict]:
    """解析 vibetrend.dev 榜单页面（/trending 或 /trending/week）。"""
    rows = re.split(r'(?=<div class="w-8 shrink-0 text-center sm:w-10">)', page_html)[1:]
    items: list[dict] = []
    seen: set[str] = set()
    for r in rows:
        chunk = r.split("</li>")[0]
        m_a = re.search(r'<a[^>]*hover:underline[^>]*href="(/app/([^"]+))"[^>]*>([^<]+)</a>', chunk)
        if not m_a:
            continue
        path, slug, raw_title = m_a.group(1), m_a.group(2).strip(), m_a.group(3)
        if slug in seen:
            continue
        seen.add(slug)

        title = html.unescape(raw_title).strip()
        m_tool = re.search(r'href="/built-with/[^"]+"[^>]*>.*?</span>([^<]+)</span>', chunk, re.S)
        tool = html.unescape(m_tool.group(1)).strip() if m_tool else "Vibe Coding"
        m_desc = re.search(r'<p class="mt-0\.5[^"]*"[^>]*>(.*?)</p>', chunk, re.S)
        desc = html.unescape(re.sub(r"<[^>]+>", "", m_desc.group(1))).strip() if m_desc else ""
        desc = re.sub(r"\s+", " ", desc)
        m_img = re.search(r'<img[^>]*src="(/media/[^"]+)"', chunk)
        thumb = f"{VIBETREND_BASE}{m_img.group(1)}" if m_img else ""

        plain = html.unescape(re.sub(r"<[^>]+>", " ", chunk))
        plain = re.sub(r"\s+", " ", plain)
        m_star = re.search(r"★\s*([\d.]+[KkMm]?)", plain)
        stars_text = m_star.group(1) if m_star else "0"
        stars = parse_installs(stars_text)
        m_date = re.search(r"([A-Z][a-z]{2}\s+\d{1,2},\s+\d{4})", plain)
        date_str = m_date.group(1) if m_date else ""

        items.append({
            "id": slug,
            "title": title,
            "url": f"{VIBETREND_BASE}{path}",
            "thumb": thumb,
            "tool": tool,
            "description": desc[:180],
            "stars": stars,
            "starsText": fmt(stars) if stars > 0 else stars_text,
            "date": date_str,
        })
    return items


def fetch_vibe_coding(prev: dict[str, int], notes: dict[str, str]) -> tuple[list[dict], list[dict], dict[str, int]]:
    """从 vibetrend.dev 抓取 Vibe Coding 作品双榜：
    - 总热度排行：从 /trending 与 /trending/week 汇总后按总 ★ 降序 Top10
    - 周增长量排行：直接采用 /trending/week 本周趋势 Top10，并叠加快照周增量
    """
    total_raw = parse_vibetrend_page(get(VIBETREND_TOTAL_URL, {"Accept": "text/html"}, timeout=25))
    week_raw = parse_vibetrend_page(get(VIBETREND_WEEK_URL, {"Accept": "text/html"}, timeout=25))
    if not total_raw and not week_raw:
        raise RuntimeError("vibetrend.dev 未解析到任何作品")

    merged: dict[str, dict] = {}
    for item in total_raw + week_raw:
        sid = item["id"]
        if sid not in merged or item["stars"] > merged[sid]["stars"]:
            merged[sid] = item

    curr: dict[str, int] = {sid: it["stars"] for sid, it in merged.items()}

    def enrich(item: dict, week_rank: int | None = None) -> dict:
        sid = item["id"]
        stars = item["stars"]
        growth = stars - prev[sid] if sid in prev else None
        if growth is not None:
            growth_text = f"+{fmt(growth)}" if growth >= 0 else fmt(growth)
        elif week_rank is not None:
            growth_text = f"本周趋势 #{week_rank}"
        else:
            growth_text = "首期基线"

        zh = notes.get(sid) or VIBE_ZH_NOTES.get(sid) or translate_zh_fallback(item["description"])
        return {
            **item,
            "growth": growth,
            "growthText": growth_text,
            "note": zh,
        }

    # 总热度排行：按总 ★ 降序取前 10
    by_total_raw = sorted(merged.values(), key=lambda x: x["stars"], reverse=True)[:LIMIT]
    week_rank_map = {it["id"]: idx for idx, it in enumerate(week_raw, 1)}
    by_total = [enrich(it, week_rank_map.get(it["id"])) for it in by_total_raw]

    # 周增长量排行：优先按真实周增量（有快照时），首期采用 vibetrend 官方本周趋势 Top10
    if any(it["id"] in prev and it["stars"] > prev[it["id"]] for it in week_raw[:30]):
        weekly_enriched = [enrich(it, idx) for idx, it in enumerate(week_raw, 1)]
        weekly_enriched.sort(key=lambda x: (x["growth"] is not None, x["growth"] or 0, x["stars"]), reverse=True)
        by_weekly = weekly_enriched[:LIMIT]
    else:
        by_weekly = [enrich(it, idx) for idx, it in enumerate(week_raw[:LIMIT], 1)]

    return by_total, by_weekly, curr


def render_vibe_list(const_name: str, items: list[dict]) -> str:
    lines = []
    for rank, item in enumerate(items, 1):
        lines.append("\n".join([
            "  {",
            f"    rank: {rank},",
            f"    id: '{esc(item['id'])}',",
            f"    title: '{esc(item['title'])}',",
            f"    url: '{esc(item['url'])}',",
            f"    thumb: '{esc(item['thumb'])}',",
            f"    tool: '{esc(item['tool'])}',",
            f"    description: '{esc(item['description'])}',",
            f"    date: '{esc(item['date'])}',",
            f"    stars: {item['stars']},",
            f"    starsText: '{esc(item['starsText'])}',",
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
        "  url: string;\n"
        "  thumb: string;\n"
        "  tool: string;\n"
        "  description: string;\n"
        "  date: string;\n"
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
