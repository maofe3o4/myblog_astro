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

  // ---------- 导航选中药丸：点击瞬间零延迟预动 + 420ms 指数缓出滑动 ----------
  let indicatorReady = false;
  const moveIndicator = (targetEl?: HTMLElement | null) => {
    const nav = document.querySelector<HTMLElement>('.nav');
    const indicator = nav?.querySelector<HTMLElement>('.nav__indicator');
    const active = targetEl !== undefined ? targetEl : nav?.querySelector<HTMLElement>('.nav__link.is-active');
    if (!nav || !indicator) return;
    if (!active) {
      indicator.style.opacity = '0';
      indicator.style.width = '0px';
      return;
    }
    indicator.style.width = `${active.offsetWidth}px`;
    indicator.style.height = `${Math.max(30, active.offsetHeight - 2)}px`;
    indicator.style.transform = `translate3d(${active.offsetLeft}px, -50%, 0)`;
    indicator.style.opacity = '1';

    if (!indicatorReady) {
      indicatorReady = true;
      // 首次落位完成后再启用过渡，防止首屏刷新时药丸从左侧飞入
      requestAnimationFrame(() => nav.classList.add('is-indicator-ready'));
    }
  };

  // 点击瞬间立刻预动滑块，无需苦等新页面 DOM 交换才启动，带来苹果级零延迟丝滑感
  document.querySelectorAll<HTMLAnchorElement>('.nav__link').forEach((link) => {
    link.addEventListener('click', (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
      document.querySelectorAll<HTMLAnchorElement>('.nav__link').forEach((a) =>
        a.classList.toggle('is-active', a === link)
      );
      moveIndicator(link);
    });
  });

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

  // ---------- 页面内丝滑滑动药丸 & 书签筛选（由主包统一驱动，确保生产构建 100% 生效） ----------
  let pageUiAc: AbortController | undefined;
  const initPageTabsAndFilters = () => {
    pageUiAc?.abort();
    pageUiAc = new AbortController();
    const { signal } = pageUiAc;

    // 1) 热点页：主 Tab & Vibe Coding 二级 Tab 滑动药丸
    const bindRadioGlider = (barId: string, radioName: string) => {
      const bar = document.getElementById(barId);
      const glider = bar?.querySelector<HTMLElement>('.tab-glider');
      const radios = [...document.querySelectorAll<HTMLInputElement>(`input[name="${radioName}"]`)];
      if (!bar || !glider || !radios.length) return () => {};

      let ready = false;
      const sync = () => {
        const checked = radios.find((r) => r.checked) ?? radios[0];
        const label = bar.querySelector<HTMLElement>(`label[for="${checked.id}"]`);
        if (!label || !label.offsetWidth) return;
        glider.style.width = `${label.offsetWidth}px`;
        glider.style.transform = `translate3d(${label.offsetLeft}px, 0, 0)`;
        glider.style.opacity = '1';
        if (!ready) {
          ready = true;
          requestAnimationFrame(() => bar.classList.add('is-ready'));
        }
      };

      radios.forEach((r) => r.addEventListener('change', sync, { signal }));
      window.addEventListener('resize', sync, { signal });
      sync();
      return sync;
    };

    const syncHotMain = bindRadioGlider('hot-tabbar', 'hot-period');
    const syncHotVibe = bindRadioGlider('vibe-seg', 'vibe-sort');
    document.getElementById('hot-vibe')?.addEventListener(
      'change',
      () => requestAnimationFrame(syncHotVibe),
      { signal }
    );

    // 2) 书签页：分类滑动药丸 + 即时关键词筛选
    const bmWrap = document.getElementById('bm-tabs');
    const bmGlider = document.getElementById('bm-glider');
    const bmQuery = document.getElementById('bm-query') as HTMLInputElement | null;
    const bmStat = document.getElementById('bm-stat');
    const bmEmpty = document.getElementById('bm-empty');
    const bmTabs = [...document.querySelectorAll<HTMLButtonElement>('.bm-tab')];
    const bmGroups = [...document.querySelectorAll<HTMLElement>('.bm-group')];

    let syncBm = () => {};
    if (bmWrap && bmQuery && bmTabs.length && bmGroups.length) {
      let activeCat = 'all';
      let bmReady = false;

      syncBm = (target?: HTMLElement | null) => {
        if (!bmGlider) return;
        const el = target ?? bmWrap.querySelector<HTMLElement>('.bm-tab.is-active');
        if (!el || !el.offsetWidth) return;
        const tc = el.style.getPropertyValue('--tc');
        if (tc) bmGlider.style.setProperty('--bm-accent', tc);
        else bmGlider.style.removeProperty('--bm-accent');
        bmGlider.style.width = `${el.offsetWidth}px`;
        bmGlider.style.height = `${el.offsetHeight}px`;
        bmGlider.style.transform = `translate3d(${el.offsetLeft}px, ${el.offsetTop}px, 0)`;
        bmGlider.style.opacity = '1';
        if (!bmReady) {
          bmReady = true;
          requestAnimationFrame(() => bmWrap.classList.add('is-ready'));
        }
      };

      const applyBmFilter = () => {
        const q = (bmQuery.value ?? '').trim().toLowerCase();
        let totalVisible = 0;
        for (const g of bmGroups) {
          const catOk = activeCat === 'all' || g.dataset.group === activeCat;
          const cards = [...g.querySelectorAll<HTMLElement>('.bm-card')];
          let groupVisible = 0;
          for (const c of cards) {
            const hit = catOk && (!q || (c.dataset.hay ?? '').includes(q));
            c.hidden = !hit;
            if (hit) {
              groupVisible++;
              totalVisible++;
            }
          }
          g.hidden = groupVisible === 0;
        }
        if (bmStat) {
          if (q || activeCat !== 'all') {
            bmStat.textContent = `${totalVisible} 项`;
            bmStat.hidden = false;
          } else {
            bmStat.hidden = true;
          }
        }
        if (bmEmpty) bmEmpty.hidden = totalVisible > 0;
      };

      for (const tab of bmTabs) {
        tab.addEventListener(
          'click',
          () => {
            activeCat = tab.dataset.cat ?? 'all';
            for (const t of bmTabs) {
              const on = t === tab;
              t.classList.toggle('is-active', on);
              t.setAttribute('aria-selected', String(on));
            }
            syncBm(tab);
            applyBmFilter();
          },
          { signal }
        );
      }

      bmQuery.addEventListener('input', applyBmFilter, { signal });
      bmQuery.addEventListener(
        'keydown',
        (e) => {
          if (e.key === 'Escape' && bmQuery.value) {
            bmQuery.value = '';
            applyBmFilter();
          }
        },
        { signal }
      );
      window.addEventListener('resize', () => syncBm(), { signal });
      syncBm();
    }

    // 3) 随笔时间线：年月滑动刻度药丸 + 九宫格多图灯箱 + 随笔内嵌音乐卡片（支持直链 / 网易云 / B站，并与全局播放器互斥）
    const mTabsWrap = document.getElementById('moment-tabs');
    const mGlider = document.getElementById('moment-glider');
    const mTabs = [...document.querySelectorAll<HTMLButtonElement>('.moment-tab')];
    const mCards = [...document.querySelectorAll<HTMLElement>('.moment')];
    const mYearGroups = [...document.querySelectorAll<HTMLElement>('.tl-year-group')];
    const mEmpty = document.getElementById('moment-empty');

    let syncMomentTabs = () => {};
    if (mTabsWrap && mTabs.length) {
      let mReady = false;
      syncMomentTabs = (target?: HTMLElement | null) => {
        if (!mGlider) return;
        const el = target ?? mTabsWrap.querySelector<HTMLElement>('.moment-tab.is-active');
        if (!el || !el.offsetWidth) return;
        mGlider.style.width = `${el.offsetWidth}px`;
        mGlider.style.height = `${el.offsetHeight}px`;
        mGlider.style.transform = `translate3d(${el.offsetLeft}px, ${el.offsetTop}px, 0)`;
        mGlider.style.opacity = '1';
        if (!mReady) {
          mReady = true;
          requestAnimationFrame(() => mTabsWrap.classList.add('is-ready'));
        }
      };

      for (const tab of mTabs) {
        tab.addEventListener(
          'click',
          () => {
            const f = tab.dataset.tfilter ?? 'all';
            for (const t of mTabs) {
              const on = t === tab;
              t.classList.toggle('is-active', on);
              t.setAttribute('aria-selected', String(on));
            }
            syncMomentTabs(tab);
            let shown = 0;
            for (const card of mCards) {
              const ok =
                f === 'all' ||
                (f.startsWith('y:') && card.dataset.year === f.slice(2)) ||
                (f.startsWith('m:') && card.dataset.month === f.slice(2));
              card.hidden = !ok;
              if (ok) shown++;
            }
            for (const grp of mYearGroups) {
              const hasVisible = [...grp.querySelectorAll<HTMLElement>('.moment')].some((c) => !c.hidden);
              grp.hidden = !hasVisible;
            }
            if (mEmpty) mEmpty.hidden = shown > 0;
          },
          { signal }
        );
      }
      window.addEventListener('resize', () => syncMomentTabs(), { signal });
      syncMomentTabs();
    }

    // 随笔九宫格多图灯箱
    const mlb = document.getElementById('moment-lightbox');
    const mlbImg = document.getElementById('m-lb-img') as HTMLImageElement | null;
    const mlbCap = document.getElementById('m-lb-cap');
    const mlbPrev = document.getElementById('m-lb-prev');
    const mlbNext = document.getElementById('m-lb-next');
    const mlbClose = document.getElementById('m-lb-close');
    if (mlb && mlbImg) {
      let groupItems: { src: string; alt: string }[] = [];
      let curIdx = 0;

      const showAt = (idx: number) => {
        if (!groupItems.length) return;
        curIdx = ((idx % groupItems.length) + groupItems.length) % groupItems.length;
        const item = groupItems[curIdx];
        mlbImg.src = item.src;
        mlbImg.alt = item.alt;
        if (mlbCap) {
          mlbCap.textContent =
            groupItems.length > 1 ? `${item.alt} (${curIdx + 1}/${groupItems.length})` : item.alt;
        }
        if (mlbPrev) mlbPrev.hidden = groupItems.length <= 1;
        if (mlbNext) mlbNext.hidden = groupItems.length <= 1;
      };
      const closeMlb = () => {
        mlb.hidden = true;
      };

      document.querySelectorAll<HTMLElement>('[data-gallery]').forEach((gal) => {
        const btns = [...gal.querySelectorAll<HTMLElement>('[data-lightbox-src]')];
        const list = btns.map((b) => ({
          src: b.dataset.lightboxSrc ?? '',
          alt: b.dataset.lightboxAlt ?? '',
        }));
        btns.forEach((btn, i) => {
          btn.addEventListener(
            'click',
            () => {
              groupItems = list;
              showAt(i);
              mlb.hidden = false;
            },
            { signal }
          );
        });
      });

      mlbPrev?.addEventListener('click', (e) => { e.stopPropagation(); showAt(curIdx - 1); }, { signal });
      mlbNext?.addEventListener('click', (e) => { e.stopPropagation(); showAt(curIdx + 1); }, { signal });
      mlbClose?.addEventListener('click', closeMlb, { signal });
      mlb.addEventListener('click', (e) => { if (e.target === mlb) closeMlb(); }, { signal });
      document.addEventListener(
        'keydown',
        (e) => {
          if (mlb.hidden) return;
          if (e.key === 'Escape') closeMlb();
          else if (e.key === 'ArrowLeft' && groupItems.length > 1) showAt(curIdx - 1);
          else if (e.key === 'ArrowRight' && groupItems.length > 1) showAt(curIdx + 1);
        },
        { signal }
      );
    }

    // 随笔内嵌音乐卡片（全站随笔页与详情页共用）
    const musicCards = [...document.querySelectorAll<HTMLElement>('[data-moment-music]')];
    if (musicCards.length) {
      let activeAudio: HTMLAudioElement | null = null;
      let activeCard: HTMLElement | null = null;

      const fmtSec = (t: number) => {
        if (!Number.isFinite(t) || t < 0) return '0:00';
        return `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
      };

      const setCardPlaying = (card: HTMLElement, on: boolean) => {
        card.classList.toggle('is-playing', on);
        const playIco = card.querySelector('.m-music__icon-play');
        const pauseIco = card.querySelector('.m-music__icon-pause');
        // SVGElement 无 HTMLElement.hidden 属性，必须通过 toggleAttribute 控制
        playIco?.toggleAttribute('hidden', on);
        pauseIco?.toggleAttribute('hidden', !on);
      };

      const stopActiveAudio = () => {
        if (activeAudio && !activeAudio.paused) activeAudio.pause();
        if (activeCard) setCardPlaying(activeCard, false);
      };

      // 全局右下角播放器开始播放时，暂停随笔卡片音乐
      window.addEventListener('sf-global-audio-play', stopActiveAudio, { signal });
      // 切页时自动清理正在播的随笔卡片音频
      signal.addEventListener('abort', () => {
        if (activeAudio) {
          activeAudio.pause();
          activeAudio.src = '';
          activeAudio = null;
        }
      });

      const resolveNetease = async (id: string, apis: string[]): Promise<string | null> => {
        for (const base of apis) {
          try {
            const ctrl = new AbortController();
            const timer = window.setTimeout(() => ctrl.abort(), 7000);
            const res = await fetch(`${base}/?server=netease&type=song&id=${encodeURIComponent(id)}`, {
              signal: ctrl.signal,
            });
            window.clearTimeout(timer);
            if (!res.ok) continue;
            const data = await res.json();
            const item = Array.isArray(data) ? data[0] : data;
            if (item?.url) return item.url as string;
          } catch {
            /* 回退下一个 Meting 接口 */
          }
        }
        return null;
      };

      musicCards.forEach((card) => {
        const mode = card.dataset.mode ?? 'info';
        const btn = card.querySelector<HTMLButtonElement>('.m-music__play');
        const seek = card.querySelector<HTMLInputElement>('.m-music__seek');
        const timeEl = card.querySelector<HTMLElement>('.m-music__time');
        const errEl = card.querySelector<HTMLElement>('.m-music__err');
        const embedWrap = card.querySelector<HTMLElement>('.m-music__embed-wrap');
        const embedEl = card.querySelector<HTMLElement>('.m-music__embed');
        const closeBiliBtn = card.querySelector<HTMLButtonElement>('.m-music__close-btn');
        const biliHint = card.querySelector<HTMLElement>('[data-bili-hint]');
        if (!btn) return;

        if (mode === 'bili') {
          const bvid = card.dataset.bvid ?? '';
          const closeBili = () => {
            if (embedEl) embedEl.innerHTML = '';
            if (embedWrap) embedWrap.hidden = true;
            setCardPlaying(card, false);
            if (biliHint) biliHint.textContent = '点击右侧按钮展开在线播放器（免 VIP 完整播放）';
          };
          const openBili = () => {
            if (!embedEl || !embedWrap || !bvid) return;
            stopActiveAudio();
            window.dispatchEvent(new CustomEvent('sf-moment-audio-play'));
            if (!embedEl.querySelector('iframe')) {
              const iframe = document.createElement('iframe');
              iframe.src = `https://player.bilibili.com/player.html?bvid=${encodeURIComponent(bvid)}&high_quality=1&danmaku=0&autoplay=1`;
              iframe.allow = 'autoplay; fullscreen';
              iframe.setAttribute('allowfullscreen', 'true');
              embedEl.appendChild(iframe);
            }
            embedWrap.hidden = false;
            setCardPlaying(card, true);
            if (biliHint) biliHint.textContent = '播放器已展开，点击右侧 ✕ 或下方「收起关闭」即可关闭';
          };
          btn.addEventListener(
            'click',
            () => {
              if (!embedWrap || !bvid) return;
              if (embedWrap.hidden) openBili();
              else closeBili();
            },
            { signal }
          );
          closeBiliBtn?.addEventListener('click', closeBili, { signal });
          return;
        }

        let cardAudio: HTMLAudioElement | null = null;
        let resolvedUrl = card.dataset.src ?? '';

        const bindAudio = (url: string) => {
          const audio = new Audio(url);
          audio.preload = 'metadata';
          audio.addEventListener('timeupdate', () => {
            if (!Number.isFinite(audio.duration) || audio.duration <= 0) return;
            const ratio = audio.currentTime / audio.duration;
            if (seek && document.activeElement !== seek) {
              seek.value = String(Math.round(ratio * 1000));
              seek.style.setProperty('--fill', `${ratio * 100}%`);
            }
            if (timeEl) timeEl.textContent = `${fmtSec(audio.currentTime)} / ${fmtSec(audio.duration)}`;
          });
          audio.addEventListener('ended', () => setCardPlaying(card, false));
          audio.addEventListener('pause', () => setCardPlaying(card, false));
          audio.addEventListener('play', () => {
            setCardPlaying(card, true);
            window.dispatchEvent(new CustomEvent('sf-moment-audio-play'));
          });
          audio.addEventListener('error', () => {
            setCardPlaying(card, false);
            if (errEl) {
              errEl.textContent = '音频暂时无法播放（可能是 VIP 限制或外链失效）';
              errEl.hidden = false;
            }
          });
          return audio;
        };

        seek?.addEventListener(
          'input',
          () => {
            seek.style.setProperty('--fill', `${(Number(seek.value) / 1000) * 100}%`);
          },
          { signal }
        );
        seek?.addEventListener(
          'change',
          () => {
            if (cardAudio && Number.isFinite(cardAudio.duration)) {
              cardAudio.currentTime = (Number(seek.value) / 1000) * cardAudio.duration;
            }
          },
          { signal }
        );

        btn.addEventListener(
          'click',
          async () => {
            if (errEl) errEl.hidden = true;
            if (cardAudio && !cardAudio.paused) {
              cardAudio.pause();
              return;
            }
            if (activeAudio && activeAudio !== cardAudio) stopActiveAudio();

            if (!cardAudio) {
              if (!resolvedUrl && mode === 'netease') {
                const nid = card.dataset.netease ?? '';
                const apis: string[] = JSON.parse(card.dataset.apis ?? '[]');
                if (errEl) {
                  errEl.textContent = '正在解析歌曲直链…';
                  errEl.hidden = false;
                }
                const found = await resolveNetease(nid, apis);
                if (!found) {
                  if (errEl) {
                    errEl.textContent = '解析失败（可能为 VIP 歌曲或公共接口限流，建议改用直链或 B 站 BV 号）';
                    errEl.hidden = false;
                  }
                  return;
                }
                resolvedUrl = found;
                if (errEl) errEl.hidden = true;
              }
              if (!resolvedUrl) return;
              cardAudio = bindAudio(resolvedUrl);
            }

            activeAudio = cardAudio;
            activeCard = card;
            cardAudio.play().catch(() => {
              if (errEl) {
                errEl.textContent = '浏览器拦截了播放或音频源不可用';
                errEl.hidden = false;
              }
            });
          },
          { signal }
        );
      });
    }

    if (document.fonts?.ready) {
      document.fonts.ready.then(() => {
        syncHotMain();
        syncHotVibe();
        syncBm();
        syncMomentTabs();
      });
    }
  };

  document.addEventListener('astro:page-load', () => {
    syncHeader();
    entranceMain();
    initPageTabsAndFilters();
  });

  // 首次加载与字体就绪后定位药丸（字体加载会改变链接宽度）
  syncHeader();
  entranceMain();
  initPageTabsAndFilters();
  window.addEventListener('resize', () => moveIndicator());
  if (document.fonts?.ready) document.fonts.ready.then(() => moveIndicator());
}
