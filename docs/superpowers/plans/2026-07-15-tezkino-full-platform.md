# Tezkino Full Platform — Implementation Plan (stub)

> **For agentic workers:** Follow phases in the design. Expand this stub into task-level checklists before coding each phase. Prefer superpowers:subagent-driven-development or executing-plans once a phase is detailed.

**Design (source of truth):** [`../specs/2026-07-15-tezkino-full-platform-design.md`](../specs/2026-07-15-tezkino-full-platform-design.md)  
**Status:** Approved design; this file is a phase index, not a full TDD plan yet.

**Goal:** Absorb TelePlay under Tezkino in `platform/`; dual surfaces (cinema HMAC + library/TV JWT); cut over public stream from Node Local Bot API to FastAPI MTProto.

## Global constraints

- Do not edit `.cursor/plans/tezkino_full_platform_*.plan.md` for delivery tracking — use the design + this stub.
- Preserve AsilMedia CDN path, cinema SPA ticket contract (`streamAdapter.js`), branding (Syne/Manrope, `#C9A227`), storage channel `-1003925522438`.
- Secrets never committed.
- No mass catalog Telegram ingest in early phases (Phase 6 only, selective).

## Phases

| Phase | Title | Summary |
|-------|--------|---------|
| **1** | Import + rebrand + Compose | TelePlay → `platform/`; Tezkino strings/Compose; smoke bot + library JWT stream |
| **2** | Public ticket + cutover | FastAPI `/v1/ticket` + `/v1/play` + `/health`; tunnel → `:8000`; retire Node proxy |
| **3** | Dual web | Library skin + hostname; cinema SPA contract untouched; shared CORS / deep links |
| **4** | Bot + admin | Tezkino copy, `AUTH_USERS`, helpers, public title register |
| **5** | Android | Rebrand + point to Tezkino library API (JWT `/api/stream`) |
| **6** | Catalog + ingest (later) | AsilMedia → SPA/API; selective ingest — own detailed plan/spec |

**Phase 6 spec:** [`../specs/2026-07-15-tezkino-selective-ingest.md`](../specs/2026-07-15-tezkino-selective-ingest.md)  
**Stream cutover:** [`../../platform/docs/STREAM_CUTOVER.md`](../../platform/docs/STREAM_CUTOVER.md)

See design sections **Phased delivery**, **Success criteria**, and **Out of scope** for acceptance detail.

## Next step

Ops: fill `platform/.env` secrets, Compose up, flip Cloudflare Tunnel `stream.bugvector.uz` → `:8000`, e2e `merlin-65`, then stop `stream-proxy/`. Expand Phase 6 ingest CLI only when curating titles deliberately.
