/**
 * Horizontal category rails + shared poster card markup.
 */

function escapeHtml(str) {
  return String(str)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

/** Poster card — lazy image, placeholder, truncated title. */
export function catalogCardHtml(movie, { displayTitle, categoryLabel }) {
  const title = displayTitle(movie);
  const cats = (movie.genres || movie.categories || []).slice(0, 2).map(categoryLabel);
  const year = movie.year || '';
  const sub = [year, ...cats].filter(Boolean).join(' · ');
  const poster = movie.poster || '';
  const badge =
    movie.hasStream === false
      ? `<span class="card__badge">Stream yo‘q</span>`
      : '';
  const art = poster
    ? `<img class="card__img" src="${escapeHtml(poster)}" alt="" loading="lazy" decoding="async" />`
    : `<span class="card__ph" aria-hidden="true">Tezkino</span>`;
  return `
    <button class="card" type="button" role="listitem" data-id="${escapeHtml(movie.id)}" aria-label="${escapeHtml(title)} tomosha">
      <div class="card__poster">${art}${badge}<span class="card__play" aria-hidden="true"></span></div>
      <div class="card__meta">
        <h3 class="card__title">${escapeHtml(title)}</h3>
        <p class="card__sub">${escapeHtml(sub)}</p>
      </div>
    </button>
  `;
}

export function railHtml(row, { displayTitle, categoryLabel }) {
  const cards = row.items
    .map((m) => catalogCardHtml(m, { displayTitle, categoryLabel }))
    .join('');
  return `
    <section class="rail" data-rail="${escapeHtml(row.id)}" aria-label="${escapeHtml(row.label)}">
      <div class="rail__head wrap">
        <h2 class="rail__title">${escapeHtml(row.label)}</h2>
        <button class="rail__more" type="button" data-genre="${escapeHtml(row.id)}">
          Barchasi${row.count ? ` · ${row.count.toLocaleString('uz')}` : ''}
        </button>
      </div>
      <div class="rail__track" role="list">${cards}</div>
    </section>
  `;
}

export function skeletonHomeHtml() {
  return `
    <div class="page home home--skeleton" aria-busy="true">
      <div class="skel skel-hero"></div>
      <div class="wrap skel-rails">
        <div class="skel skel-line"></div>
        <div class="skel-row">${Array.from({ length: 6 }, () => '<div class="skel skel-card"></div>').join('')}</div>
        <div class="skel skel-line"></div>
        <div class="skel-row">${Array.from({ length: 6 }, () => '<div class="skel skel-card"></div>').join('')}</div>
      </div>
    </div>
  `;
}
