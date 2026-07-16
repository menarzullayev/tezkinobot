const listeners = new Set();

export function parseHash() {
  const raw = window.location.hash.replace(/^#/, '') || '/';
  const path = raw.startsWith('/') ? raw : `/${raw}`;
  const watch = path.match(/^\/watch\/([^/?#]+)/);
  if (watch) {
    return { name: 'watch', id: decodeURIComponent(watch[1]) };
  }
  return { name: 'home' };
}

export function navigate(to) {
  const hash = to.startsWith('#') ? to : `#${to.startsWith('/') ? to : `/${to}`}`;
  if (window.location.hash === hash) {
    listeners.forEach((fn) => fn(parseHash()));
    return;
  }
  window.location.hash = hash;
}

export function onRoute(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function startRouter() {
  const emit = () => listeners.forEach((fn) => fn(parseHash()));
  window.addEventListener('hashchange', emit);
  if (!window.location.hash) {
    window.location.hash = '#/';
  } else {
    emit();
  }
}
