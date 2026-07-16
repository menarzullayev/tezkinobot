import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { getEntry, upsertEntry, listEntries } from './indexStore.js';
import { signPlay, verifyPlay } from './sign.js';
import { serveFileRange } from './serveFile.js';

const __dirname = dirname(fileURLToPath(import.meta.url));

function loadEnv() {
  const path = join(__dirname, '..', '.env');
  try {
    for (const line of readFileSync(path, 'utf8').split('\n')) {
      const t = line.trim();
      if (!t || t.startsWith('#') || !t.includes('=')) continue;
      const i = t.indexOf('=');
      const k = t.slice(0, i);
      const v = t.slice(i + 1);
      if (!(k in process.env)) process.env[k] = v;
    }
  } catch {
    /* optional */
  }
}

loadEnv();

const PORT = Number(process.env.PORT || 8787);
const BOT_TOKEN = process.env.BOT_TOKEN;
const LOCAL_BOT_API = (process.env.LOCAL_BOT_API || 'http://127.0.0.1:8081').replace(/\/$/, '');
const SECRET = process.env.STREAM_SIGNING_SECRET;
const ADMIN_TOKEN = process.env.ADMIN_TOKEN;
const TTL = Number(process.env.TICKET_TTL_SEC || 900);
const CORS = (process.env.CORS_ORIGINS || '')
  .split(',')
  .map((s) => s.trim())
  .filter(Boolean);

if (!BOT_TOKEN || !SECRET) {
  console.error('BOT_TOKEN and STREAM_SIGNING_SECRET required');
  process.exit(1);
}

function corsHeaders(req) {
  const origin = req.headers.origin || '';
  const allow = CORS.includes(origin) ? origin : CORS[0] || '*';
  return {
    'Access-Control-Allow-Origin': allow,
    'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type,Authorization',
    Vary: 'Origin',
  };
}

function sendJson(res, req, status, body) {
  const data = JSON.stringify(body);
  res.writeHead(status, {
    ...corsHeaders(req),
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(data),
  });
  res.end(data);
}

async function readBody(req) {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  if (!chunks.length) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } catch {
    return {};
  }
}

async function botApi(method, params = {}) {
  const url = `${LOCAL_BOT_API}/bot${BOT_TOKEN}/${method}`;
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    const desc = data.description || res.statusText;
    const err = new Error(`Bot API ${method}: ${desc}`);
    err.status = 502;
    throw err;
  }
  return data.result;
}

async function localApiHealthy() {
  try {
    const url = `${LOCAL_BOT_API}/bot${BOT_TOKEN}/getMe`;
    const res = await fetch(url, { signal: AbortSignal.timeout(5000) });
    const data = await res.json();
    return Boolean(data.ok);
  } catch {
    return false;
  }
}

function publicBase(req) {
  const proto = req.headers['x-forwarded-proto'] || 'http';
  const host = req.headers['x-forwarded-host'] || req.headers.host;
  return `${proto}://${host}`;
}

async function handleTicket(req, res) {
  const body = await readBody(req);
  const id = String(body.id || '').trim();
  if (!id) return sendJson(res, req, 400, { error: 'id_required' });
  const entry = getEntry(id);
  if (!entry) return sendJson(res, req, 404, { error: 'not_found' });
  const exp = Math.floor(Date.now() / 1000) + TTL;
  const sig = signPlay(SECRET, id, String(exp));
  const playUrl = `${publicBase(req)}/v1/play/${encodeURIComponent(id)}?exp=${exp}&sig=${sig}`;
  return sendJson(res, req, 200, { playUrl, expiresAt: exp, id, title: entry.title });
}

async function handleRegister(req, res) {
  const auth = req.headers.authorization || '';
  const token = auth.startsWith('Bearer ') ? auth.slice(7) : '';
  if (!ADMIN_TOKEN || token !== ADMIN_TOKEN) {
    return sendJson(res, req, 401, { error: 'unauthorized' });
  }
  const body = await readBody(req);
  const id = String(body.id || '').trim();
  const fileId = String(body.fileId || '').trim();
  if (!id || !fileId) return sendJson(res, req, 400, { error: 'id_and_fileId_required' });
  const entry = upsertEntry({
    id,
    chatId: body.chatId ?? Number(process.env.STORAGE_CHAT_ID),
    messageId: body.messageId ?? null,
    fileId,
    fileUniqueId: body.fileUniqueId || null,
    size: body.size ?? null,
    mime: body.mime || 'video/mp4',
    title: body.title || id,
    duration: body.duration ?? null,
  });
  return sendJson(res, req, 200, { ok: true, entry: { ...entry, fileId: '[set]' } });
}

async function handlePlay(req, res, id, query) {
  const exp = query.get('exp');
  const sig = query.get('sig');
  if (!verifyPlay(SECRET, id, exp, sig)) {
    return sendJson(res, req, 403, { error: 'forbidden' });
  }
  const entry = getEntry(id);
  if (!entry?.fileId && !entry?.localPath) {
    return sendJson(res, req, 404, { error: 'not_found' });
  }

  const containerRoot = '/var/lib/telegram-bot-api';
  const hostRoot = process.env.BOT_API_DATA_DIR || join(__dirname, '..', 'bot-api-data');
  let localPath = entry.localPath || null;

  if (!localPath) {
    let file;
    try {
      file = await botApi('getFile', { file_id: entry.fileId });
    } catch (e) {
      console.error(e.message);
      return sendJson(res, req, 502, { error: 'getFile_failed', detail: e.message });
    }
    const filePath = file.file_path;
    if (!filePath) return sendJson(res, req, 502, { error: 'no_file_path' });
    localPath = filePath.startsWith(containerRoot)
      ? join(hostRoot, filePath.slice(containerRoot.length).replace(/^\//, ''))
      : filePath;
  }

  serveFileRange(req, res, localPath, entry.mime || 'video/mp4', corsHeaders(req));
}

const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url || '/', `http://${req.headers.host}`);
    if (req.method === 'OPTIONS') {
      res.writeHead(204, corsHeaders(req));
      res.end();
      return;
    }

    if (req.method === 'GET' && url.pathname === '/health') {
      const localOk = await localApiHealthy();
      return sendJson(res, req, localOk ? 200 : 503, {
        ok: localOk,
        titles: listEntries().map((e) => e.id),
      });
    }

    if (req.method === 'POST' && url.pathname === '/v1/ticket') {
      return await handleTicket(req, res);
    }

    if (req.method === 'POST' && url.pathname === '/v1/admin/register') {
      return await handleRegister(req, res);
    }

    const play = url.pathname.match(/^\/v1\/play\/([^/]+)$/);
    if (req.method === 'GET' && play) {
      return await handlePlay(req, res, decodeURIComponent(play[1]), url.searchParams);
    }

    sendJson(res, req, 404, { error: 'not_found' });
  } catch (e) {
    console.error(e);
    sendJson(res, req, 500, { error: 'internal' });
  }
});

server.listen(PORT, '0.0.0.0', () => {
  console.log(`tezkino stream proxy on :${PORT}`);
  console.log(`Local Bot API → ${LOCAL_BOT_API}`);
});
