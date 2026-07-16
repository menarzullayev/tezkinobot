# Penpot (Tezkino design)

Self-hosted Penpot 2.16 — Figma o‘rniga bepul dizayn + MCP (`enable-mcp`).

## Holat

| Servis | URL |
|--------|-----|
| UI | http://localhost:9001 |
| Mailcatch (dev email) | http://localhost:1080 |

```bash
cd /home/nsn/Telegram/tezkinobot/penpot
docker compose ps
docker compose logs -f penpot-frontend   # yoki penpot-backend
```

Stop / start:

```bash
docker compose stop
docker compose start
# to‘liq qayta:
docker compose up -d
```

## Sizdan kerak: birinchi login (lokal register)

Cloud Figma emas — **shu PC**dagi Penpot.

1. Brauzer: **http://localhost:9001**
2. **Create account** / Sign up (email verification o‘chirilgan — oddiy email/parol yetadi)
3. Yangi file: masalan **Tezkino** (Tokens / Cinema / Library pages)

## Cursor MCP (agent → canvas)

Configured in `~/.cursor/mcp.json` → `penpot`, token in `~/.cursor/penpot-mcp.env` (`PENPOT_MCP_URL`).

1. Penpot faylini oching → **File → MCP Server → Connect**
2. Cursor: MCP reload / restart
3. Key yangilansa: `mcp.json` dagi `penpot.url` ni yangilang (Regenerate MCP key)

### Agar Cursor “No plugin instance connected” desa

Cursor↔MCP ishlaydi; brauzer plugin WebSocket to‘liq emas.

1. Boshqa Penpot tablarini **yoping** (bir token = bitta WS; `Duplicate connection` rad etiladi)
2. Menyudan **Disconnect**, keyin yana **Connect**
3. Shu tabni **fokusda** ochiq qoldiring
4. Agentga “tekshir” deb yozing

`penpot-mcp` restart: `cd tezkinobot/penpot && docker compose restart penpot-mcp`

Tokenni chatga / gitga yubormang.

## Tezkino brand (eslatma)

- bg `#0A0A0B` / `#141416`
- text `#F5F0E8`
- gold `#C9A227`
- red `#8B1E1E`
- Syne + Manrope

Spec: `../docs/superpowers/specs/2026-07-15-tezkino-dual-ui-design.md`
