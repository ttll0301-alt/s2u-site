/* R7 Preview engine: 1-active-clip cap, PC hover preview, mobile center-1 scroll preview,
   original-audio preservation with NotAllowedError muted fallback and corner sound toggle. */
(() => {
  'use strict';

  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const fine = matchMedia('(hover: hover) and (pointer: fine)');
  const connection = navigator.connection;

  const SVG_MUTED = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="22" y1="9" x2="16" y2="15"/><line x1="16" y1="9" x2="22" y2="15"/></svg>';
  const SVG_UNMUTED = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/></svg>';

  const states = [...document.querySelectorAll('.quiet-media')].map(box => ({
    box,
    video: box.querySelector('video'),
    soundBtn: box.querySelector('.media-sound-btn'),
    status: box.querySelector('.media-status'),
    hasAudio: box.dataset.hasAudio === 'true',
    title: box.dataset.title || '',
    epoch: 0,
    wanted: false,
    running: false,
    pending: false,
    audible: false,
    noticeTimer: 0,
    deadline: 0,
  }));

  let active = null;
  let userMuted = false;
  let soundUnlocked = false;
  let fallbackCount = 0;
  let scrollPickTimer = 0;

  const isMobileAuto = () => !fine.matches;

  const visible = s => {
    if (document.hidden || s.box.getClientRects().length === 0) return false;
    const r = s.box.getBoundingClientRect();
    return r.bottom > 0 && r.top < innerHeight;
  };

  const announce = (s, text) => {
    if (s.status) s.status.textContent = text;
  };

  const clearTimers = s => {
    clearTimeout(s.noticeTimer);
    clearTimeout(s.deadline);
    s.noticeTimer = 0;
    s.deadline = 0;
  };

  const paintSoundBtn = s => {
    if (!s.soundBtn || !s.hasAudio) return;
    const showingSoundOn = !userMuted && (s.running ? !s.video.muted : soundUnlocked);
    s.soundBtn.setAttribute('aria-pressed', String(showingSoundOn));
    s.soundBtn.setAttribute('aria-label', s.title + (showingSoundOn ? ' 소리 끄기' : ' 소리 켜기'));
    s.soundBtn.dataset.soundIcon = showingSoundOn ? 'unmuted' : 'muted';
    s.soundBtn.innerHTML = showingSoundOn ? SVG_UNMUTED : SVG_MUTED;
    s.box.dataset.soundState = showingSoundOn
      ? 'unmuted'
      : userMuted
        ? 'muted-user'
        : s.box.dataset.autoplayFallback
          ? 'muted-fallback'
          : 'muted-idle';
  };

  const paintAllSoundBtns = () => states.forEach(paintSoundBtn);

  const paint = s => {
    s.box.classList.toggle('is-running', s.running);
    s.box.dataset.mediaState = s.running ? 'playing' : s.pending ? 'pending' : 'idle';
    s.box.setAttribute('aria-busy', String(s.pending));
    paintSoundBtn(s);
  };

  const stop = (s, release = true) => {
    s.epoch++;
    clearTimers(s);
    s.wanted = false;
    s.running = false;
    s.pending = false;
    s.audible = false;
    if (active === s) active = null;
    s.video.pause();
    paint(s);
    announce(s, '');
    if (release && s.video.querySelector('source[src]')) {
      for (const source of s.video.querySelectorAll('source')) source.removeAttribute('src');
      s.video.load();
    }
  };

  const stopAll = () => states.forEach(s => stop(s));

  const automaticAllowed = () =>
    !reduce.matches &&
    !connection?.saveData &&
    !['slow-2g', '2g'].includes(connection?.effectiveType);

  const markRunning = s => {
    if (!s.wanted || !visible(s)) {
      stop(s);
      return;
    }
    clearTimers(s);
    s.pending = false;
    s.running = true;
    s.audible = s.hasAudio && !s.video.muted;
    announce(s, '');
    paint(s);
    paintAllSoundBtns();
  };

  const play = async (s, trigger) => {
    const manual = trigger === 'sound-button';
    if (!visible(s) || (!manual && !automaticAllowed())) return;
    if (active && active !== s) stop(active);
    if (s.wanted) stop(s);
    active = s;
    const ticket = ++s.epoch;
    s.wanted = true;
    s.pending = true;
    s.running = false;
    s.audible = false;
    s.box.dataset.autoplayFallback = '';

    const wantAudio = s.hasAudio && !userMuted;
    Object.assign(s.video, {
      controls: false,
      playsInline: true,
      loop: true,
      preload: 'none',
      muted: !wantAudio,
      defaultMuted: !wantAudio,
      volume: wantAudio ? 1 : 0,
    });
    for (const source of s.video.querySelectorAll('source[data-src]')) {
      source.src = source.dataset.src;
    }
    s.video.load();
    announce(s, '');
    paint(s);

    s.noticeTimer = setTimeout(() => {
      if (ticket === s.epoch && s.pending) {
        announce(s, '영상을 불러오고 있어요.');
      }
    }, 2500);
    s.deadline = setTimeout(() => {
      if (ticket !== s.epoch || !s.pending) return;
      stop(s);
      announce(s, '연결이 늦어 표지 사진으로 돌아왔어요.');
    }, 10000);

    try {
      await s.video.play();
      if (ticket !== s.epoch) {
        if (!s.wanted) s.video.pause();
        return;
      }
      if (!s.wanted || !visible(s)) {
        stop(s);
        return;
      }
      if (wantAudio && !s.video.muted) {
        soundUnlocked = true;
        s.audible = true;
      }
      if (!s.video.paused && s.video.readyState >= 2) markRunning(s);
    } catch (err) {
      if (ticket !== s.epoch) return;
      if (wantAudio) {
        fallbackCount++;
        s.box.dataset.autoplayFallback = err?.name || 'NotAllowedError';
        s.video.muted = true;
        s.video.defaultMuted = true;
        s.video.volume = 0;
        s.audible = false;
        try {
          await s.video.play();
          if (ticket !== s.epoch) {
            if (!s.wanted) s.video.pause();
            return;
          }
          if (!s.wanted || !visible(s)) {
            stop(s);
            return;
          }
          if (!s.video.paused && s.video.readyState >= 2) markRunning(s);
          else paintSoundBtn(s);
          return;
        } catch {
          if (ticket !== s.epoch) return;
        }
      }
      stop(s);
      announce(s, '재생이 어려워 표지 사진을 보여드려요.');
    }
  };

  const pickMobileCenter = () => {
    if (!isMobileAuto() || !automaticAllowed() || document.hidden) return null;
    const rawSticky = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--sticky-offset'));
    const topBound = Math.min(Number.isFinite(rawSticky) ? rawSticky : 120, innerHeight * 0.35);
    const center = (topBound + innerHeight) / 2;
    let best = null;
    let bestDist = Infinity;

    for (const s of states) {
      if (s.box.getClientRects().length === 0) continue;
      const r = s.box.getBoundingClientRect();
      if (r.height <= 0) continue;
      const visTop = Math.max(r.top, topBound);
      const visBot = Math.min(r.bottom, innerHeight);
      const visH = Math.max(0, visBot - visTop);
      const visRatio = visH / r.height;
      if (visRatio < 0.35) continue;
      const dist = Math.abs((r.top + r.bottom) / 2 - center);
      if (dist < bestDist) {
        bestDist = dist;
        best = s;
      }
    }

    if (best) {
      if (active !== best || (!best.running && !best.pending)) {
        play(best, 'scroll');
      }
      return best.box.dataset.caseSlug || 'goruck-dj';
    }
    if (active) stop(active);
    return null;
  };

  const scheduleMobilePick = (ms = 120) => {
    if (!isMobileAuto()) return;
    clearTimeout(scrollPickTimer);
    scrollPickTimer = setTimeout(pickMobileCenter, ms);
  };

  for (const s of states) {
    const { video, box, soundBtn } = s;
    Object.assign(video, { controls: false, muted: true, defaultMuted: true, volume: 0, loop: true });
    paint(s);

    box.addEventListener('pointerenter', e => {
      if (e.pointerType === 'mouse' && fine.matches && automaticAllowed()) {
        play(s, 'hover');
      }
    });
    box.addEventListener('pointerleave', e => {
      if (e.pointerType === 'mouse' && fine.matches) {
        stop(s);
      }
    });

    if (soundBtn && s.hasAudio) {
      soundBtn.addEventListener('click', e => {
        e.preventDefault();
        e.stopPropagation();
        const isShowingOn = soundBtn.getAttribute('aria-pressed') === 'true';
        if (isShowingOn) {
          userMuted = true;
          if (active && active.hasAudio) {
            active.video.muted = true;
            active.video.defaultMuted = true;
            active.video.volume = 0;
            active.audible = false;
          }
          paintAllSoundBtns();
        } else {
          userMuted = false;
          soundUnlocked = true;
          if (s.running) {
            s.video.muted = false;
            s.video.defaultMuted = false;
            s.video.volume = 1;
            s.audible = true;
            s.box.dataset.autoplayFallback = '';
            s.video.play().catch(() => {});
            paintAllSoundBtns();
          } else {
            play(s, 'sound-button');
          }
        }
      });
    }

    video.addEventListener('playing', () => {
      if (!s.wanted || !visible(s)) {
        stop(s);
        return;
      }
      states.forEach(other => {
        if (other !== s && (other.wanted || !other.video.paused)) stop(other);
      });
      markRunning(s);
    });
    video.addEventListener('pause', () => {
      if (video.paused && s.running && !s.pending) stop(s);
    });
    const onError = () => {
      if (!s.wanted) return;
      stop(s);
      announce(s, '영상을 열 수 없어 표지 사진을 보여드려요.');
    };
    video.addEventListener('error', onError);
    video.querySelectorAll('source').forEach(source => source.addEventListener('error', onError));
  }

  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) {
        const s = states.find(x => x.box === entry.target);
        if (s && (s.running || s.pending)) stop(s);
      }
    }
    if (isMobileAuto()) scheduleMobilePick(100);
  }, { threshold: [0, 0.25, 0.5, 0.75, 1] });
  states.forEach(s => observer.observe(s.box));

  const stopInvisible = () => {
    states.forEach(s => {
      if (!visible(s)) stop(s);
    });
    if (isMobileAuto()) scheduleMobilePick(120);
  };

  new MutationObserver(stopInvisible).observe(document.body, {
    subtree: true,
    attributes: true,
    attributeFilter: ['hidden', 'data-page-hidden'],
  });

  const separateFilm = document.querySelector('[data-separate-film]');
  if (separateFilm) {
    separateFilm.addEventListener('toggle', () => {
      if (!separateFilm.open) {
        const dj = states.find(x => separateFilm.contains(x.box));
        if (dj) stop(dj);
      }
      scheduleMobilePick(120);
    });
  }

  window.addEventListener('scroll', () => scheduleMobilePick(120), { passive: true });
  window.addEventListener('resize', () => {
    if (!isMobileAuto() && active) {
      // Stop scroll-driven clip if switched to desktop
    }
    scheduleMobilePick(150);
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stopAll();
    else if (isMobileAuto()) scheduleMobilePick(150);
  });
  document.addEventListener('s2u:results', stopInvisible);
  addEventListener('pagehide', stopAll);
  addEventListener('pageshow', () => {
    stopAll();
    if (isMobileAuto()) scheduleMobilePick(180);
  });
  reduce.addEventListener('change', stopAll);
  fine.addEventListener('change', () => {
    stopAll();
    if (isMobileAuto()) scheduleMobilePick(150);
  });
  connection?.addEventListener('change', stopAll);

  window.S2UQuietMedia = {
    stopAll,
    automaticAllowed,
    pickMobileCenter,
    getState: () => ({
      active: active ? (active.box.dataset.caseSlug || 'goruck-dj') : null,
      userMuted,
      soundUnlocked,
      fallbackCount,
      playingCount: states.filter(x => !x.video.paused).length,
      isMobileAuto: isMobileAuto(),
    }),
  };
})();
