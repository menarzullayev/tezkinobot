import { createReadStream, statSync } from 'node:fs';

/** Serve a local file with HTTP Range (bytes). */
export function serveFileRange(req, res, filePath, contentType, extraHeaders = {}) {
  let st;
  try {
    st = statSync(filePath);
  } catch {
    res.writeHead(404, { ...extraHeaders, 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ error: 'file_missing' }));
    return;
  }

  const size = st.size;
  const range = req.headers.range;
  const type = contentType || 'application/octet-stream';

  if (!range) {
    res.writeHead(200, {
      ...extraHeaders,
      'Content-Type': type,
      'Content-Length': size,
      'Accept-Ranges': 'bytes',
      'Cache-Control': 'private, max-age=60',
    });
    createReadStream(filePath).pipe(res);
    return;
  }

  const m = /^bytes=(\d*)-(\d*)$/.exec(range);
  if (!m) {
    res.writeHead(416, {
      ...extraHeaders,
      'Content-Range': `bytes */${size}`,
    });
    res.end();
    return;
  }

  let start = m[1] === '' ? 0 : Number(m[1]);
  let end = m[2] === '' ? size - 1 : Number(m[2]);
  if (Number.isNaN(start) || Number.isNaN(end) || start > end || start >= size) {
    res.writeHead(416, {
      ...extraHeaders,
      'Content-Range': `bytes */${size}`,
    });
    res.end();
    return;
  }
  end = Math.min(end, size - 1);
  const chunk = end - start + 1;

  res.writeHead(206, {
    ...extraHeaders,
    'Content-Type': type,
    'Content-Length': chunk,
    'Content-Range': `bytes ${start}-${end}/${size}`,
    'Accept-Ranges': 'bytes',
    'Cache-Control': 'private, max-age=60',
  });
  createReadStream(filePath, { start, end }).pipe(res);
}
