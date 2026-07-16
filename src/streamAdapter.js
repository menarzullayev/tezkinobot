/**
 * Stream sources:
 * - asilmedia CDN (direct MP4)
 * - telegram via signed ticket proxy (stream.bugvector.uz)
 * - demo MP4
 */

const STREAM_API =
  import.meta.env.VITE_STREAM_API || 'https://stream.bugvector.uz';

export function getStreamUrl(movie, quality = '480p') {
  if (!movie) return '';
  if (movie.source === 'telegram') return '';
  const streams = movie.streams || {};
  const raw =
    streams[quality] ||
    streams['480p'] ||
    streams['720p'] ||
    streams['1080p'] ||
    movie.demoStream ||
    '';
  return toPlayableUrl(raw);
}

export async function resolvePlayUrl(movie, quality = '480p') {
  if (!movie) return '';
  if (movie.source === 'telegram') {
    const res = await fetch(`${STREAM_API}/v1/ticket`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: movie.id }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.error || `ticket_${res.status}`);
    }
    const data = await res.json();
    return data.playUrl || '';
  }
  return getStreamUrl(movie, quality);
}

export function listQualities(movie) {
  if (!movie?.streams) return [];
  const order = ['480p', '720p', '1080p'];
  return order.filter((q) => Boolean(movie.streams[q]));
}

export function getSourceLabel(movie) {
  if (movie?.source === 'asilmedia') return 'AsilMedia';
  if (movie?.source === 'telegram') return 'Tezkino Storage';
  return 'Demo';
}

/** Encode path safely once (spaces / apostrophe). */
export function toPlayableUrl(raw) {
  if (!raw) return '';
  let url = String(raw).trim();
  try {
    url = decodeURIComponent(url);
  } catch {
    /* keep */
  }
  try {
    const u = new URL(url);
    u.pathname = u.pathname
      .split('/')
      .map((seg) => encodeURIComponent(decodeURIComponent(seg)))
      .join('/');
    return u.toString();
  } catch {
    return encodeURI(url).replace(/'/g, '%27');
  }
}
