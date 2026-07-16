import './styles/base.css';
import './styles/home.css';
import './styles/watch.css';

import { loadMovies } from './data.js';
import { onRoute, startRouter } from './router.js';
import { renderHome, resetHome } from './views/home.js';
import { renderWatch } from './views/watch.js';

const app = document.getElementById('app');

const ui = {
  query: '',
  genre: '',
};

let movies = [];

function setHomeState(partial, opts = {}) {
  Object.assign(ui, partial);
  renderHome(app, movies, ui, setHomeState, { soft: Boolean(opts.soft) });
}

async function boot() {
  try {
    app.innerHTML = `
      <div class="state state--inline">
        <p class="state__title">Tezkino</p>
        <p class="state__text">Katalog yuklanmoqda…</p>
      </div>`;
    movies = await loadMovies();
  } catch (err) {
    app.innerHTML = `
      <div class="state">
        <h1 class="state__title">Yuklash xatosi</h1>
        <p class="state__text">${String(err.message || err)}</p>
      </div>`;
    return;
  }

  onRoute((route) => {
    if (route.name === 'watch') {
      renderWatch(app, movies, route.id);
      return;
    }
    resetHome();
    renderHome(app, movies, ui, setHomeState);
  });

  startRouter();
}

boot();
