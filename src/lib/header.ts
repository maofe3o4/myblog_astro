// 头部交互统一入口：主题切换 / 内嵌搜索 / 导航选中药丸 / 内容入场动画。
// 之所以拆成模块、由 BaseLayout 中「会打包的 prefetch 脚本」import 调用，
// 是因为本项目里 Astro 对组件内的普通 <script> 经常静默不打包（prefetch 这种含外部 import 的脚本才会可靠进包）。

type SearchItem = {
  title: string;
  url: string;
  description: string;
  tags: string[];
  category: string;
  type: string;
  date: string;
};

export function initHeader(): void {
  // ---------- 内容入场：每次 astro:page-load 给 #main 重放 .is-entering ----------
  // 动画结束后移除 .is-entering，避免 animation: both 在部分浏览器中影响子元素 position: fixed 锚定视口
  const entranceMain = () => {
    const main = document.getElementById('main');
    if (!main) return;
    main.classList.remove('is-entering');
    void main.offsetWidth; // 强制重排以重放动画
    main.classList.add('is-entering');
    main.addEventListener(
      'animationend',
      () => main.classList.remove('is-entering'),
      { once: true }
    );
  };

  // ---------- 主题切换：从点击处圆形展开 ----------
  const themeBtn = document.getElementById('theme-toggle');
  themeBtn?.addEventListener('click', (e) => {
    const root = document.documentElement;
    const next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    const apply = () => {
      root.setAttribute('data-theme', next);
      try { localStorage.setItem('sf-theme', next); } catch (err) {}
    };

    const doc = document as Document & {
      startViewTransition?: (cb: () => void) => { ready: Promise<void> };
    };
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!doc.startViewTransition || reduced) {
      apply();
      return;
    }

    const { clientX: x, clientY: y } = e as MouseEvent;
    const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    const transition = doc.startViewTransition(apply);
    transition.ready.then(() => {
      root.animate(
        {
          clipPath: [
            `circle(0px at ${x}px ${y}px)`,
            `circle(${radius}px at ${x}px ${y}px)`,
          ],
        },
        {
          duration: 520,
          easing: 'cubic-bezier(0.5, 0, 0.9, 0.35)',
          pseudoElement: '::view-transition-new(root)',
        }
      );
    });
  });

  // ---------- 全局命令面板搜索（⌘K / Ctrl+K） ----------
  const SEARCH_INDEX: SearchItem[] = (() => {
    try {
      return JSON.parse(document.getElementById('search-data')?.textContent || '[]');
    } catch {
      return [];
    }
  })();

  type QuickAction = { title: string; meta: string; badge: string; url?: string; action?: 'theme' };
  const QUICK_ACTIONS: QuickAction[] = [
    { title: '首页', meta: '返回雪上加霜首页', badge: '导航', url: '/' },
    { title: '笔记归档', meta: '按分类与标签浏览技术笔记', badge: '导航', url: '/notes' },
    { title: '随笔归档', meta: '按时间线阅读日常随笔', badge: '导航', url: '/essays' },
    { title: '前沿热点', meta: 'GitHub 周榜 & Agent Skills 热榜', badge: '导航', url: '/hot' },
    { title: '精选书签', meta: 'AI、学术、开发、装机与创作常用网站导航', badge: '导航', url: '/tools' },
    { title: '切换明暗主题', meta: '在浅色纸感与深色冷石墨间切换', badge: '命令', action: 'theme' },
  ];

  const palette = document.getElementById('cmd-palette');
  const backdrop = document.getElementById('cmd-backdrop');
  const searchToggle = document.getElementById('search-toggle');
  const input = document.getElementById('site-search') as HTMLInputElement | null;
  const results = document.getElementById('search-results');
  const empty = document.getElementById('search-empty');
  const sectionLabel = document.getElementById('cmd-section-label');

  let selectedIdx = 0;

  const escapeHtml = (s: string) =>
    s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c] ?? c));

  const highlight = (text: string, q: string) => {
    const safe = escapeHtml(text);
    if (!q) return safe;
    const escQ = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return safe.replace(new RegExp(`(${escQ})`, 'gi'), '<mark>$1</mark>');
  };

  const syncSelection = () => {
    if (!results) return;
    const items = [...results.querySelectorAll<HTMLElement>('.cmd__item')];
    if (!items.length) { selectedIdx = -1; return; }
    selectedIdx = ((selectedIdx % items.length) + items.length) % items.length;
    items.forEach((el, idx) => {
      const on = idx === selectedIdx;
      el.classList.toggle('is-selected', on);
      if (on) el.scrollIntoView({ block: 'nearest' });
    });
  };

  const render = (q: string) => {
    if (!results || !empty) return;
    const query = q.trim().toLowerCase();
    selectedIdx = 0;

    if (!query) {
      if (sectionLabel) sectionLabel.textContent = '快捷导航与命令';
      results.innerHTML = QUICK_ACTIONS.map((a, i) =>
        a.url
          ? `<li><a class="cmd__item${i === 0 ? ' is-selected' : ''}" href="${a.url}"><span class="cmd__item-main"><span class="cmd__item-title">${a.title}</span><span class="cmd__item-meta">${a.meta}</span></span><span class="cmd__item-badge">${a.badge}</span></a></li>`
          : `<li><button type="button" class="cmd__item${i === 0 ? ' is-selected' : ''}" data-cmd-action="${a.action}"><span class="cmd__item-main"><span class="cmd__item-title">${a.title}</span><span class="cmd__item-meta">${a.meta}</span></span><span class="cmd__item-badge">${a.badge}</span></button></li>`
      ).join('');
      results.hidden = false;
      empty.hidden = true;
      return;
    }

    const hits = SEARCH_INDEX.filter((it) => {
      const hay = (
        it.title + ' ' + it.description + ' ' + it.tags.join(' ') + ' ' + it.category + ' ' + it.type
      ).toLowerCase();
      return hay.includes(query);
    }).slice(0, 10);

    if (sectionLabel) sectionLabel.textContent = hits.length ? `匹配到 ${hits.length} 篇文章` : '搜索结果';
    results.innerHTML = hits
      .map((it, i) => {
        const meta = [it.category, it.date, it.description].filter(Boolean).join(' · ');
        return `<li><a class="cmd__item${i === 0 ? ' is-selected' : ''}" href="${it.url}"><span class="cmd__item-main"><span class="cmd__item-title">${highlight(it.title, query)}</span><span class="cmd__item-meta">${escapeHtml(meta)}</span></span><span class="cmd__item-badge">${escapeHtml(it.type)}</span></a></li>`;
      })
      .join('');
    results.hidden = hits.length === 0;
    empty.hidden = hits.length > 0;
  };

  const openSearch = () => {
    if (!palette) return;
    palette.hidden = false;
    if (input) input.value = '';
    render('');
    requestAnimationFrame(() => input?.focus());
  };
  const closeSearch = () => {
    if (!palette || palette.hidden) return;
    palette.hidden = true;
    if (input) input.value = '';
  };

  searchToggle?.addEventListener('click', (e) => {
    e.stopPropagation();
    palette?.hidden ? openSearch() : closeSearch();
  });
  backdrop?.addEventListener('click', closeSearch);

  results?.addEventListener('click', (e) => {
    const btn = (e.target as HTMLElement).closest<HTMLElement>('[data-cmd-action]');
    if (btn?.dataset.cmdAction === 'theme') {
      closeSearch();
      document.getElementById('theme-toggle')?.click();
    } else if ((e.target as HTMLElement).closest('a.cmd__item')) {
      closeSearch();
    }
  });

  document.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      palette?.hidden ? openSearch() : closeSearch();
      return;
    }
    if (!palette || palette.hidden) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      closeSearch();
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      selectedIdx++;
      syncSelection();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      selectedIdx--;
      syncSelection();
    } else if (e.key === 'Enter') {
      const active = results?.querySelector<HTMLElement>('.cmd__item.is-selected');
      if (active) {
        e.preventDefault();
        active.click();
      }
    }
  });

  input?.addEventListener('input', () => render(input.value));

  // ---------- 导航选中药丸：随 .is-active 平滑滑动到当前项 ----------
  const moveIndicator = () => {
    const nav = document.querySelector('.nav');
    const indicator = nav?.querySelector<HTMLElement>('.nav__indicator');
    const active = nav?.querySelector<HTMLElement>('.nav__link.is-active');
    if (!nav || !indicator) return;
    if (!active) {
      indicator.style.opacity = '0';
      indicator.style.width = '0px';
      return;
    }
    indicator.style.width = active.offsetWidth + 'px';
    indicator.style.transform = `translateY(-50%) translateX(${active.offsetLeft}px)`;
    indicator.style.opacity = '1';
  };

  const syncHeader = () => {
    const path = location.pathname;
    document.querySelectorAll<HTMLAnchorElement>('.nav__link').forEach((a) => {
      const href = a.getAttribute('href') ?? '';
      const active = href === '/' ? path === '/' : path === href || path.startsWith(href + '/');
      a.classList.toggle('is-active', active);
    });
    closeSearch();
    moveIndicator();
  };

  document.addEventListener('astro:page-load', () => {
    syncHeader();
    entranceMain();
  });

  // 首次加载与字体就绪后定位药丸（字体加载会改变链接宽度）
  syncHeader();
  entranceMain();
  window.addEventListener('resize', moveIndicator);
  if (document.fonts?.ready) document.fonts.ready.then(moveIndicator);
}
