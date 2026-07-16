import { LIBRARY_URL } from '../config.js';
import {
  allGenres,
  buildHomeRows,
  categoryLabel,
  debounce,
  displayTitle,
  filterMovies,
  getFeatured,
  hydrateMovie,
  isBrowseMode,
} from '../data.js';
import { navigate } from '../router.js';
import { catalogCardHtml, railHtml } from './cards.js';
import { createVirtualGrid } from './virtualGrid.js';

function escapeHtml(str) {
  return String(str)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

/** @type {null | { destroy: () => void, sync: (state: object) => void }} */
let mounted = null;

function unmount() {
  mounted?.destroy();
  mounted = null;
}

function mountHome(root, movies, state, setState) {
  const featured = getFeatured(movies);
  const featTitle = displayTitle(featured);
  const genres = allGenres(movies);
  const browse = isBrowseMode(state);

  root.innerHTML = `
    <div class="page home">
      <header class="site-header">
        <a class="brand" href="#/" data-nav="/">Tez<span>kino</span></a>
        <form class="search" role="search">
          <label class="search__field">
            <svg class="search__icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
              <circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" stroke-width="1.75"/>
              <path d="M16.2 16.2 20 20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round"/>
            </svg>
            <input
              type="search"
              name="q"
              placeholder="Film qidirish..."
              value="${escapeHtml(state.query)}"
              autocomplete="off"
              aria-label="Qidiruv"
            />
          </label>
        </form>
        <a
          class="header-link"
          href="${escapeHtml(LIBRARY_URL)}"
          target="_blank"
          rel="noopener noreferrer"
        >Kutubxona</a>
      </header>

      <section class="hero" aria-label="Tezkino">
        <div class="hero__media" style="${
          featured?.poster
            ? `background-image:url('${escapeHtml(featured.poster)}')`
            : ''
        }"></div>
        <div class="hero__veil"></div>
        <div class="hero__content">
          <p class="hero__eyebrow">Tezkino</p>
          <h1 class="hero__brand">Tez<span>kino</span></h1>
          <p class="hero__tagline">Professional kinoteatr — qidiruv, janrlar, to‘liq katalog.</p>
          ${
            featured
              ? `<div class="hero__feature">
                  <p class="hero__feature-label">Tavsiya</p>
                  <p class="hero__feature-title">${escapeHtml(featTitle)}</p>
                  <p class="hero__feature-text" data-hero-synopsis>${escapeHtml(
                    featured.synopsis || '',
                  )}</p>
                  <div class="hero__actions">
                    <button class="btn" type="button" data-watch="${escapeHtml(featured.id)}">Tomosha qilish</button>
                    <button class="btn btn--secondary" type="button" data-scroll-catalog>Katalog</button>
                  </div>
                </div>`
              : ''
          }
        </div>
      </section>

      <nav class="chiprail wrap" aria-label="Kategoriyalar" data-chips>
        <button class="chip ${state.genre ? '' : 'is-active'}" type="button" data-genre="">Hammasi</button>
        ${genres
          .map(
            (g) => `
          <button class="chip ${state.genre === g ? 'is-active' : ''}" type="button" data-genre="${escapeHtml(g)}">${escapeHtml(categoryLabel(g))}</button>
        `,
          )
          .join('')}
      </nav>

      <div class="home-browse" data-browse ${browse ? '' : 'hidden'}>
        <div data-rails></div>
      </div>

      <section class="catalog wrap" data-search-pane ${browse ? 'hidden' : ''}>
        <div class="catalog__head">
          <h2 class="catalog__title">Natijalar <span class="catalog__count" data-count></span></h2>
        </div>
        <div class="state state--empty state--inline" data-empty hidden>
          <p class="state__title">Hech narsa topilmadi</p>
          <p class="state__text">Boshqa so‘z yoki kategoriyani sinab ko‘ring.</p>
        </div>
        <div class="vgrid-host" data-grid></div>
      </section>
    </div>
  `;

  const input = root.querySelector('.search input');
  const countEl = root.querySelector('[data-count]');
  const emptyEl = root.querySelector('[data-empty]');
  const gridHost = root.querySelector('[data-grid]');
  const chips = root.querySelector('[data-chips]');
  const browseEl = root.querySelector('[data-browse]');
  const searchPane = root.querySelector('[data-search-pane]');
  const railsHost = root.querySelector('[data-rails]');

  let filtered = filterMovies(movies, { query: state.query, genre: state.genre });

  const grid = createVirtualGrid(gridHost, {
    getItems: () => filtered,
    renderCard: (m) => catalogCardHtml(m, { displayTitle, categoryLabel }),
  });

  function paintRails() {
    if (!railsHost) return;
    const rows = buildHomeRows(movies, { perRow: 22 });
    railsHost.innerHTML = rows
      .map((row) => railHtml(row, { displayTitle, categoryLabel }))
      .join('');
  }

  function applyFilterFromState(next) {
    const mode = isBrowseMode(next);
    filtered = filterMovies(movies, { query: next.query, genre: next.genre });
    const n = filtered.length;

    if (browseEl) browseEl.hidden = !mode;
    if (searchPane) searchPane.hidden = mode;

    chips?.querySelectorAll('[data-genre]').forEach((el) => {
      el.classList.toggle('is-active', (el.dataset.genre || '') === (next.genre || ''));
    });

    if (mode) {
      paintRails();
      return;
    }

    countEl.textContent = n ? `(${n.toLocaleString('uz')})` : '';
    emptyEl.hidden = n > 0;
    gridHost.hidden = n === 0;
    grid.refresh({ resetRange: true });
  }

  const debouncedQuery = debounce((value) => {
    setState({ query: value }, { soft: true });
  }, 280);

  root.querySelector('.search')?.addEventListener('submit', (e) => e.preventDefault());
  input?.addEventListener('input', (e) => debouncedQuery(e.target.value));

  chips?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-genre]');
    if (!btn) return;
    setState({ genre: btn.dataset.genre || '', query: state.query }, { soft: true });
  });

  root.addEventListener('click', (e) => {
    const more = e.target.closest('.rail__more[data-genre]');
    if (more) {
      setState({ genre: more.dataset.genre || '', query: '' }, { soft: true });
      window.scrollTo({ top: 0, behavior: 'smooth' });
      return;
    }
    if (e.target.closest('[data-scroll-catalog]')) {
      root.querySelector('[data-chips]')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      return;
    }
    const watch = e.target.closest('[data-watch]');
    if (watch) {
      navigate(`/watch/${watch.dataset.watch}`);
      return;
    }
    const card = e.target.closest('.card[data-id]');
    if (card) {
      navigate(`/watch/${card.dataset.id}`);
      return;
    }
    const nav = e.target.closest('[data-nav]');
    if (nav) {
      e.preventDefault();
      navigate(nav.dataset.nav);
    }
  });

  applyFilterFromState(state);

  if (featured && !featured.synopsis) {
    hydrateMovie(featured).then((m) => {
      const text = root.querySelector('[data-hero-synopsis]');
      if (text && m?.synopsis) text.textContent = m.synopsis;
    });
  }

  return {
    destroy() {
      grid.destroy();
    },
    sync(next) {
      if (input && document.activeElement !== input && input.value !== next.query) {
        input.value = next.query;
      }
      applyFilterFromState(next);
    },
  };
}

export function renderHome(root, movies, state, setState, opts = {}) {
  if (opts.soft && mounted) {
    mounted.sync(state);
    return;
  }
  unmount();
  mounted = mountHome(root, movies, state, setState);
}

export function resetHome() {
  unmount();
}
