# Tezkino Stream Proxy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve one telegram-stored film to Tezkino via Local Bot API + signed Range proxy on PC.

**Architecture:** Docker Local Bot API + Node proxy on PC; CF Tunnel `stream.bugvector.uz`; frontend ticket → `<video>`.

**Tech Stack:** Node (http), Docker `aiogram/telegram-bot-api` or `telegrammessenger/telegram-bot-api`, cloudflared, Vite frontend.

## Global Constraints

- Storage chat_id `-1003925522438`
- Signed HMAC play URLs, TTL 10–15 min
- MP4 + HTTP Range only
- Secrets never committed
- Bot file_id must belong to @BugVectorBot (re-copy if user-forwarded)

---

### Task 1: Index forwarded film (bot-owned file_id)

**Files:**
- Create: `stream-proxy/data/index.json`
- Create: `stream-proxy/.env` (gitignored)

- [ ] Read channel messages via user account
- [ ] Ensure bot has a usable `file_id` (copyMessage / re-send as bot if needed)
- [ ] Write index entry with tezkino id

### Task 2: Local Bot API + Range proxy

**Files:**
- Create: `stream-proxy/docker-compose.yml`
- Create: `stream-proxy/package.json`
- Create: `stream-proxy/src/server.js`
- Create: `stream-proxy/src/sign.js`
- Create: `stream-proxy/src/indexStore.js`

- [ ] Compose Local Bot API
- [ ] Implement `/health`, `/v1/ticket`, `/v1/play/:id`, `/v1/admin/register`
- [ ] Smoke: ticket + Range 206 locally

### Task 3: Tunnel + frontend

**Files:**
- Modify: `src/streamAdapter.js`
- Modify: `src/views/watch.js` (if needed)
- Modify: `public/movies.json` (telegram source flag)
- Create: `stream-proxy/cloudflared` config snippet in README

- [ ] Point tunnel to proxy port
- [ ] Wire ticket → video src
- [ ] Deploy or local e2e play
