(function (root) {
  'use strict';

  const reducedMotion = () => root.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const quackTexts = ['QUACK!!', '嘎！', 'HELLO!'];
  let quackIndex = 0;
  let activeRoute = 'home';
  let cleanupFns = [];

  let navPillEl = null;

  // Auto-idling damped lerp physics state (0% idle CPU when settled)
  const phys = {
    raf: 0,
    mouseTargetX: 0,
    mouseTargetY: 0,
    mouseX: 0,
    mouseY: 0,
    normTargetX: 0,
    normTargetY: 0,
    normX: 0,
    normY: 0,
    scrollTarget: 0,
    scrollY: 0,
    pointerSeen: false,
    heroLayer: null,
    heroStage: null,
    heroStageHeight: 760,
    parallaxImgs: [],
    depthNodes: [],
    headerEl: null,
    headerScrolled: false,
    monographActive: false,
    chapters: [],
    chapterVideos: [],
    activeChapterIdx: -1,
    activeBg: '',
    activeDark: false,
    chapterDirty: false,
    computeChapter: null,
    applyChapter: null,
    backdropEl: null,
    chapterRailEl: null,
    chapterRailBtns: [],
    motesCanvas: null,
    motesCtx: null,
    motesW: 0,
    motesH: 0,
    motes: []
  };

  function ensureGlobalChrome() {
    phys.headerEl = document.querySelector('.site-header');
    const navGroup = document.querySelector('.site-nav-links');
    if (navGroup && !navPillEl) {
      navPillEl = document.createElement('span');
      navPillEl.className = 'site-nav-pill';
      navPillEl.setAttribute('aria-hidden', 'true');
      navGroup.prepend(navPillEl);
    }
  }

  function syncNavIndicator() {
    if (!navPillEl) return;
    const navGroup = document.querySelector('.site-nav-links');
    const active = navGroup?.querySelector('a.active');
    if (!navGroup || !active || window.innerWidth <= 860) {
      navPillEl.classList.remove('is-ready');
      return;
    }
    const groupRect = navGroup.getBoundingClientRect();
    const linkRect = active.getBoundingClientRect();
    navPillEl.style.width = `${linkRect.width.toFixed(1)}px`;
    navPillEl.style.transform = `translate3d(${(linkRect.left - groupRect.left).toFixed(1)}px,0,0)`;
    navPillEl.classList.add('is-ready');
  }

  function initAmbientMotes(canvas) {
    if (!canvas || reducedMotion()) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      phys.motesW = rect.width;
      phys.motesH = rect.height;
      canvas.width = Math.max(1, Math.round(rect.width * dpr));
      canvas.height = Math.max(1, Math.round(rect.height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();

    const palette = ['rgba(33,37,31,0.14)', 'rgba(70,100,72,0.22)', 'rgba(242,181,68,0.28)', 'rgba(33,37,31,0.10)'];
    phys.motes = Array.from({ length: 24 }, (_, i) => ({
      x: Math.random(),
      y: Math.random(),
      r: 2 + Math.random() * 3.8,
      vx: (Math.random() - 0.5) * 0.00016,
      vy: -0.00007 - Math.random() * 0.00016,
      phase: Math.random() * Math.PI * 2,
      color: palette[i % palette.length]
    }));
    phys.motesCanvas = canvas;
    phys.motesCtx = ctx;

    window.addEventListener('resize', resize);
    cleanupFns.push(() => {
      window.removeEventListener('resize', resize);
      phys.motesCanvas = null;
      phys.motesCtx = null;
      phys.motes = [];
    });
  }

  function tickPhysics(now) {
    phys.raf = 0;
    if (activeRoute === 'console' || reducedMotion()) return;

    phys.mouseX += (phys.mouseTargetX - phys.mouseX) * 0.095;
    phys.mouseY += (phys.mouseTargetY - phys.mouseY) * 0.095;
    phys.normX += (phys.normTargetX - phys.normX) * 0.07;
    phys.normY += (phys.normTargetY - phys.normY) * 0.07;
    phys.scrollY += (phys.scrollTarget - phys.scrollY) * 0.14;

    const header = phys.headerEl || (phys.headerEl = document.querySelector('.site-header'));
    const isDesktop = window.innerWidth > 860;
    const vh = window.innerHeight || 800;

    // 1) PURE READ PHASE (unified chapter boundary + parallax reads — zero forced reflows!)
    let nextChapterIdx = -1;
    if (phys.monographActive && phys.chapterDirty && phys.computeChapter) {
      phys.chapterDirty = false;
      nextChapterIdx = phys.computeChapter(vh);
    }
    const effectiveIdx = nextChapterIdx >= 0 ? nextChapterIdx : phys.activeChapterIdx;
    const activeChapter = phys.monographActive && effectiveIdx >= 0 ? phys.chapters[effectiveIdx] : null;
    const depthWrites = [];
    if (isDesktop && phys.depthNodes.length) {
      for (const item of phys.depthNodes) {
        if (phys.monographActive && item.chapter && item.chapter !== activeChapter) continue;
        const rect = item.el.getBoundingClientRect();
        if (rect.bottom < -160 || rect.top > vh + 160) continue;
        const delta = (rect.top + rect.height / 2 - vh / 2) / vh;
        depthWrites.push({ el: item.el, ty: delta * item.speed * 140 });
      }
    }
    const imgWrites = [];
    if (isDesktop && phys.parallaxImgs.length) {
      for (const item of phys.parallaxImgs) {
        const rect = item.wrap.getBoundingClientRect();
        if (rect.bottom < -80 || rect.top > vh + 80) continue;
        const centerOffset = (rect.top + rect.height / 2 - vh / 2) / vh;
        const ty = Math.max(-18, Math.min(18, centerOffset * 28));
        imgWrites.push({ img: item.img, ty });
      }
    }

    // 2) PURE WRITE PHASE (zero layout reads after writes!)
    if (header) {
      const nextScrolled = phys.scrollTarget > 10;
      if (nextScrolled !== phys.headerScrolled) {
        phys.headerScrolled = nextScrolled;
        header.classList.toggle('is-scrolled', nextScrolled);
      }
      if (!phys.monographActive && phys.activeDark) {
        phys.activeDark = false;
        header.classList.remove('is-dark-stage');
      }
    }

    if (nextChapterIdx >= 0 && nextChapterIdx !== phys.activeChapterIdx && phys.applyChapter) {
      phys.applyChapter(nextChapterIdx);
    }

    // Hero poster subtle pointer + scroll zoom parallax (only while cover is on/near screen)
    const heroCutoff = phys.heroStageHeight + 160;
    if (phys.heroLayer && phys.heroStage && isDesktop && phys.scrollY < heroCutoff) {
      const progress = Math.min(1.2, Math.max(0, phys.scrollY / Math.max(420, phys.heroStageHeight)));
      const py = progress * 44 + phys.normY * -9;
      const px = phys.normX * -12;
      const scale = 1.015 + Math.min(1, progress) * 0.05;
      phys.heroLayer.style.transform = `translate3d(${px.toFixed(2)}px,${py.toFixed(2)}px,0) scale(${scale.toFixed(4)})`;
    }

    for (const w of depthWrites) {
      w.el.style.transform = `translate3d(0,${w.ty.toFixed(2)}px,0)`;
    }
    for (const w of imgWrites) {
      w.img.style.transform = `translate3d(0,${w.ty.toFixed(2)}px,0) scale(1.06)`;
    }

    // Ambient floating paper/gold motes only near top cover
    let keepRunning = false;
    const motesVisible = phys.scrollY < heroCutoff;
    if (phys.motesCanvas && phys.motesCtx && motesVisible && phys.motesW > 0 && phys.motesH > 0) {
      const ctx = phys.motesCtx;
      const w = phys.motesW;
      const h = phys.motesH;
      ctx.clearRect(0, 0, w, h);
      const t = (now || performance.now()) * 0.001;
      for (const m of phys.motes) {
        m.x += m.vx + phys.normX * 0.000035;
        m.y += m.vy;
        if (m.y < -0.04) { m.y = 1.04; m.x = Math.random(); }
        if (m.x < -0.04) m.x = 1.04;
        if (m.x > 1.04) m.x = -0.04;
        const px = m.x * w + Math.sin(t * 0.85 + m.phase) * 9;
        const py = m.y * h + Math.cos(t * 0.65 + m.phase) * 6;
        ctx.beginPath();
        ctx.arc(px, py, m.r, 0, Math.PI * 2);
        ctx.fillStyle = m.color;
        ctx.fill();
      }
      keepRunning = true;
    }

    const moving =
      Math.abs(phys.mouseTargetX - phys.mouseX) > 0.2 ||
      Math.abs(phys.mouseTargetY - phys.mouseY) > 0.2 ||
      Math.abs(phys.normTargetX - phys.normX) > 0.002 ||
      Math.abs(phys.normTargetY - phys.normY) > 0.002 ||
      Math.abs(phys.scrollTarget - phys.scrollY) > 0.25;

    if (keepRunning || moving) {
      phys.raf = requestAnimationFrame(tickPhysics);
    }
  }

  function wakePhysics() {
    if (activeRoute === 'console' || reducedMotion()) return;
    if (!phys.raf) phys.raf = requestAnimationFrame(tickPhysics);
  }

  function clearPageEffects() {
    cleanupFns.forEach(fn => { try { fn(); } catch (_) {} });
    cleanupFns = [];
    phys.heroLayer = null;
    phys.heroStage = null;
    phys.parallaxImgs = [];
    phys.depthNodes = [];
    phys.monographActive = false;
    phys.chapters = [];
    phys.chapterVideos = [];
    phys.activeChapterIdx = -1;
    phys.activeBg = '';
    phys.activeDark = false;
    phys.chapterDirty = false;
    phys.computeChapter = null;
    phys.applyChapter = null;
    phys.headerScrolled = false;
    phys.motesW = 0;
    phys.motesH = 0;
    phys.chapterRailBtns = [];
    document.body.classList.remove('is-home-monograph', 'home-theme-paper', 'home-theme-stone', 'home-theme-dark');
    if (phys.backdropEl) { phys.backdropEl.remove(); phys.backdropEl = null; }
    if (phys.chapterRailEl) { phys.chapterRailEl.remove(); phys.chapterRailEl = null; }
    (phys.headerEl || document.querySelector('.site-header'))?.classList.remove('is-dark-stage', 'is-scrolled');
  }

  function setupMagneticButtons() {
    if (reducedMotion()) return;
    const buttons = [...document.querySelectorAll('.magnetic, .nav-console')];
    buttons.forEach(btn => {
      const onMove = e => {
        if (e.pointerType === 'touch') return;
        const rect = btn.getBoundingClientRect();
        const dx = ((e.clientX - rect.left) / rect.width - 0.5) * 10;
        const dy = ((e.clientY - rect.top) / rect.height - 0.5) * 7;
        btn.style.transform = `translate3d(${dx.toFixed(1)}px,${dy.toFixed(1)}px,0)`;
      };
      const onLeave = () => { btn.style.transform = ''; };
      btn.addEventListener('pointermove', onMove);
      btn.addEventListener('pointerleave', onLeave);
      cleanupFns.push(() => {
        btn.removeEventListener('pointermove', onMove);
        btn.removeEventListener('pointerleave', onLeave);
        btn.style.transform = '';
      });
    });
  }

  function setupHeroAndScrollTargets() {
    phys.heroStage = document.querySelector('[data-hero-stage]');
    phys.heroLayer = document.querySelector('[data-hero-parallax]');
    phys.heroStageHeight = phys.heroStage?.offsetHeight || 760;
    phys.depthNodes = [...document.querySelectorAll('#main [data-parallax-depth]')]
      .map(el => ({ el, speed: Number(el.dataset.parallaxDepth) || 0.1, chapter: el.closest('.monograph-chapter') }))
      .filter(item => Number.isFinite(item.speed));

    // Natural-Scroll Active Chapter Boundary Switcher (#home desktop > 860px)
    // Pure native scrolling inside every chapter; crossing a chapter boundary triggers
    // GPU-composited fixed ambient backdrop crossfade + Keynote-style chapter dissolve.
    const chapters = [...document.querySelectorAll('#main .monograph-chapter[data-chapter]')];
    if (chapters.length) {
      const header = phys.headerEl || (phys.headerEl = document.querySelector('.site-header'));
      phys.chapters = chapters;
      phys.chapterVideos = chapters.map(sec => [...sec.querySelectorAll('video')]);

      // Fixed GPU-composited backdrop (pure opacity crossfade — 0ms full-document body repaint!)
      const backdrop = document.createElement('div');
      backdrop.className = 'monograph-backdrop';
      backdrop.setAttribute('aria-hidden', 'true');
      backdrop.innerHTML = '<div class="mb-stone"></div><div class="mb-dark"></div>';
      document.body.prepend(backdrop);
      phys.backdropEl = backdrop;

      const rail = document.createElement('nav');
      rail.className = 'chapter-rail';
      rail.setAttribute('aria-label', '章节切换');
      phys.chapterRailBtns = chapters.map((sec, idx) => {
        const label = sec.dataset.chapterLabel || String(idx + 1).padStart(2, '0');
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'chapter-rail-btn' + (idx === 0 ? ' is-active' : '');
        btn.innerHTML = `<span>${label}</span><i></i>`;
        btn.setAttribute('aria-label', `前往章节：${label}`);
        btn.addEventListener('click', () => {
          sec.scrollIntoView({ behavior: reducedMotion() ? 'auto' : 'smooth', block: 'start' });
        });
        rail.appendChild(btn);
        return btn;
      });
      document.body.appendChild(rail);
      phys.chapterRailEl = rail;

      let videoPlayTimer = 0;
      const applyChapter = (idx, force = false) => {
        if (!force && idx === phys.activeChapterIdx) return;
        const prevIdx = phys.activeChapterIdx;
        phys.activeChapterIdx = idx;
        const activeSec = chapters[idx];
        const bg = activeSec?.dataset.chapterBg || 'paper';
        const isDark = activeSec?.dataset.chapterTheme === 'dark';

        if (phys.monographActive && (force || bg !== phys.activeBg)) {
          const prevBg = phys.activeBg;
          phys.activeBg = bg;
          if (force) {
            document.body.classList.remove('home-theme-paper', 'home-theme-stone', 'home-theme-dark');
          } else if (prevBg) {
            document.body.classList.remove(`home-theme-${prevBg}`);
          }
          document.body.classList.add(`home-theme-${bg}`);
        }
        if (force || isDark !== phys.activeDark) {
          phys.activeDark = isDark;
          header?.classList.toggle('is-dark-stage', isDark);
          rail.classList.toggle('is-on-dark', isDark);
        }
        if (force) {
          phys.chapterRailBtns.forEach((btn, i) => btn.classList.toggle('is-active', i === idx));
        } else {
          if (prevIdx >= 0 && phys.chapterRailBtns[prevIdx]) {
            phys.chapterRailBtns[prevIdx].classList.remove('is-active');
          }
          if (phys.chapterRailBtns[idx]) {
            phys.chapterRailBtns[idx].classList.add('is-active');
          }
        }

        const toPlay = [];
        for (let i = 0; i < chapters.length; i++) {
          const sec = chapters[i];
          const nextState = i < idx ? 'before' : i > idx ? 'after' : 'active';
          if (sec.dataset.state !== nextState) sec.dataset.state = nextState;
          const isActive = i === idx;
          if (sec.classList.contains('is-active-chapter') !== isActive) {
            sec.classList.toggle('is-active-chapter', isActive);
          }
          if (phys.monographActive) {
            const vids = phys.chapterVideos[i];
            for (let j = 0; j < vids.length; j++) {
              const v = vids[j];
              if (isActive && !v.dataset.userPaused && !reducedMotion()) {
                toPlay.push(v);
              } else if (!isActive && !v.paused) {
                v.pause();
              }
            }
          }
        }

        clearTimeout(videoPlayTimer);
        if (toPlay.length) {
          // Defer video decoder start slightly so early frames of header & chapter crossfade stay silky
          videoPlayTimer = setTimeout(() => {
            if (phys.activeChapterIdx !== idx) return;
            toPlay.forEach(v => {
              if (!v.dataset.userPaused && v.paused) v.play().catch(() => {});
            });
          }, 180);
        }

        root.dispatchEvent(new CustomEvent('hatchery:chapter-change', {
          detail: { index: idx, chapter: activeSec }
        }));
      };

      const computeActiveIndex = (vhArg) => {
        const vh = vhArg || window.innerHeight || 800;
        const docH = document.documentElement.scrollHeight || 0;
        const sy = window.scrollY || 0;
        if (sy <= 20) return 0;
        if (sy + vh >= docH - 48) return chapters.length - 1;

        const focusY = 80 + (vh - 80) * 0.52;
        const cur = phys.activeChapterIdx;
        if (cur >= 0 && cur < chapters.length) {
          const curRect = chapters[cur].getBoundingClientRect();
          // Tiny 24px hysteresis prevents boundary flicker during micro-scrolls
          if (curRect.top <= focusY + 24 && curRect.bottom >= focusY - 24) {
            return cur;
          }
        }

        let best = 0;
        let bestDist = Infinity;
        for (let i = 0; i < chapters.length; i++) {
          const r = chapters[i].getBoundingClientRect();
          if (r.top <= focusY && r.bottom >= focusY) return i;
          const dist = r.top > focusY ? r.top - focusY : focusY - r.bottom;
          if (dist < bestDist) {
            bestDist = dist;
            best = i;
          }
        }
        return best;
      };

      phys.computeChapter = computeActiveIndex;
      phys.applyChapter = applyChapter;

      const syncMonographMode = () => {
        phys.heroStageHeight = phys.heroStage?.offsetHeight || 760;
        const desktop = window.innerWidth > 860 && !reducedMotion();
        phys.monographActive = desktop;
        phys.chapterDirty = false;
        document.body.classList.toggle('is-home-monograph', desktop);
        backdrop.style.display = desktop ? '' : 'none';
        rail.style.display = desktop ? '' : 'none';
        if (!desktop) {
          clearTimeout(videoPlayTimer);
          phys.activeBg = '';
          phys.activeDark = false;
          document.body.classList.remove('home-theme-paper', 'home-theme-stone', 'home-theme-dark');
          header?.classList.remove('is-dark-stage');
          chapters.forEach(sec => {
            sec.dataset.state = 'active';
            sec.classList.add('is-active-chapter');
          });
          return;
        }
        applyChapter(computeActiveIndex(), true);
      };

      syncMonographMode();
      // Reconcile once after app.js runs window.scrollTo(0, 0) on route change
      const initRaf = requestAnimationFrame(() => {
        phys.scrollTarget = window.scrollY || 0;
        phys.scrollY = phys.scrollTarget;
        if (phys.monographActive) applyChapter(computeActiveIndex(), true);
      });
      window.addEventListener('resize', syncMonographMode);

      cleanupFns.push(() => {
        clearTimeout(videoPlayTimer);
        cancelAnimationFrame(initRaf);
        phys.computeChapter = null;
        phys.applyChapter = null;
        phys.chapterDirty = false;
        window.removeEventListener('resize', syncMonographMode);
        document.body.classList.remove('is-home-monograph', 'home-theme-paper', 'home-theme-stone', 'home-theme-dark');
      });
    }

    const canvas = document.querySelector('[data-ambient-canvas]');
    if (canvas) initAmbientMotes(canvas);

    document.querySelectorAll('[data-scroll-target]').forEach(btn => {
      const onClick = () => {
        const target = document.getElementById(btn.dataset.scrollTarget);
        target?.scrollIntoView({ behavior: reducedMotion() ? 'auto' : 'smooth', block: 'start' });
      };
      btn.addEventListener('click', onClick);
      cleanupFns.push(() => btn.removeEventListener('click', onClick));
    });

    const hotspot = document.querySelector('[data-duck-hotspot]');
    if (hotspot) {
      const popAt = (x, y) => {
        const pop = document.createElement('span');
        pop.className = 'quack-pop';
        pop.textContent = quackTexts[quackIndex++ % quackTexts.length];
        pop.style.left = `${x}px`;
        pop.style.top = `${y}px`;
        hotspot.appendChild(pop);
        pop.addEventListener('animationend', () => pop.remove(), { once: true });
        setTimeout(() => pop.remove(), 1100);
      };
      const onClick = e => {
        const rect = hotspot.getBoundingClientRect();
        popAt(
          Math.min(rect.width - 36, Math.max(36, e.clientX - rect.left)),
          Math.min(rect.height - 36, Math.max(36, e.clientY - rect.top))
        );
      };
      const onKey = e => {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        e.preventDefault();
        const rect = hotspot.getBoundingClientRect();
        popAt(rect.width * 0.5, rect.height * 0.35);
      };
      hotspot.addEventListener('click', onClick);
      hotspot.addEventListener('keydown', onKey);
      cleanupFns.push(() => {
        hotspot.removeEventListener('click', onClick);
        hotspot.removeEventListener('keydown', onKey);
      });
    }

    phys.parallaxImgs = [...document.querySelectorAll('#main .parallax-media')]
      .map(wrap => ({ wrap, img: wrap.querySelector('img') }))
      .filter(item => item.img);
  }

  function animateCountUp(el) {
    const target = Number(el.dataset.countTo);
    if (!Number.isFinite(target) || el.dataset.counted) return;
    el.dataset.counted = '1';
    if (reducedMotion()) { el.textContent = String(target); return; }
    const duration = 920;
    const start = performance.now();
    const step = now => {
      const p = Math.min(1, (now - start) / duration);
      const eased = p === 1 ? 1 : 1 - Math.pow(2, -10 * p);
      el.textContent = String(Math.round(target * eased));
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function setupScrollRevealAndCounters() {
    const groups = [
      '.page-intro',
      '.showcase-player',
      '.evidence-line',
      '.playback-row > *',
      '.case-grid .case-item',
      '.case-structure',
      '.records-layout > *',
      '.record-metrics > div',
      '.article-figure',
      '.callout',
      '.code-block',
      '.article-next'
    ];
    const targets = [];
    groups.forEach(selector => {
      const nodes = [...document.querySelectorAll('#main ' + selector)];
      nodes.forEach((node, idx) => {
        if (node.dataset.revealBound || node.closest('.monograph-chapter')) return;
        node.dataset.revealBound = '1';
        node.classList.add('reveal');
        node.style.setProperty('--reveal-delay', `${Math.min(idx, 5) * 75}ms`);
        targets.push(node);
      });
    });

    const curtains = [...document.querySelectorAll('#main .curtain-reveal')].filter(el => !el.closest('.monograph-chapter'));
    const counters = [...document.querySelectorAll('#main [data-count-to]')];

    if (reducedMotion() || typeof IntersectionObserver !== 'function') {
      targets.forEach(el => el.classList.add('is-visible'));
      curtains.forEach(el => el.classList.add('is-visible'));
      counters.forEach(animateCountUp);
      return;
    }

    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add('is-visible');
        entry.target.querySelectorAll?.('[data-count-to]').forEach(animateCountUp);
        if (entry.target.hasAttribute('data-count-to')) animateCountUp(entry.target);
        observer.unobserve(entry.target);
      });
    }, { threshold: 0.1, rootMargin: '0px 0px -24px 0px' });

    targets.forEach(el => observer.observe(el));
    curtains.forEach(el => observer.observe(el));
    counters.forEach(el => observer.observe(el));
    cleanupFns.push(() => observer.disconnect());
  }

  function setupCinemaVideos() {
    const viewports = [...document.querySelectorAll('#main [data-cinema-toggle]')];
    const videos = [];

    viewports.forEach(vp => {
      const video = vp.querySelector('video');
      const pill = vp.querySelector('[data-play-pill]');
      const prog = vp.querySelector('[data-video-progress]');
      if (!video) return;
      video.muted = true;
      video.playsInline = true;
      videos.push({ video, vp, pill, prog, userPaused: false });

      const syncLabel = () => {
        if (!pill) return;
        pill.textContent = video.paused ? '▶ 已暂停' : '❚❚ 播放中';
      };
      const syncProgress = () => {
        if (!prog || !Number.isFinite(video.duration) || video.duration <= 0) return;
        prog.style.transform = `scaleX(${Math.min(1, video.currentTime / video.duration).toFixed(4)})`;
      };
      const onToggle = e => {
        e.stopPropagation();
        if (video.paused) {
          delete video.dataset.userPaused;
          video.play().catch(() => {});
        } else {
          video.dataset.userPaused = '1';
          video.pause();
        }
        syncLabel();
      };
      vp.addEventListener('click', onToggle);
      video.addEventListener('play', syncLabel);
      video.addEventListener('pause', syncLabel);
      video.addEventListener('timeupdate', syncProgress);
      syncLabel();
      cleanupFns.push(() => {
        vp.removeEventListener('click', onToggle);
        video.removeEventListener('play', syncLabel);
        video.removeEventListener('pause', syncLabel);
        video.removeEventListener('timeupdate', syncProgress);
        try { video.pause(); } catch (_) {}
      });
    });

    if (videos.length) {
      if (typeof IntersectionObserver === 'function') {
        const obs = new IntersectionObserver(entries => {
          entries.forEach(entry => {
            const item = videos.find(v => v.vp === entry.target);
            if (!item) return;
            if (phys.monographActive && item.vp.closest('.monograph-chapter')) return;
            if (entry.isIntersecting && !item.video.dataset.userPaused && !reducedMotion()) {
              item.video.play().catch(() => {});
            } else if (!entry.isIntersecting) {
              item.video.pause();
            }
          });
        }, { threshold: 0.2 });
        videos.forEach(item => obs.observe(item.vp));
        cleanupFns.push(() => obs.disconnect());
      } else if (!reducedMotion()) {
        videos.forEach(item => {
          if (!phys.monographActive || !item.vp.closest('.monograph-chapter')) {
            item.video.play().catch(() => {});
          }
        });
      }
    }

    // Smooth cross-dissolve reel tabs inside #home Act III cinema
    const dreamCinema = document.querySelector('#main [data-dream-cinema]');
    if (dreamCinema && Array.isArray(root.HatcheryDreamReels) && typeof root.HatcheryVideoSrc === 'function') {
      const video = dreamCinema.querySelector('video');
      const tabs = [...dreamCinema.querySelectorAll('[data-dream-reel]')];
      const titleEl = dreamCinema.querySelector('[data-reel-title]');
      const descEl = dreamCinema.querySelector('[data-reel-desc]');
      const metaEl = dreamCinema.querySelector('[data-reel-meta]');
      const prog = dreamCinema.querySelector('[data-video-progress]');
      let swapTimer = 0;

      const onTabClick = e => {
        const btn = e.target.closest('[data-dream-reel]');
        if (!btn || !video) return;
        const idx = Number(btn.dataset.dreamReel);
        const reel = root.HatcheryDreamReels[idx];
        if (!reel) return;
        tabs.forEach(t => {
          const active = t === btn;
          t.classList.toggle('active', active);
          t.setAttribute('aria-selected', String(active));
        });
        delete video.dataset.userPaused;
        video.classList.add('is-switching');
        clearTimeout(swapTimer);
        swapTimer = setTimeout(() => {
          video.src = root.HatcheryVideoSrc(reel.id);
          if (titleEl) titleEl.textContent = reel.title;
          if (descEl) descEl.textContent = reel.desc;
          if (metaEl) metaEl.textContent = reel.meta;
          if (prog) prog.style.transform = 'scaleX(0)';
          video.load();
          video.play().catch(() => {});
          requestAnimationFrame(() => video.classList.remove('is-switching'));
        }, 160);
      };

      dreamCinema.querySelector('.cinema-tabs')?.addEventListener('click', onTabClick);
      cleanupFns.push(() => {
        clearTimeout(swapTimer);
        dreamCinema.querySelector('.cinema-tabs')?.removeEventListener('click', onTabClick);
      });
    }
  }

  function samplePointAt(timeSec) {
    const i = Math.max(0, Math.min(100, timeSec * 10));
    const goal = i < 15 ? 120 : i < 65 ? 128 : 120;
    const actual = 120 + (i < 15 ? 0 : i < 65 ? 8 * (1 - Math.exp(-(i - 15) / 6)) : 8 * Math.exp(-(i - 65) / 7)) + 0.3 * Math.sin(i / 3);
    return { t: i / 10, goal, actual, err: actual - goal };
  }

  function setupInteractiveCharts() {
    const svgs = [...document.querySelectorAll('#main .chart-svg')];
    if (!svgs.length) return;

    const animateSvg = svg => {
      const paths = [...svg.querySelectorAll('path')];
      paths.forEach((path, idx) => {
        if (typeof path.getTotalLength !== 'function') return;
        const len = path.getTotalLength();
        if (!Number.isFinite(len) || len <= 0) return;

        if (idx === 1 && !svg.classList.contains('gait-sim-svg') && !svg.querySelector('.chart-pulse')) {
          const endPt = path.getPointAtLength(len);
          const ns = 'http://www.w3.org/2000/svg';
          const halo = document.createElementNS(ns, 'circle');
          halo.setAttribute('cx', endPt.x.toFixed(1));
          halo.setAttribute('cy', endPt.y.toFixed(1));
          halo.setAttribute('r', '6');
          halo.setAttribute('fill', path.getAttribute('stroke') || '#466448');
          halo.setAttribute('class', 'chart-pulse');
          const core = document.createElementNS(ns, 'circle');
          core.setAttribute('cx', endPt.x.toFixed(1));
          core.setAttribute('cy', endPt.y.toFixed(1));
          core.setAttribute('r', '3.5');
          core.setAttribute('fill', path.getAttribute('stroke') || '#466448');
          svg.append(halo, core);
        }

        if (reducedMotion()) return;
        const originalDash = path.getAttribute('stroke-dasharray');
        path.classList.add('chart-line');
        path.style.strokeDasharray = `${len}`;
        path.style.strokeDashoffset = `${len}`;
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            path.style.transitionDelay = `${idx * 160}ms`;
            path.style.strokeDashoffset = '0';
          });
        });
        if (originalDash) {
          const timer = setTimeout(() => {
            path.style.strokeDasharray = originalDash;
            path.style.strokeDashoffset = '';
          }, 1680 + idx * 160);
          cleanupFns.push(() => clearTimeout(timer));
        }
      });
    };

    if (reducedMotion() || typeof IntersectionObserver !== 'function') {
      svgs.forEach(animateSvg);
    } else {
      // Trigger SVG line draw only when the chart itself scrolls into view (never forces reflow on chapter entry!)
      const observer = new IntersectionObserver(entries => {
        entries.forEach(entry => {
          if (entry.isIntersecting) {
            const target = entry.target;
            observer.unobserve(target);
            requestAnimationFrame(() => animateSvg(target));
          }
        });
      }, { threshold: 0.18 });
      svgs.forEach(svg => observer.observe(svg));
      cleanupFns.push(() => observer.disconnect());
    }

    // Smooth low-overhead 30fps oscilloscope sweep + hover crosshair on Act II real 50 Hz gait wave
    // Runs ONLY while [data-gait-exhibit] is actually visible inside the viewport (0% CPU while watching video above!)
    document.querySelectorAll('#main [data-gait-exhibit]').forEach(box => {
      const svg = box.querySelector('.gait-sim-svg');
      const readout = box.querySelector('[data-gait-readout]');
      const data = root.HatcheryGaitSim;
      if (!svg || !readout || !Array.isArray(data) || !data.length) return;
      const vb = (svg.getAttribute('viewBox') || '0 0 640 190').split(/\s+/).map(Number);
      const w = vb[2] || 640, h = vb[3] || 190, l = 46, r = 16, t = 18, b = 34;
      const ns = 'http://www.w3.org/2000/svg';
      const vLine = document.createElementNS(ns, 'line');
      vLine.setAttribute('x1', '0');
      vLine.setAttribute('x2', '0');
      vLine.setAttribute('y1', String(t));
      vLine.setAttribute('y2', String(h - b));
      vLine.setAttribute('class', 'chart-hover-line');
      const dotL = document.createElementNS(ns, 'circle');
      dotL.setAttribute('cx', '0');
      dotL.setAttribute('cy', '0');
      dotL.setAttribute('r', '4.8');
      dotL.setAttribute('fill', '#f2b544');
      dotL.setAttribute('stroke', '#202620');
      dotL.setAttribute('stroke-width', '1.8');
      dotL.setAttribute('class', 'chart-hover-dot');
      const dotR = document.createElementNS(ns, 'circle');
      dotR.setAttribute('cx', '0');
      dotR.setAttribute('cy', '0');
      dotR.setAttribute('r', '4.8');
      dotR.setAttribute('fill', '#aec594');
      dotR.setAttribute('stroke', '#202620');
      dotR.setAttribute('stroke-width', '1.8');
      dotR.setAttribute('class', 'chart-hover-dot');
      svg.append(vLine, dotL, dotR);

      const mapY = val => h - b - ((val + 0.7) / 1.4) * (h - t - b);
      const fmt = n => `${n >= 0 ? '+' : ''}${n.toFixed(3)}`;
      let lastTextTs = 0;
      const renderAtFrac = (frac, forceText = false, nowTs = 0) => {
        const clamped = Math.min(1, Math.max(0, frac));
        const pos = clamped * (data.length - 1);
        const i0 = Math.floor(pos);
        const i1 = Math.min(data.length - 1, i0 + 1);
        const u = pos - i0;
        const sec = data[i0][0] + (data[i1][0] - data[i0][0]) * u;
        const valL = data[i0][1] + (data[i1][1] - data[i0][1]) * u;
        const valR = data[i0][2] + (data[i1][2] - data[i0][2]) * u;
        const x = (l + (sec / 4) * (w - l - r)).toFixed(1);
        vLine.setAttribute('transform', `translate(${x},0)`);
        dotL.setAttribute('transform', `translate(${x},${mapY(valL).toFixed(1)})`);
        dotR.setAttribute('transform', `translate(${x},${mapY(valR).toFixed(1)})`);
        if (!svg.classList.contains('is-hovering')) svg.classList.add('is-hovering');
        if (forceText || nowTs - lastTextTs >= 140) {
          lastTextTs = nowTs || performance.now();
          readout.textContent = `${sec.toFixed(2)}s · 左髋 ${fmt(valL)} · 右髋 ${fmt(valR)} rad`;
        }
      };

      let hovering = false;
      let inView = false;
      let chapterActive = true;
      let sweepRaf = 0;
      let startTs = 0;
      let lastDrawTs = 0;

      const canSweep = () => inView && chapterActive && !hovering && !reducedMotion();
      const stepSweep = ts => {
        sweepRaf = 0;
        if (!canSweep()) return;
        if (!startTs) startTs = ts;
        // Throttle smoothly to ~28 fps (36ms) — crisp oscilloscope motion with minimal CPU/GPU load
        if (ts - lastDrawTs >= 36) {
          lastDrawTs = ts;
          const frac = ((ts - startTs) % 4000) / 4000;
          renderAtFrac(frac, false, ts);
        }
        sweepRaf = requestAnimationFrame(stepSweep);
      };
      const maybeStartSweep = () => {
        if (canSweep() && !sweepRaf) {
          sweepRaf = requestAnimationFrame(stepSweep);
        }
      };

      const parentChapter = box.closest('.monograph-chapter');
      if (parentChapter && phys.monographActive) {
        chapterActive = parentChapter.classList.contains('is-active-chapter');
        const onChapterChange = e => {
          chapterActive = e.detail?.chapter === parentChapter;
          maybeStartSweep();
        };
        root.addEventListener('hatchery:chapter-change', onChapterChange);
        cleanupFns.push(() => root.removeEventListener('hatchery:chapter-change', onChapterChange));
      }

      if (typeof IntersectionObserver === 'function' && !reducedMotion()) {
        const obs = new IntersectionObserver(entries => {
          inView = entries[0]?.isIntersecting || false;
          maybeStartSweep();
        }, { threshold: 0.08 });
        obs.observe(box);
        cleanupFns.push(() => { obs.disconnect(); if (sweepRaf) cancelAnimationFrame(sweepRaf); });
      } else {
        renderAtFrac(0.32, true);
      }

      const onMove = e => {
        hovering = true;
        const rect = svg.getBoundingClientRect();
        if (!rect.width) return;
        const svgX = ((e.clientX - rect.left) / rect.width) * w;
        renderAtFrac((svgX - l) / (w - l - r), true);
      };
      const onLeave = () => {
        hovering = false;
        maybeStartSweep();
      };
      svg.addEventListener('pointermove', onMove);
      svg.addEventListener('pointerleave', onLeave);
      cleanupFns.push(() => {
        if (sweepRaf) cancelAnimationFrame(sweepRaf);
        svg.removeEventListener('pointermove', onMove);
        svg.removeEventListener('pointerleave', onLeave);
      });
    });

    // Hover crosshair & live readout for all [data-interactive-chart] containers
    document.querySelectorAll('#main [data-interactive-chart]').forEach(box => {
      const svg = box.querySelector('.chart-svg');
      const readout = box.querySelector('[data-chart-readout]');
      if (!svg || !readout) return;
      const vb = (svg.getAttribute('viewBox') || '0 0 660 230').split(/\s+/).map(Number);
      const w = vb[2] || 660, h = vb[3] || 230, l = 40, r = 16, t = 15, b = 32;
      const ns = 'http://www.w3.org/2000/svg';
      const vLine = document.createElementNS(ns, 'line');
      vLine.setAttribute('y1', String(t));
      vLine.setAttribute('y2', String(h - b));
      vLine.setAttribute('class', 'chart-hover-line');
      const dotActual = document.createElementNS(ns, 'circle');
      dotActual.setAttribute('r', '5');
      dotActual.setAttribute('fill', '#f2b544');
      dotActual.setAttribute('stroke', '#21251f');
      dotActual.setAttribute('stroke-width', '2');
      dotActual.setAttribute('class', 'chart-hover-dot');
      svg.append(vLine, dotActual);

      const onMove = e => {
        const rect = svg.getBoundingClientRect();
        if (!rect.width) return;
        const svgX = ((e.clientX - rect.left) / rect.width) * w;
        const frac = Math.min(1, Math.max(0, (svgX - l) / (w - l - r)));
        const sample = samplePointAt(frac * 10);
        const x = l + frac * (w - l - r);
        const y = h - b - ((sample.actual - 118) / 12) * (h - t - b);
        vLine.setAttribute('x1', x.toFixed(1));
        vLine.setAttribute('x2', x.toFixed(1));
        dotActual.setAttribute('cx', x.toFixed(1));
        dotActual.setAttribute('cy', y.toFixed(1));
        svg.classList.add('is-hovering');
        readout.textContent = `${sample.t.toFixed(1)}s · 目标 ${sample.goal.toFixed(0)} · 实际 ${sample.actual.toFixed(2)}`;
      };
      const onLeave = () => {
        svg.classList.remove('is-hovering');
        readout.textContent = '悬停曲线查看实时刻度';
      };
      svg.addEventListener('pointermove', onMove);
      svg.addEventListener('pointerleave', onLeave);
      cleanupFns.push(() => {
        svg.removeEventListener('pointermove', onMove);
        svg.removeEventListener('pointerleave', onLeave);
      });
    });

    // Interactive Playback Studio on #records (Play/Pause + Scrubber + Event Highlight)
    const range = document.getElementById('playback-range');
    const timeOut = document.getElementById('playback-time');
    const toggleBtn = document.querySelector('[data-playback-toggle]');
    const recordSvg = document.querySelector('.record-chart .chart-svg');
    if (range && recordSvg) {
      const vb = (recordSvg.getAttribute('viewBox') || '0 0 660 270').split(/\s+/).map(Number);
      const w = vb[2] || 660, h = vb[3] || 270, l = 40, r = 16, t = 15, b = 32;
      const ns = 'http://www.w3.org/2000/svg';
      const line = document.createElementNS(ns, 'line');
      line.setAttribute('y1', String(t));
      line.setAttribute('y2', String(h - b));
      line.setAttribute('class', 'chart-scrubber-line');
      const goalDot = document.createElementNS(ns, 'circle');
      goalDot.setAttribute('r', '4.5');
      goalDot.setAttribute('fill', '#f2b544');
      goalDot.setAttribute('stroke', '#21251f');
      goalDot.setAttribute('stroke-width', '1.6');
      const actualDot = document.createElementNS(ns, 'circle');
      actualDot.setAttribute('r', '5.5');
      actualDot.setAttribute('fill', '#466448');
      actualDot.setAttribute('stroke', '#fffefa');
      actualDot.setAttribute('stroke-width', '2');
      recordSvg.append(line, goalDot, actualDot);

      const goalEl = document.querySelector('[data-scrubber-goal]');
      const actualEl = document.querySelector('[data-scrubber-actual]');
      const errEl = document.querySelector('[data-scrubber-err]');
      const eventRows = [...document.querySelectorAll('[data-event-time]')];

      const syncAt = sec => {
        const clamped = Math.min(10, Math.max(0, sec));
        const sample = samplePointAt(clamped);
        const x = l + (clamped / 10) * (w - l - r);
        const yGoal = h - b - ((sample.goal - 118) / 12) * (h - t - b);
        const yAct = h - b - ((sample.actual - 118) / 12) * (h - t - b);
        line.setAttribute('x1', x.toFixed(1));
        line.setAttribute('x2', x.toFixed(1));
        goalDot.setAttribute('cx', x.toFixed(1));
        goalDot.setAttribute('cy', yGoal.toFixed(1));
        actualDot.setAttribute('cx', x.toFixed(1));
        actualDot.setAttribute('cy', yAct.toFixed(1));
        if (timeOut) timeOut.textContent = `${clamped.toFixed(1)} s`;
        if (goalEl) goalEl.textContent = sample.goal.toFixed(1);
        if (actualEl) actualEl.textContent = sample.actual.toFixed(2);
        if (errEl) errEl.textContent = `${sample.err >= 0 ? '+' : ''}${sample.err.toFixed(2)}`;

        let currentRow = eventRows[0] || null;
        for (const row of eventRows) {
          if (clamped + 0.001 >= Number(row.dataset.eventTime)) currentRow = row;
        }
        eventRows.forEach(row => row.classList.toggle('is-current-event', row === currentRow));
      };

      syncAt(Number(range.value) || 0);

      let playRaf = 0;
      let playing = false;
      let lastTs = 0;
      const stopPlayback = () => {
        playing = false;
        if (playRaf) { cancelAnimationFrame(playRaf); playRaf = 0; }
        if (toggleBtn) {
          toggleBtn.classList.remove('is-playing');
          toggleBtn.textContent = '▶ 播放';
        }
      };
      const stepPlayback = ts => {
        if (!playing) return;
        const dt = lastTs ? Math.min(0.1, (ts - lastTs) / 1000) : 0;
        lastTs = ts;
        let next = Number(range.value) + dt * 1.4;
        if (next >= 10) next = 0;
        range.value = next.toFixed(2);
        syncAt(next);
        playRaf = requestAnimationFrame(stepPlayback);
      };

      const onInput = () => {
        if (playing) stopPlayback();
        syncAt(Number(range.value));
      };
      const onToggle = () => {
        if (playing) {
          stopPlayback();
        } else {
          playing = true;
          lastTs = 0;
          if (Number(range.value) >= 9.95) range.value = '0';
          toggleBtn.classList.add('is-playing');
          toggleBtn.textContent = '⏸ 暂停';
          playRaf = requestAnimationFrame(stepPlayback);
        }
      };

      range.addEventListener('input', onInput);
      toggleBtn?.addEventListener('click', onToggle);
      cleanupFns.push(() => {
        stopPlayback();
        range.removeEventListener('input', onInput);
        toggleBtn?.removeEventListener('click', onToggle);
      });
    }
  }

  function onRoute(route) {
    activeRoute = route || 'home';
    document.body.classList.toggle('is-console', activeRoute === 'console');
    document.body.classList.toggle('is-tutorial', activeRoute === 'learn' || activeRoute === 'article');
    clearPageEffects();
    ensureGlobalChrome();
    requestAnimationFrame(syncNavIndicator);

    const mainEl = document.querySelector('#main');
    if (activeRoute === 'console') {
      mainEl?.classList.remove('page-enter');
      if (phys.raf) { cancelAnimationFrame(phys.raf); phys.raf = 0; }
      return;
    }

    phys.scrollTarget = window.scrollY || 0;
    phys.scrollY = phys.scrollTarget;

    if (mainEl && !reducedMotion() && activeRoute !== 'home') {
      mainEl.classList.remove('page-enter');
      void mainEl.offsetWidth;
      mainEl.classList.add('page-enter');
    } else {
      mainEl?.classList.remove('page-enter');
    }

    setupHeroAndScrollTargets();
    setupMagneticButtons();
    setupScrollRevealAndCounters();
    setupCinemaVideos();
    setupInteractiveCharts();
    wakePhysics();
  }

  window.addEventListener('scroll', () => {
    phys.scrollTarget = window.scrollY || 0;
    phys.chapterDirty = true;
    wakePhysics();
  }, { passive: true });

  window.addEventListener('pointermove', e => {
    if (e.pointerType === 'touch' || activeRoute === 'console') return;
    if (!phys.pointerSeen) {
      phys.pointerSeen = true;
      phys.mouseX = e.clientX;
      phys.mouseY = e.clientY;
      document.body.classList.add('has-pointer');
    }
    phys.mouseTargetX = e.clientX;
    phys.mouseTargetY = e.clientY;
    phys.normTargetX = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 2;
    phys.normTargetY = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * 2;
    wakePhysics();
  }, { passive: true });

  window.addEventListener('resize', () => {
    syncNavIndicator();
    wakePhysics();
  }, { passive: true });

  document.fonts?.ready.then(syncNavIndicator);

  root.HatcheryMotion = Object.freeze({ onRoute });
})(typeof window !== 'undefined' ? window : globalThis);
