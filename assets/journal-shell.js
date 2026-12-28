(() => {
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const scrollToSection = (element) => {
    element.scrollIntoView({ block: 'start', behavior: reducedMotion.matches ? 'instant' : 'smooth' });
  };

  const menuOpen = document.querySelector('#menuOpen');
  const menu = document.querySelector('#overlayNav');
  const menuClose = document.querySelector('#menuClose');
  const closeMenu = (returnFocus) => {
    menu.classList.remove('open');
    menu.inert = true;
    menuOpen.setAttribute('aria-expanded', 'false');
    if (returnFocus) menuOpen.focus({ preventScroll: true });
  };
  menuOpen.addEventListener('click', () => {
    menu.inert = false;
    menu.classList.add('open');
    menuOpen.setAttribute('aria-expanded', 'true');
    menuClose.focus({ preventScroll: true });
  });
  menuClose.addEventListener('click', () => closeMenu(true));
  menu.querySelectorAll('a').forEach(link => link.addEventListener('click', () => closeMenu(false)));

  const activeTab = document.querySelector('[data-go="journal"]');
  const promoBar = document.querySelector('.promo-bar');
  const viewbar = document.querySelector('#viewbar');
  const tabRow = viewbar.querySelector('.viewbar-in');
  const topbar = document.querySelector('.topbar');
  const pinTabBar = () => {
    const promoBottom = promoBar ? Math.round(promoBar.getBoundingClientRect().bottom) : 0;
    topbar.style.top = promoBottom + 'px';
    const topbarBottom = Math.round(topbar.getBoundingClientRect().bottom);
    viewbar.style.top = topbarBottom + 'px';
    const viewbarHeight = Math.round(viewbar.getBoundingClientRect().height);
    document.documentElement.style.setProperty('--sticky-offset', (topbarBottom + viewbarHeight - 2) + 'px');
  };
  const syncTopbarBackdrop = () => {
    topbar.classList.toggle('is-scrolled', scrollY > 48);
  };
  const showSelectedTab = () => {
    if (activeTab.classList.contains('on') && tabRow.scrollWidth > tabRow.clientWidth) {
      tabRow.scrollLeft = tabRow.scrollWidth - tabRow.clientWidth;
    }
  };
  viewbar.addEventListener('click', (event) => {
    const button = event.target.closest('button[data-go]');
    if (!button) return;
    if (button.dataset.section) {
      scrollToSection(document.getElementById(button.dataset.section));
    } else {
      window.location.assign(button.dataset.href);
    }
  });
  document.querySelectorAll('.flow-w').forEach(button => {
    button.addEventListener('click', () => window.location.assign(button.dataset.href));
  });
  const fitNavigation = () => {
    pinTabBar();
    syncTopbarBackdrop();
    showSelectedTab();
  };
  fitNavigation();
  window.addEventListener('scroll', syncTopbarBackdrop, { passive: true });
  window.addEventListener('resize', fitNavigation);
  window.addEventListener('load', fitNavigation);
  window.addEventListener('pageshow', fitNavigation);
  document.fonts.ready.then(fitNavigation);

  const dock = document.querySelector('#plDock');
  const dockTitle = dock.querySelector('.pl-dock-t');
  const dockLink = dock.querySelector('.r6-playlist-destination a');
  const dockClose = dock.querySelector('.pl-dock-x');
  let selectedCover = null;
  function closePlaylist() {
    dock.classList.remove('open');
    dock.inert = true;
    if (selectedCover) selectedCover.setAttribute('aria-expanded', 'false');
    selectedCover = null;
  }
  dockClose.addEventListener('click', () => {
    const cover = selectedCover;
    closePlaylist();
    cover?.focus({ preventScroll: true });
  });
  document.querySelector('#heroPlRow').addEventListener('click', (event) => {
    const cover = event.target.closest('a[data-pl]');
    if (!cover || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (cover === selectedCover) {
      closePlaylist();
      return;
    }
    closePlaylist();
    selectedCover = cover;
    dockTitle.textContent = cover.querySelector('.pl-name').textContent + ' · ' + cover.dataset.provider;
    dockLink.href = cover.href;
    dockLink.textContent = cover.dataset.provider + '에서 열기 ↗';
    cover.setAttribute('aria-expanded', 'true');
    dock.inert = false;
    dock.classList.add('open');
  });
  document.querySelector('#mixSnd').addEventListener('click', () => scrollToSection(document.querySelector('#playlist')));
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    if (menu.classList.contains('open')) closeMenu(true);
    else if (selectedCover) dockClose.click();
  });

  const film = document.querySelector('#waitFilm');
  const filmPoster = document.querySelector('#waitFilmPoster');
  let visible = false;
  function syncFilm() {
    if (!visible || document.hidden || reducedMotion.matches) {
      film.pause();
      if (reducedMotion.matches) {
        film.hidden = true;
        filmPoster.hidden = false;
      }
      return;
    }
    if (!film.hasAttribute('src')) film.src = film.dataset.src;
    film.play().catch(() => {});
  }
  film.addEventListener('playing', () => {
    film.hidden = false;
    filmPoster.hidden = true;
  });
  film.addEventListener('error', () => {
    film.hidden = true;
    filmPoster.hidden = false;
  });
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    syncFilm();
  }, { rootMargin: '120px' }).observe(film.parentElement);
  reducedMotion.addEventListener('change', syncFilm);
  document.addEventListener('visibilitychange', syncFilm);
  window.addEventListener('pageshow', syncFilm);
})();
