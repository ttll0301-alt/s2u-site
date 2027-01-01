(() => {
  'use strict';
  const root = new URL('../', document.currentScript.src);
  const axes = {
    program: ['build', 'engine', 'movement', 'recovery'],
    purpose: ['experience', 'space', 'community', 'recovery'],
    way: document.querySelector('[data-inquiry-form]') ? ['directing', 'production', 'promotion', 'merchandise', 'content', 'talent'] : ['directing', 'production', 'promotion', 'merchandise', 'content', 'talent']
  };
  const categories = ["BRAND COLLAB", "COACHING", "COMMUNITY", "MOVEMENT", "NIGHT SESSION", "RECOVERY", "TRAINING", "collab", "own"];
  const storageKey = 's2u423-journal-r7-return';
  const form = document.querySelector('[data-experience-form]');
  const filterPanel = document.querySelector('#experience-filter');
  const inquiry = document.querySelector('[data-inquiry-form]');
  const videos = [...document.querySelectorAll('video')];
  const state = { program: [], purpose: [], way: [], category: '', expanded: false };

  const route = path => {
    const url = new URL(path, root);
    if (url.protocol === 'file:' && url.pathname.endsWith('/')) url.pathname += 'index.html';
    return url;
  };
  const readAxis = (params, axis) => {
    const values = (params.get(axis) || '').split(',');
    return axes[axis].filter(value => values.includes(value));
  };
  const context = params => {
    const result = new URLSearchParams();
    for (const axis of Object.keys(axes)) {
      const values = readAxis(params, axis);
      if (values.length) result.set(axis, values.join(','));
    }
    const category = params.get('category');
    if (categories.includes(category)) result.set('category', category);
    if (params.get('view') === 'all') result.set('view', 'all');
    return result;
  };
  const readURL = () => {
    const params = new URLSearchParams(location.search);
    for (const axis of Object.keys(axes)) state[axis] = readAxis(params, axis);
    state.category = categories.includes(params.get('category')) ? params.get('category') : '';
    state.expanded = params.get('view') === 'all';
    return params;
  };
  const initialParams = readURL();
  const filterQuery = () => {
    const result = new URLSearchParams();
    for (const axis of Object.keys(axes)) {
      const values = axes[axis].filter(value => state[axis].includes(value));
      if (values.length) result.set(axis, values.join(','));
    }
    if (state.category) result.set('category', state.category);
    return result;
  };
  const query = () => {
    const result = filterQuery();
    if (state.expanded) result.set('view', 'all');
    return result;
  };
  const readStored = () => {
    try {
      const stored = JSON.parse(sessionStorage.getItem(storageKey));
      if (!stored || typeof stored.url !== 'string' || stored.url.length > 4096) return null;
      const url = new URL(stored.url);
      const paths = ['journal/', 'journal/index.html'].map(path => new URL(path, root).pathname);
      if (url.origin !== root.origin || !paths.includes(url.pathname) || !url.href.startsWith(root.href)) return null;
      const y = Number.isFinite(stored.y) && stored.y >= 0 ? stored.y : 0;
      return { params: context(url.searchParams), y, open: stored.open === true };
    } catch {
      return null;
    }
  };
  const save = () => {
    try {
      sessionStorage.setItem(storageKey, JSON.stringify({ url: location.href, y: scrollY, open: filterPanel.open }));
    } catch {}
  };
  const restore = () => {
    const saved = readStored();
    const isCurrent = () => saved?.params.toString() === query().toString();
    if (!isCurrent()) return;
    filterPanel.open = saved.open;
    requestAnimationFrame(() => scrollTo({ top: saved.y, behavior: 'instant' }));
    document.fonts.ready.then(() => {
      if (isCurrent()) requestAnimationFrame(() => scrollTo({ top: saved.y, behavior: 'instant' }));
    });
  };

  if (form) {
    const grid = document.querySelector('#case-grid');
    const cards = [...grid.querySelectorAll('[data-case]')].map(node => ({
      node,
      links: node.querySelectorAll('[data-case-link]'),
      program: (node.dataset.program || '').split('|'),
      purpose: node.dataset.purpose.split('|'),
      way: node.dataset.way.split('|'),
      category: node.dataset.category.split('|')
    }));
    const firstCount = Number(grid.dataset.initialCount);
    const more = document.querySelector('[data-more-action]');
    const toggle = more.querySelector('button');
    const separateFilm = document.querySelector('[data-separate-film]');
    const axisButtons = document.querySelectorAll('#journal [data-axis]');
    const countLabel = document.querySelector('[data-count]');
    const empty = document.querySelector('[data-empty]');

    const apply = (updateURL = true) => {
      const filtered = filterQuery().size > 0;
      const params = query();
      const linkParams = params.size ? params : new URLSearchParams({ view: 'highlights' });
      let count = 0;
      for (const [index, card] of cards.entries()) {
        const matches = Object.keys(axes).every(axis => !state[axis].length
          || state[axis].some(value => card[axis].includes(value)))
          && (!state.category || card.category.includes(state.category));
        if (matches) count++;
        card.node.hidden = !matches || (!filtered && !state.expanded && index >= firstCount);
        for (const link of card.links) {
          const url = new URL(link.href);
          url.search = linkParams.toString();
          link.href = url.href;
        }
      }
      document.documentElement.classList.add('r4-js');
      more.hidden = filtered || cards.length <= firstCount;
      separateFilm.hidden = filtered || !state.expanded;
      if (separateFilm.hidden) separateFilm.open = false;
      toggle.setAttribute('aria-expanded', String(state.expanded));
      toggle.textContent = state.expanded ? '접기' : '더 보기 (' + (cards.length - firstCount) + '개)';
      for (const button of axisButtons) {
        const selected = state[button.dataset.axis];
        const value = button.dataset.value;
        button.setAttribute('aria-pressed', String(value ? selected.includes(value) : selected.length === 0));
      }
      countLabel.textContent = state.program.length ? state.program[0].toUpperCase() + ' 기록 ' + count + '개'
        : filtered ? '선택한 사례 ' + count + '개'
        : state.expanded ? '사례 ' + count + '개' : '사례 ' + count + '개 중 ' + firstCount + '개';
      empty.hidden = count > 0;
      document.dispatchEvent(new Event('s2u:results'));
      if (updateURL) try { history.replaceState(null, '', location.pathname + (params.size ? '?' + params : '') + location.hash); } catch {}
    };
    form.addEventListener('submit', event => event.preventDefault());
    for (const button of axisButtons) {
      button.addEventListener('click', () => {
        const { axis, value } = button.dataset;
        state[axis] = !value ? [] : state[axis].includes(value)
          ? state[axis].filter(item => item !== value) : axis === 'program' ? [value] : [...state[axis], value];
        apply();
        if (axis === 'program' && state.program.length) {
          document.querySelector('#archive').scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
        }
      });
    }
    for (const button of document.querySelectorAll('[data-reset]')) {
      button.addEventListener('click', () => {
        Object.assign(state, { program: [], purpose: [], way: [], category: '', expanded: true });
        apply();
      });
    }
    toggle.addEventListener('click', () => {
      state.expanded = !state.expanded;
      apply();
      if (state.expanded) {
        const firstNewLink = cards[firstCount].node.querySelector('h2 a');
        firstNewLink.focus({ preventScroll: true });
        cards[firstCount].node.scrollIntoView({ block: 'start', behavior: 'instant' });
      } else {
        toggle.scrollIntoView({ block: 'nearest', behavior: 'instant' });
      }
    });
    apply();
    document.addEventListener('click', event => {
      if (event.target.closest('[data-case-link]')) save();
    });
    addEventListener('pagehide', save);
    if (initialParams.has('restore')) restore();
    addEventListener('popstate', () => {
      readURL();
      apply(false);
      restore();
    });
    addEventListener('pageshow', event => {
      videos.forEach(video => video.pause());
      readURL();
      apply(false);
      const navigation = performance.getEntriesByType('navigation')[0];
      if (event.persisted || navigation?.type === 'back_forward' || initialParams.has('restore')) restore();
    });
  }

  const updateBackLinks = () => {
    const saved = readStored();
    const current = query();
    const explicit = current.size > 0 || initialParams.has('view') || initialParams.has('page');
    let target = current;
    if (saved && inquiry) {
      const sameFilters = ['program', 'purpose', 'way', 'category'].every(axis => current.get(axis) === saved.params.get(axis));
      if (sameFilters) target = saved.params;
    } else if (saved && !explicit) {
      target = saved.params;
    }
    const url = route('journal/');
    url.search = target.toString();
    if (saved?.params.toString() === target.toString()) url.searchParams.set('restore', '1');
    else url.hash = 'journal';
    for (const link of document.querySelectorAll('[data-back]')) link.href = url.href;
  };
  updateBackLinks();

  for (const button of document.querySelectorAll('[data-copy-email]')) {
    const panel = button.closest('.contact-panel');
    const address = panel.querySelector('[data-contact-email]');
    const status = panel.querySelector('[data-copy-status]');
    let reset;
    button.hidden = false;
    button.addEventListener('click', async () => {
      clearTimeout(reset);
      let copied = false;
      try {
        await navigator.clipboard.writeText(address.textContent.trim());
        copied = true;
      } catch {
        const selection = getSelection();
        const range = document.createRange();
        range.selectNodeContents(address);
        selection.removeAllRanges();
        selection.addRange(range);
        try {
          copied = document.execCommand('copy');
        } catch {}
        if (copied) selection.removeAllRanges();
      }
      button.textContent = copied ? '복사됨' : '주소를 선택했어요';
      status.textContent = copied ? '이메일 주소를 복사했습니다.' : '이메일 주소를 선택했습니다. 복사 명령을 사용해 주세요.';
      reset = setTimeout(() => {
        button.textContent = '이메일 주소 복사';
        status.textContent = '';
      }, 2500);
    });
  }

  // The existing inquiry URL still prepares a local mail draft when visited directly.
  if (inquiry) {
    for (const axis of Object.keys(axes)) {
      const select = inquiry.elements[axis];
      select.multiple = true;
      for (const option of select.options) {
        option.selected = state[axis].length ? state[axis].includes(option.value) : option.value === '';
      }
    }
    if ([...inquiry.elements.case.options].some(option => option.value === initialParams.get('case'))) {
      inquiry.elements.case.value = initialParams.get('case');
    }
    const chosen = axis => [...inquiry.elements[axis].selectedOptions]
      .filter(option => option.value).map(option => option.textContent).join(' / ') || '함께 정하기';
    const prepare = () => {
      for (const axis of Object.keys(axes)) {
        state[axis] = [...inquiry.elements[axis].selectedOptions].map(option => option.value)
          .filter(value => axes[axis].includes(value));
      }
      const current = filterQuery();
      updateBackLinks();
      if (inquiry.elements.case.value) current.set('case', inquiry.elements.case.value);
      history.replaceState(null, '', location.pathname + (current.size ? '?' + current : '') + location.hash);
      const text = [
        'S2:U 협업 검토 초안', '경험: ' + chosen('purpose'), '필요한 역할: ' + chosen('way'),
        '참고 사례: ' + inquiry.elements.case.selectedOptions[0].textContent, '조건: ' + inquiry.elements.brief.value,
        '', '새 협업 제안이며 세부 조건은 협의가 필요합니다.'
      ].join('\n');
      document.querySelector('output').textContent = text;
      const email = document.querySelector('[data-email-draft]');
      email.href = 'mailto:contact@sustaintoyou.com?subject=' + encodeURIComponent('S2:U 협업 문의') + '&body=' + encodeURIComponent(text);
      email.hidden = false;
    };
    inquiry.addEventListener('change', event => {
      const axis = event.target.name;
      if (axes[axis]) {
        const select = inquiry.elements[axis];
        let selected = [...select.selectedOptions].map(option => option.value);
        if (selected.includes('') && state[axis].length) selected = [];
        selected = selected.filter(value => axes[axis].includes(value));
        for (const option of select.options) {
          option.selected = selected.length ? selected.includes(option.value) : option.value === '';
        }
      }
      prepare();
    });
    inquiry.addEventListener('submit', event => {
      event.preventDefault();
      prepare();
    });
    prepare();
  }
})();
