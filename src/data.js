/**
 * Catalog data layer — loads slim public/catalog/index.json,
 * hydrates stream details from chunked streams/*.json on demand.
 */

const CATALOG_BASE = '/catalog';

let cache = null;
let metaCache = null;
let chunkMap = null;
const chunkCache = new Map();
const DETAIL_MEMO = new Map();

const CATEGORY_LABELS = {
  tarjima_kinolar: 'Tarjima',
  multfilmlar_multiklar: 'Multfilm',
  serial: 'Serial',
  premyera: 'Premyera',
  rusfilm: 'Rus film',
  xorijfilm: 'Xorij',
  dasturlar: 'Dastur',
  'o-yinlar': 'O‘yin',
  'onlayn-tv': 'TV',
};

function normalizeMovie(raw) {
  const categories = raw.categories || raw.genres || [];
  return {
    ...raw,
    id: String(raw.id),
    categories,
    genres: categories,
    titleShort: raw.titleShort || raw.title || '',
    hasStream: raw.hasStream ?? Boolean(raw.streams && Object.keys(raw.streams).length),
    qualities: raw.qualities || [],
    synopsis: raw.synopsis || '',
    source: raw.source || 'asilmedia',
  };
}

async function fetchJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url} → ${res.status}`);
  return res.json();
}

/** Prefer slim catalog; fall back to demo movies.json. */
export async function loadMovies() {
  if (cache) return cache;
  try {
    const [index, meta, map] = await Promise.all([
      fetchJson(`${CATALOG_BASE}/index.json`),
      fetchJson(`${CATALOG_BASE}/meta.json`).catch(() => null),
      fetchJson(`${CATALOG_BASE}/chunk-map.json`).catch(() => null),
    ]);
    metaCache = meta;
    chunkMap = map;
    cache = (Array.isArray(index) ? index : []).map(normalizeMovie);
    return cache;
  } catch (err) {
    console.warn('Slim catalog missing, falling back to movies.json', err);
    const res = await fetch('/movies.json');
    if (!res.ok) throw new Error('Filmlar yuklanmadi');
    cache = (await res.json()).map(normalizeMovie);
    return cache;
  }
}

export function getCatalogMeta() {
  return metaCache;
}

export function getFeatured(movies) {
  return movies.find((m) => m.featured) || movies[0];
}

export function getById(movies, id) {
  const sid = String(id);
  return movies.find((m) => m.id === sid) || null;
}

export function categoryLabel(id) {
  return CATEGORY_LABELS[id] || id;
}

export function allGenres(movies) {
  if (metaCache?.categories?.length) {
    return metaCache.categories.map((c) => c.id);
  }
  const set = new Set();
  movies.forEach((m) => (m.genres || m.categories || []).forEach((g) => set.add(g)));
  return [...set].sort((a, b) => categoryLabel(a).localeCompare(categoryLabel(b), 'uz'));
}

export function filterMovies(movies, { query = '', genre = '', requireStream = true } = {}) {
  const q = query.trim().toLowerCase();
  return movies.filter((m) => {
    if (requireStream && m.hasStream === false) return false;
    const cats = m.genres || m.categories || [];
    const matchGenre = !genre || cats.includes(genre);
    if (!matchGenre) return false;
    if (!q) return true;
    const hay = `${m.title || ''} ${m.titleShort || ''} ${cats.join(' ')}`.toLowerCase();
    return hay.includes(q);
  });
}

export function similarMovies(movies, movie, limit = 12) {
  if (!movie) return [];
  const cats = movie.genres || movie.categories || [];
  const scored = movies
    .filter((m) => m.id !== movie.id && m.hasStream !== false)
    .map((m) => {
      const other = m.genres || m.categories || [];
      const overlap = other.filter((g) => cats.includes(g)).length;
      return { m, overlap };
    })
    .sort((a, b) => b.overlap - a.overlap || (b.m.year || 0) - (a.m.year || 0));
  return scored.slice(0, limit).map((s) => s.m);
}

/** Home browse: ordered category rails (not one infinite grid). */
export function buildHomeRows(movies, { perRow = 24 } = {}) {
  const order = allGenres(movies);
  const rows = [];
  for (const id of order) {
    const items = filterMovies(movies, { genre: id }).slice(0, perRow);
    if (items.length < 4) continue;
    rows.push({
      id,
      label: categoryLabel(id),
      count: filterMovies(movies, { genre: id }).length,
      items,
    });
  }
  // Fallback “Yangi” rail if categories thin
  if (!rows.length && movies.length) {
    rows.push({
      id: '',
      label: 'Katalog',
      count: movies.length,
      items: movies.slice(0, perRow),
    });
  }
  return rows;
}

export function isBrowseMode(state) {
  return !(state?.query || '').trim() && !(state?.genre || '');
}

/**
 * Merge stream URLs + synopsis from catalog/streams chunk.
 * Keeps streamAdapter.js contract (movie.streams).
 */
export async function hydrateMovie(movie) {
  if (!movie) return null;
  if (movie.streams && Object.keys(movie.streams).length) {
    return movie;
  }
  if (DETAIL_MEMO.has(movie.id)) {
    Object.assign(movie, DETAIL_MEMO.get(movie.id));
    return movie;
  }
  if (!chunkMap) {
    try {
      chunkMap = await fetchJson(`${CATALOG_BASE}/chunk-map.json`);
    } catch {
      return movie;
    }
  }
  const chunkIdx = chunkMap[movie.id];
  if (chunkIdx == null) {
    return movie;
  }
  const file = `${CATALOG_BASE}/streams/${String(chunkIdx).padStart(4, '0')}.json`;
  let chunk = chunkCache.get(chunkIdx);
  if (!chunk) {
    chunk = await fetchJson(file);
    chunkCache.set(chunkIdx, chunk);
  }
  const detail = chunk[movie.id];
  if (!detail) return movie;
  const patch = {
    streams: detail.streams || {},
    synopsis: detail.synopsis || movie.synopsis || '',
    sourceUrl: detail.sourceUrl || movie.sourceUrl || '',
    hasStream: Boolean(detail.streams && Object.keys(detail.streams).length),
  };
  DETAIL_MEMO.set(movie.id, patch);
  Object.assign(movie, patch);
  return movie;
}

export function displayTitle(movie) {
  return movie?.titleShort || movie?.title || '';
}

export function debounce(fn, ms = 280) {
  let t = 0;
  return (...args) => {
    window.clearTimeout(t);
    t = window.setTimeout(() => fn(...args), ms);
  };
}
