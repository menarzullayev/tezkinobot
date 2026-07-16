import { displayTitle, getById, hydrateMovie, similarMovies, categoryLabel } from '../data.js';
import { navigate } from '../router.js';
import { getSourceLabel, listQualities, resolvePlayUrl } from '../streamAdapter.js';
import { catalogCardHtml } from './cards.js';
import { resetHome } from './home.js';

function escapeHtml(str) {
  return String(str)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function playerMarkup(movie, fileUrl = '') {
  return `
    <div class="player-stage">
      <video
        id="player"
        class="player-video"
        controls
        playsinline
        preload="auto"
        poster="${escapeHtml(movie.poster || '')}"
        ${fileUrl ? `src="${escapeHtml(fileUrl)}"` : ''}
      >
        Brauzeringiz video o‘ynatishni qo‘llab-quvvatlamaydi.
      </video>
      <div class="player-overlay" id="player-overlay" hidden>
        <p class="player-overlay__brand">Tez<span>kino</span></p>
        <p class="player-overlay__title" data-ov-title></p>
      </div>
      <p class="player-status" id="player-status" hidden></p>
    </div>
  `;
}

function bindPlayer(root, movie, quality) {
  const video = root.querySelector('#player');
  const status = root.querySelector('#player-status');
  const overlay = root.querySelector('#player-overlay');
  const ovTitle = root.querySelector('[data-ov-title]');
  if (!video) return;

  if (ovTitle) ovTitle.textContent = displayTitle(movie);

  const show = (msg) => {
    if (!status) return;
    status.hidden = !msg;
    status.textContent = msg || '';
  };

  const setOverlay = (on) => {
    if (overlay) overlay.hidden = !on;
  };

  video.addEventListener('loadstart', () => {
    show('Yuklanmoqda…');
    setOverlay(true);
  });
  video.addEventListener('waiting', () => show('Buffer…'));
  video.addEventListener('canplay', () => {
    show('');
    setOverlay(false);
  });
  video.addEventListener('playing', () => {
    show('');
    setOverlay(false);
  });
  video.addEventListener('pause', () => {
    if (!video.ended) setOverlay(true);
  });

  video.addEventListener('loadedmetadata', () => {
    if (video.currentTime > 1 && video.currentTime >= video.duration - 2) {
      video.currentTime = 0;
    }
  });

  video.addEventListener('error', () => {
    const code = video.error?.code;
    const map = {
      1: 'Yuklash bekor qilindi',
      2: 'Tarmoq xatosi — stream ulanmadi',
      3: 'Video decode xatosi',
      4: 'Manba ochilmadi yoki format qo‘llab-quvvatlanmaydi',
    };
    show(map[code] || 'Video yuklanmadi. Boshqa sifatni tanlang.');
    setOverlay(true);
  });

  show('Stream yuklanmoqda…');
  setOverlay(true);
  resolvePlayUrl(movie, quality)
    .then((url) => {
      if (!url) {
        show(
          movie.hasStream === false
            ? 'Bu film uchun stream mavjud emas'
            : 'Stream URL topilmadi',
        );
        return;
      }
      video.src = url;
      video.load();
    })
    .catch((e) => {
      console.error(e);
      show(`Stream ulanmadi (${e.message || 'xato'})`);
    });
}

function paintWatch(root, movies, movie) {
  const qualities = listQualities(movie);
  const initialQuality = qualities.includes('480p') ? '480p' : qualities[0] || '';
  const similar = similarMovies(movies, movie, 14);
  const source = getSourceLabel(movie);
  const title = displayTitle(movie);
  const cats = (movie.genres || movie.categories || []).map(categoryLabel);

  root.innerHTML = `
    <div class="page watch">
      <div class="watch__bar wrap">
        <a class="btn-ghost" href="#/" data-nav="/">← Katalog</a>
        <a class="brand brand--sm" href="#/" data-nav="/">Tez<span>kino</span></a>
      </div>

      <div class="player-shell">
        ${playerMarkup(movie)}
      </div>

      <div class="watch__body wrap">
        <div class="watch__main">
          <p class="watch__badges">
            <span class="badge-new">${escapeHtml(source)}</span>
            ${
              movie.sourceUrl
                ? `<a class="source-link" href="${escapeHtml(movie.sourceUrl)}" target="_blank" rel="noopener noreferrer">Manba</a>`
                : ''
            }
          </p>
          <h1 class="watch__title">${escapeHtml(title)}</h1>
          <p class="watch__meta">${[movie.year, ...cats].filter(Boolean).map(escapeHtml).join(' · ')}</p>
          <p class="watch__synopsis">${escapeHtml(movie.synopsis || '')}</p>
          ${
            qualities.length
              ? `<div class="quality" role="group" aria-label="Sifat">
                  ${qualities
                    .map(
                      (q) => `
                    <button
                      class="chip quality__btn ${q === initialQuality ? 'is-active' : ''}"
                      type="button"
                      data-quality="${escapeHtml(q)}"
                    >${escapeHtml(q)}</button>
                  `,
                    )
                    .join('')}
                </div>`
              : ''
          }
        </div>
      </div>

      ${
        similar.length
          ? `<section class="rail similar-rail" aria-label="O‘xshash">
              <div class="rail__head wrap">
                <h2 class="rail__title">O‘xshash filmilar</h2>
              </div>
              <div class="rail__track" role="list" data-similar>
                ${similar
                  .map((m) => catalogCardHtml(m, { displayTitle, categoryLabel }))
                  .join('')}
              </div>
            </section>`
          : ''
      }
    </div>
  `;

  bindPlayer(root, movie, initialQuality);

  root.querySelector('.quality')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-quality]');
    if (!btn) return;
    root.querySelectorAll('.quality__btn').forEach((b) => {
      b.classList.toggle('is-active', b === btn);
    });
    const shell = root.querySelector('.player-shell');
    if (shell) {
      shell.innerHTML = playerMarkup(movie);
      bindPlayer(root, movie, btn.dataset.quality);
    }
  });

  root.addEventListener('click', (e) => {
    const card = e.target.closest('.card[data-id]');
    if (card) {
      navigate(`/watch/${card.dataset.id}`);
      return;
    }
    const nav = e.target.closest('[data-nav]');
    if (nav) {
      e.preventDefault();
      resetHome();
      navigate(nav.dataset.nav);
    }
  });
}

export async function renderWatch(root, movies, id) {
  let movie = getById(movies, id);
  if (!movie) {
    root.innerHTML = `
      <div class="page watch">
        <div class="state wrap">
          <p class="state__title">Film topilmadi</p>
          <p class="state__text">Katalogga qayting yoki boshqa id ni sinang.</p>
          <a class="btn" href="#/" data-nav="/">Katalog</a>
        </div>
      </div>
    `;
    root.querySelector('[data-nav]')?.addEventListener('click', (e) => {
      e.preventDefault();
      resetHome();
      navigate('/');
    });
    return;
  }

  root.innerHTML = `
    <div class="page watch">
      <div class="watch-loading wrap">
        <div class="skel skel-player"></div>
        <div class="skel skel-line" style="width:40%;margin-top:1.5rem"></div>
        <div class="skel skel-line" style="width:70%;margin-top:0.75rem"></div>
      </div>
    </div>
  `;

  try {
    movie = await hydrateMovie(movie);
  } catch (e) {
    console.warn(e);
  }
  paintWatch(root, movies, movie);
}
