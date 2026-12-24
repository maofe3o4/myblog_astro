/** 由 local-tools/fetch_hot.py 自动生成，note 字段为人工标注，重跑时按 repo / skill id 保留。 */
export interface TrendingRepo {
  rank: number;
  repo: string;
  url: string;
  description: string;
  language: string;
  stars: number;
  starsText: string;
  weeklyStars: number;
  weeklyText: string;
  note: string;
}

export interface SkillItem {
  rank: number;
  id: string;
  name: string;
  source: string;
  url: string;
  description: string;
  installs: string;
  growth: number | null;
  growthText: string;
  note: string;
}

export const HOT_UPDATED_AT = '2026-12-24';

export const GITHUB_WEEKLY: TrendingRepo[] = [
  {
    rank: 1,
    repo: 'Ray-lea/Argus',
    url: 'https://github.com/Ray-lea/Argus',
    description: '现代 Windows 任务管理器 · A modern task manager for Windows, built with Rust and GPUI Kit.',
    language: 'Rust',
    stars: 35664,
    starsText: '35.7k',
    weeklyStars: 11651,
    weeklyText: '11.7k',
    note: 'Rust + GPUI 写的现代 Windows 任务管理器，系统 UI 与性能工程样本',
  },
  {
    rank: 2,
    repo: 'Leonxlnx/cinetic',
    url: 'https://github.com/Leonxlnx/cinetic',
    description: 'Cinematic launch films and motion design from code, directed by your coding agent.',
    language: 'TypeScript',
    stars: 12088,
    starsText: '12.1k',
    weeklyStars: 9219,
    weeklyText: '9.2k',
    note: '用代码导演发布影片与动效，让编码 Agent 直接产出视觉内容',
  },
  {
    rank: 3,
    repo: 'shanraisshan/claude-code-best-practice',
    url: 'https://github.com/shanraisshan/claude-code-best-practice',
    description: 'from vibe coding to agentic engineering - practice makes claude perfect',
    language: 'HTML',
    stars: 75592,
    starsText: '75.6k',
    weeklyStars: 4733,
    weeklyText: '4.7k',
    note: '从 vibe coding 走向 agentic engineering 的实践合集',
  },
  {
    rank: 4,
    repo: 'openai/plugins',
    url: 'https://github.com/openai/plugins',
    description: 'OpenAI Plugins',
    language: 'JavaScript',
    stars: 13024,
    starsText: '13.0k',
    weeklyStars: 3459,
    weeklyText: '3.5k',
    note: 'OpenAI Plugins 官方仓库，回看 Agent 插件生态的起点',
  },
  {
    rank: 5,
    repo: 'fastrepl/anarlog',
    url: 'https://github.com/fastrepl/anarlog',
    description: 'Open-source, local-first AI notepad for private meetings. Bot-free, local SQLite, BYOK & native Rust/GPUI alternative to Granola.',
    language: 'Rust',
    stars: 13942,
    starsText: '13.9k',
    weeklyStars: 3416,
    weeklyText: '3.4k',
    note: '本地优先的私密会议 AI 记事本，Rust/GPUI + SQLite + BYOK',
  },
  {
    rank: 6,
    repo: 'sickn33/agentic-awesome-skills',
    url: 'https://github.com/sickn33/agentic-awesome-skills',
    description: '3,925+ reusable AI agent skills for Claude Code, Codex, Cursor and Gemini CLI. AAS Core adds local catalog discovery, agent-owned selection and plan preview. CLI, MCP and plugins.',
    language: 'Python',
    stars: 54834,
    starsText: '54.8k',
    weeklyStars: 2983,
    weeklyText: '3.0k',
    note: '3925+ 可复用 Agent Skills 目录，含本地检索与计划预览',
  },
  {
    rank: 7,
    repo: 'HKUDS/Vibe-Trading',
    url: 'https://github.com/HKUDS/Vibe-Trading',
    description: '"Vibe-Trading: Your Personal Trading Agent"',
    language: 'Python',
    stars: 43306,
    starsText: '43.3k',
    weeklyStars: 2785,
    weeklyText: '2.8k',
    note: '个人交易 Agent，看 LLM 在金融决策场景的落地',
  },
  {
    rank: 8,
    repo: 'kalil0321/reverse-api-engineer',
    url: 'https://github.com/kalil0321/reverse-api-engineer',
    description: 'Reverse engineer any website into a typed API client. Works with Claude Code, Codex, Cursor and OpenCode.',
    language: 'Python',
    stars: 9384,
    starsText: '9.4k',
    weeklyStars: 2748,
    weeklyText: '2.7k',
    note: '把任意网站逆向成带类型的 API 客户端，适配主流编码 Agent',
  },
  {
    rank: 9,
    repo: 'google-gemini/gemini-skills',
    url: 'https://github.com/google-gemini/gemini-skills',
    description: 'Skills for the Gemini API, SDK and model/agent interactions',
    language: 'Python',
    stars: 7992,
    starsText: '8.0k',
    weeklyStars: 2498,
    weeklyText: '2.5k',
    note: 'Google 官方 Gemini API 与 Agent 交互技能集',
  },
  {
    rank: 10,
    repo: 'deepseek-ai/3FS',
    url: 'https://github.com/deepseek-ai/3FS',
    description: 'A high-performance distributed file system designed to address the challenges of AI training and inference workloads.',
    language: 'C++',
    stars: 12647,
    starsText: '12.6k',
    weeklyStars: 1847,
    weeklyText: '1.8k',
    note: '面向 AI 训练与推理的高性能分布式文件系统，DeepSeek 基础设施',
  },
];

export const SKILLS_UPDATED_AT = '2026-12-24';

export const SKILLS_TOP: SkillItem[] = [
  {
    rank: 1,
    id: 'vercel-labs/skills::find-skills',
    name: 'find-skills',
    source: 'vercel-labs/skills',
    url: 'https://skills.sh/vercel-labs/skills/find-skills',
    description: 'Find Skills This skill helps you discover and install skills from the open agent skills ecosystem. When to Use This Skill Use…',
    installs: '4914.9K',
    growth: null,
    growthText: '首期基线',
    note: 'Agent Skills 生态的入口技能，教 AI 自己查找并安装合适技能',
  },
  {
    rank: 2,
    id: 'vercel-labs/agent-browser::agent-browser',
    name: 'agent-browser',
    source: 'vercel-labs/agent-browser',
    url: 'https://skills.sh/vercel-labs/agent-browser/agent-browser',
    description: 'Browser Automation with agent-browser The CLI uses Chrome/Chromium via CDP directly. Install via npm i -g agent-browser , brew…',
    installs: '2241.2K',
    growth: null,
    growthText: '首期基线',
    note: '基于 CDP 直连 Chrome 的浏览器自动化，Agent 操作网页的常用底座',
  },
  {
    rank: 3,
    id: 'heygen-com/hyperframes::hyperframes-cli',
    name: 'hyperframes-cli',
    source: 'heygen-com/hyperframes',
    url: 'https://skills.sh/heygen-com/hyperframes/hyperframes-cli',
    description: 'HyperFrames CLI Everything runs through npx hyperframes . Requires Node.js >= 22 and FFmpeg. Workflow Scaffold — npx hyperframes…',
    installs: '2031.3K',
    growth: null,
    growthText: '首期基线',
    note: 'HyperFrames 视频工作流 CLI：npx 初始化、渲染与导出',
  },
  {
    rank: 4,
    id: 'heygen-com/hyperframes::hyperframes',
    name: 'hyperframes',
    source: 'heygen-com/hyperframes',
    url: 'https://skills.sh/heygen-com/hyperframes/hyperframes',
    description: 'HyperFrames HTML is the source of truth for video. A composition is an HTML file with data-* attributes for timing, a GSAP…',
    installs: '2007.5K',
    growth: null,
    growthText: '首期基线',
    note: '用 HTML + data-* 与 GSAP 时间轴声明视频，前端做视频生成的新范式',
  },
  {
    rank: 5,
    id: 'heygen-com/hyperframes::media-use',
    name: 'media-use',
    source: 'heygen-com/hyperframes',
    url: 'https://skills.sh/heygen-com/hyperframes/media-use',
    description: 'media-use Resolve media needs into frozen local files. One verb, four types, zero context noise. When to use Call resolve…',
    installs: '1903.8K',
    growth: null,
    growthText: '首期基线',
    note: '把视频素材解析为本地冻结文件，减少生成时的上下文噪音',
  },
  {
    rank: 6,
    id: 'heygen-com/hyperframes::hyperframes-registry',
    name: 'hyperframes-registry',
    source: 'heygen-com/hyperframes',
    url: 'https://skills.sh/heygen-com/hyperframes/hyperframes-registry',
    description: 'HyperFrames Registry The registry provides reusable blocks and components installable via hyperframes add <name> . Blocks —…',
    installs: '1766.2K',
    growth: null,
    growthText: '首期基线',
    note: '可复用视频块与组件注册表，hyperframes add 即装即用',
  },
  {
    rank: 7,
    id: 'mattpocock/skills::grill-me',
    name: 'grill-me',
    source: 'mattpocock/skills',
    url: 'https://skills.sh/mattpocock/skills/grill-me',
    description: 'Interview me relentlessly about every aspect of this plan until we reach a shared understanding. Walk down each branch of the…',
    installs: '1761.8K',
    growth: null,
    growthText: '首期基线',
    note: '不留情面的追问式评审：把方案设计树的每个分支逼到清晰',
  },
  {
    rank: 8,
    id: 'mattpocock/skills::grill-with-docs',
    name: 'grill-with-docs',
    source: 'mattpocock/skills',
    url: 'https://skills.sh/mattpocock/skills/grill-with-docs',
    description: 'Interview me relentlessly about every aspect of this plan until we reach a shared understanding. Walk down each branch of the…',
    installs: '1491.5K',
    growth: null,
    growthText: '首期基线',
    note: '带文档依据的追问式评审，适合需求澄清与方案定稿',
  },
  {
    rank: 9,
    id: 'mattpocock/skills::improve-codebase-architecture',
    name: 'improve-codebase-architecture',
    source: 'mattpocock/skills',
    url: 'https://skills.sh/mattpocock/skills/improve-codebase-architecture',
    description: 'Improve Codebase Architecture Explore a codebase like an AI would, surface architectural friction, discover opportunities for…',
    installs: '1413.4K',
    growth: null,
    growthText: '首期基线',
    note: '以 AI 视角审视代码库，定位架构摩擦与可测试性改进点',
  },
  {
    rank: 10,
    id: 'mattpocock/skills::tdd',
    name: 'tdd',
    source: 'mattpocock/skills',
    url: 'https://skills.sh/mattpocock/skills/tdd',
    description: 'Test-Driven Development Philosophy Core principle : Tests should verify behavior through public interfaces, not implementation…',
    installs: '1392.1K',
    growth: null,
    growthText: '首期基线',
    note: '测试驱动开发方法论：通过公开接口验证行为，而非实现细节',
  },
];
