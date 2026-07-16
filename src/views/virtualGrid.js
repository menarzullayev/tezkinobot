export { catalogCardHtml } from './cards.js';

/**
 * Lightweight virtualized CSS grid for the home catalog.
 * Renders only visible rows (+ overscan). No external deps.
 */

function measureColumns(el, minCard = 160, gap = 24) {
  const width = el.clientWidth || 320;
  const cols = Math.max(1, Math.floor((width + gap) / (minCard + gap)));
  return cols;
}

function estimateRowHeight(colWidth) {
  // poster 2/3 + meta ~56
  const posterH = colWidth * 1.5;
  return Math.ceil(posterH + 56 + 24);
}

/**
 * @param {HTMLElement} host — empty container that becomes the virtual scroller
 * @param {object} opts
 * @param {() => any[]} opts.getItems
 * @param {(item: any) => string} opts.renderCard
 * @param {number} [opts.overscan=2]
 * @param {() => void} [opts.onScroll]
 */
export function createVirtualGrid(host, opts) {
  const overscan = opts.overscan ?? 2;
  const getItems = opts.getItems;
  const renderCard = opts.renderCard;

  host.classList.add('vgrid');
  host.innerHTML = `
    <div class="vgrid__spacer" aria-hidden="true"></div>
    <div class="vgrid__window" role="list"></div>
  `;
  const spacer = host.querySelector('.vgrid__spacer');
  const windowEl = host.querySelector('.vgrid__window');

  let cols = 1;
  let rowH = 320;
  let raf = 0;
  let lastRange = '';

  const scrollRoot = () => {
    // Page scroll (home is document-tall)
    return document.scrollingElement || document.documentElement;
  };

  function layoutMetrics() {
    const gap = 24;
    const minCard = window.matchMedia('(min-width: 720px)').matches ? 180 : 160;
    cols = measureColumns(host, minCard, gap);
    const colWidth = (host.clientWidth - gap * (cols - 1)) / cols;
    rowH = estimateRowHeight(Math.max(120, colWidth));
  }

  function paint() {
    const items = getItems() || [];
    const total = items.length;
    const rows = Math.max(1, Math.ceil(total / cols) || 1);
    spacer.style.height = `${rows * rowH}px`;

    if (!total) {
      windowEl.innerHTML = '';
      windowEl.style.transform = '';
      lastRange = '';
      return;
    }

    const root = scrollRoot();
    const hostTop = host.getBoundingClientRect().top + root.scrollTop;
    const viewTop = root.scrollTop;
    const viewH = window.innerHeight;

    const relTop = Math.max(0, viewTop - hostTop);
    const firstRow = Math.max(0, Math.floor(relTop / rowH) - overscan);
    const visibleRows = Math.ceil(viewH / rowH) + overscan * 2;
    const lastRow = Math.min(rows - 1, firstRow + visibleRows);

    const start = firstRow * cols;
    const end = Math.min(total, (lastRow + 1) * cols);
    const key = `${cols}:${start}:${end}:${total}`;
    if (key === lastRange) return;
    lastRange = key;

    const slice = items.slice(start, end);
    windowEl.style.transform = `translateY(${firstRow * rowH}px)`;
    windowEl.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`;
    windowEl.innerHTML = slice.map((item) => renderCard(item)).join('');
  }

  function schedule() {
    if (raf) return;
    raf = requestAnimationFrame(() => {
      raf = 0;
      paint();
      opts.onScroll?.();
    });
  }

  function refresh({ resetRange = true } = {}) {
    layoutMetrics();
    if (resetRange) lastRange = '';
    paint();
  }

  const onScroll = () => schedule();
  const onResize = () => refresh({ resetRange: true });

  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onResize);

  refresh();

  return {
    refresh,
    destroy() {
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onResize);
      if (raf) cancelAnimationFrame(raf);
    },
    getMetrics: () => ({ cols, rowH }),
  };
}
