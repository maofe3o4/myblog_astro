/**
 * 站点级配置 —— 集中管理博客元信息，方便后续迭代时统一修改。
 */
export const SITE = {
  /** 站名（取自动漫角色 小鸟游六花 / Takanashi Rikka） */
  name: '雪上加霜',
  /** 英文副名 */
  nameEn: 'Rikka',
  /** 一句话简介 */
  tagline: '相逢已是上上签，何必执着事事圆',
  /** 站长 */
  author: '雪上加霜',
  /** 描述（用于 SEO / meta） */
  description: '相逢已是上上签，何必执着事事圆。记录代码、设计与日常的技术博客',
  /** 语言 */
  lang: 'zh-CN',
  /** 社交链接（按需增删） */
  links: {
    github: 'https://github.com/maofe3o4',
    email: '2949376275@qq.com',
  },
} as const;

/** 顶部导航 */
export const NAV = [
  { label: '首页', href: '/' },
  { label: '随笔', href: '/essays' },
  { label: '笔记', href: '/notes' },
  { label: '热点', href: '/hot' },
  { label: '书签', href: '/tools' },
  { label: '关于', href: '/about' },
] as const;

/** 内容类型展示名 */
export const TYPE_LABEL: Record<'essay' | 'note', string> = {
  essay: '随笔',
  note: '笔记',
};

/**
 * 全局音乐播放器配置：
 *   - source: 'qiniu'  使用七牛云空间（src/data/music_playlist.json），零 VIP 限制；
 *                      线上 HTTPS 自动走 Vercel /qiniu-music 代理，解决七牛测试域名仅支持 HTTP 的混合内容问题
 *   - source: 'netease' 回退使用网易云歌单（Meting 兼容 API）
 */
export const MUSIC = {
  /** 是否启用右下角播放器 */
  enabled: true,
  /** 音源模式：'qiniu'（七牛云 music-self 自托管空间） | 'netease'（网易云歌单） */
  source: 'qiniu' as 'qiniu' | 'netease',
  /** 七牛云空间配置 */
  qiniu: {
    bucket: 'music-self',
    region: 'z2', // 华南-广东
    domain: 'http://tqniewuhz.hn-bkt.clouddn.com',
    /** Vercel HTTPS 代理前缀（对应 vercel.json rewrites，避免 HTTPS 站点播放 HTTP 音频被浏览器拦截） */
    proxyPrefix: '/qiniu-music',
    /** 歌曲未配封面时的默认封面（留空时显示简洁音乐符号图标） */
    defaultCover: '',
  },
  /** 以下为网易云 / 随笔单曲 Meting 兼容接口配置（保留供随笔 neteaseId 与切回网易云时使用） */
  id: '18492923389',
  type: 0,
  api: 'https://api.injahow.cn/meting',
  fallbacks: [
    'https://meting.qjqq.cn',
    'https://api-meting.qjqq.cn/meting',
    'https://meting.zjson.net',
  ],
} as const;

/** 首页 Hero 展示资料（头像 / 昵称 / 签名 / 外链） */
export const PROFILE = {
  /** 头像路径（放在 public/ 下） */
  avatar: '/六花.gif',
  /** 昵称 */
  nickname: '六花',
  /** 签名（展示在昵称下方） */
  signature: '相逢已是上上签，何必执着事事圆，记录代码、设计与日常',
  /** Hero 顶部小标（eyebrow）：可自由改写整行文案（含 ✦ 与英文副名 / 主题标签） */
  eyebrow: '✦ Rikka · CODING · THINKING · LEARNING',
  /** 外链（按需增删，icon 可选：github / mail / bilibili / twitter / rss） */
  links: [
    { label: 'GitHub', href: 'https://github.com/maofe3o4', icon: 'github' },
    { label: '哔哩哔哩', href: 'https://www.bilibili.com/646326155', icon: 'bilibili' },
  ],
} as const;

/** 书签页（路由 /tools）：集中收纳常用网站与效率资源。按需增删分组与链接即可。 */
export const TOOLS = [
  {
    id: 'ai',
    title: 'AI 与大模型',
    colorIndex: 1,
    links: [
      { label: 'NotebookLM', href: 'https://notebook.google.com', desc: 'Google 出品的 AI 笔记与文献知识库' },
      { label: 'Hugging Face', href: 'https://huggingface.co', desc: '全球开源模型、数据集与 Demo 社区' },
      { label: 'ModelScope 魔搭', href: 'https://modelscope.cn', desc: '阿里开源模型社区，国内高速下载' },
      { label: '百度飞桨 AI Studio', href: 'https://aistudio.baidu.com', desc: '免费算力与深度学习实训平台' },
      { label: '阿里云百炼', href: 'https://bailian.console.aliyun.com', desc: '大模型 API 接入与应用开发控制台' },
      { label: 'Dify Cloud', href: 'https://cloud.dify.ai', desc: '可视化 LLM 工作流与 Agent 编排平台' },
      { label: 'Artificial Analysis', href: 'https://artificialanalysis.ai/zh/', desc: '权威大模型速度、价格与能力基准评测' },
      { label: 'CC Switch', href: 'https://ccswitch.io/zh/', desc: 'Claude Code 等 AI 编程客户端配置切换工具' },
    ],
  },
  {
    id: 'academic',
    title: '学术与论文',
    colorIndex: 3,
    links: [
      { label: 'Overleaf', href: 'https://www.overleaf.com', desc: '在线 LaTeX 论文协作排版平台' },
      { label: 'Web of Science', href: 'https://access.clarivate.com', desc: '科睿唯安核心引文与学术文献检索' },
      { label: 'Nature', href: 'https://www.nature.com', desc: '国际顶级自然科学学术期刊' },
      { label: 'OpenAlex', href: 'https://openalex.org', desc: '完全开放的全球学术论文与引文图谱' },
      { label: 'ResearchGate', href: 'https://www.researchgate.net', desc: '科研人员论文分享与学术交流社区' },
      { label: 'X-MOL 学术平台', href: 'https://www.x-mol.com', desc: '化学与材料领域期刊追踪、文献检索' },
      { label: 'OALib', href: 'https://www.oalib.com', desc: '开放获取学术论文免费检索库' },
      { label: 'Sci-Hub', href: 'https://sci-hub.st', desc: '学术文献 DOI 快速检索入口' },
      { label: 'Zotero', href: 'https://www.zotero.org/download/', desc: '开源跨平台文献收集与引用管理工具' },
      { label: 'Zotero 中文插件市场', href: 'https://github.com/syt2/zotero-addons/releases', desc: '一站式安装与管理 Zotero 生态插件' },
      { label: 'TeX Live 镜像', href: 'https://ctan.org/texarchive/systems/texlive/Images', desc: 'CTAN 官方 TeX Live 离线镜像下载' },
    ],
  },
  {
    id: 'dev',
    title: '开发与云服务',
    colorIndex: 5,
    links: [
      { label: 'Vercel', href: 'https://vercel.com', desc: '前端与 Astro 静态站一键托管平台' },
      { label: 'Cloudflare', href: 'https://cloudflare.com', desc: '全球 CDN、DNS 解析与边缘计算服务' },
      { label: 'DNSHE', href: 'https://dnshe.com', desc: '免费二级域名申请与 DNS 解析托管' },
      { label: '七牛云', href: 'https://qiniu.com', desc: '对象存储、图床与国内 CDN 加速' },
      { label: 'InfiniCLOUD', href: 'https://infini-cloud.net/en/', desc: '日本免费 WebDAV 网盘，适合同步备份' },
      { label: '南京大学开源镜像站', href: 'https://mirrors.nju.edu.cn/', desc: '高速稳定的高校开源软件与系统镜像源' },
      { label: 'Miniforge', href: 'https://conda-forge.org/miniforge/', desc: '轻量纯净的 Conda / Mamba Python 环境' },
      { label: '代码随想录', href: 'https://www.programmercarl.com', desc: '系统化算法与数据结构刷题攻略' },
      { label: 'OSCHINA 开源中国', href: 'https://www.oschina.net', desc: '中文开源技术资讯与项目社区' },
    ],
  },
  {
    id: 'software',
    title: '装机与效率软件',
    colorIndex: 6,
    links: [
      { label: 'NEXT, ITELLYOU', href: 'https://next.itellyou.cn/Original/', desc: '纯净原版 Windows / Office 系统镜像站' },
      { label: 'Office Tool Plus', href: 'https://otp.landian.vip/zh-cn', desc: '一键部署与管理 Office 套件神器' },
      { label: 'Everything', href: 'https://www.voidtools.com/zh-cn/downloads/', desc: '毫秒级 Windows 本地文件极速搜索' },
      { label: 'Bandizip 经典版', href: 'https://www.bandisoft.com/bandizip/old/', desc: '无广告轻量高速解压缩软件（v6 经典版）' },
      { label: 'Mem Reduct', href: 'https://github.com/henrypp/memreduct/releases', desc: '轻量开源 Windows 实时内存清理工具' },
      { label: 'Windows Update Blocker', href: 'https://github.com/Hudrig0/Windows-Update-Blocker', desc: '一键禁止或恢复 Windows 自动更新' },
      { label: 'PotPlayer', href: 'https://potplayer.tv/?lang=zh_CN', desc: 'Windows 平台全能本地高清视频播放器' },
      { label: 'OpenScreen', href: 'https://getopenscreen.com/zh-cn/', desc: '开源高颜值屏幕录制与缩放演示工具' },
      { label: 'Capptivo', href: 'https://capptivo.com/zh/install/', desc: '轻量精美的桌面截图与演示录制工具' },
      { label: 'ScreenArc', href: 'https://github.com/tamnguyenvan/screenarc/releases', desc: '带平滑镜头聚焦动效的开源录屏软件' },
      { label: 'ClashSource', href: 'https://clashsource.com/zh-CN/', desc: '网络代理客户端与配置资源导航' },
      { label: 'FlClash', href: 'https://flclash.dev/', desc: '基于 Flutter 的跨平台多端代理客户端' },
    ],
  },
  {
    id: 'exam',
    title: '考证与备考',
    colorIndex: 2,
    links: [
      { label: '软考报名网', href: 'https://bm.ruankao.org.cn', desc: '全国计算机技术与软件资格考试官方报名' },
      { label: '信管网题库', href: 'https://www.cnitpm.com/exam/', desc: '软考历年真题、每日一练与解析' },
      { label: '软考达人', href: 'https://ruankaodaren.com/exam/', desc: '软考在线刷题与高频考点备考平台' },
      { label: 'NISP 信息安全', href: 'https://www.nisp.org.cn', desc: '国家信息安全水平考试官方网站' },
      { label: '全国大学英语四六级', href: 'https://cet.neea.edu.cn', desc: 'CET-4 / CET-6 官方报名与成绩查询' },
    ],
  },
  {
    id: 'media',
    title: '素材、影音与创作',
    colorIndex: 4,
    links: [
      { label: 'Iconfont 阿里图标库', href: 'https://www.iconfont.cn', desc: '海量免费矢量图标与在线字体库' },
      { label: 'ICO51', href: 'https://www.ico51.cn', desc: '在线图片转透明 ICO 网站图标工具' },
      { label: '影视飓风素材库', href: 'https://www.ysjf.com/material/', desc: '高质量视频剪辑、音效与空镜素材' },
      { label: 'MidiShow', href: 'https://www.midishow.com', desc: 'MIDI 音乐乐谱在线试听与下载社区' },
      { label: 'SCDN 图床', href: 'https://img.scdn.io', desc: '免费图片托管与博客外链图床' },
      { label: 'Webtor', href: 'https://webtor.io', desc: '无需客户端，浏览器直接在线播磁力/种子' },
      { label: '抖音创作者中心', href: 'https://creator.douyin.com', desc: '短视频发布、数据复盘与创作者后台' },
      { label: '微信公众号平台', href: 'https://mp.weixin.qq.com', desc: '公众号图文排版、发布与运营后台' },
    ],
  },
] as const;

/** 用户可调设置默认值（实际值存 localStorage，可在导航栏「设置」面板修改） */
export const SETTINGS_DEFAULTS = {
  /** 下雨特效 */
  bgRain: true,
  /** 特效强度 1（弱）~ 5（强） */
  bgIntensity: 3,
  /** 鼠标悬停头像时显示的文字 */
  avatarTip: 'Hello world！',
  /** 文字风格：serif（衬线标题）| sans（全无衬线现代风） */
  fontStyle: 'serif',
  /** 主题主色色相：0~360（HSL 色相，默认 211 ≈ 邪王真眼·苍蓝） */
  accentHue: 211,
} as const;
