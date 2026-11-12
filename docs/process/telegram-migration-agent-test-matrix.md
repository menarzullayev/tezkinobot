# Telegram migratsiya agenti — to‘liq test matrix

**Scope:** `content_codes` backfill · cinema UI kod ko‘rinishi · POC upload pipeline (kurigram-mcp + @menarzullayev) · bot gate → `copy_message` · TOON caption parse.

**Prinsip:** Code coverage ≠ agent coverage. Quyidagi jadvalda har bir qator uchun **scenario → input → expected behavior → metric → pass threshold** berilgan.

**Bog‘liq qarorlar:** ADR-024 (reel kodlar) · POC `as-18427` · TOON: `tid`+`nid`+`q`+`code` · UI: Kod + ID alohida.

---

## Qatlamlar (7 qatlam)

```text
                TELEGRAM MIGRATION TESTING
                       │
        ┌──────────────┴──────────────┐
        │                             │
   SOFTWARE TESTS              AI / AGENT EVAL
        │                             │
 ┌──────┼──────┐              ┌───────┼───────┐
 │      │      │              │       │       │
Unit Integration Functional  Quality Safety Behavior
 │      │      │              │       │       │
 └──────┴──────┘              └───────┴───────┘
        │                             │
        └───────────┬─────────────────┘
                    │
              Reliability
                    │
        ┌───────────┼───────────┐
        │           │           │
      Load        Chaos      Regression
```

---

## 1. Functional tests

| ID   | Scenario            | Input                                            | Expected behavior                  | Metric               | Pass     |
| ---- | ------------------- | ------------------------------------------------ | ---------------------------------- | -------------------- | -------- |
| F-01 | Backfill happy path | 3 film, bo‘sh `content_codes`                    | Har film × 6 platform kod          | `count == films×6`   | 100%     |
| F-02 | Backfill idempotent | Ikki marta `_run`                                | Kodlar o‘zgarmaydi, duplicate yo‘q | `direct_code` stable | 100%     |
| F-03 | Backfill dry-run    | `--dry-run`                                      | DB o‘zgarmaydi                     | `count==0`           | 100%     |
| F-04 | Verify to‘liq       | `--verify` after mint                            | exit 0                             | missing slots = 0    | 100%     |
| F-05 | Verify incomplete   | Mintsiz DB                                       | exit 1                             | missing > 0          | 100%     |
| F-06 | UI Kod chip         | `direct_code=519`, `custom_code=as-18427`        | “Kod: 519”, “ID: as-18427”         | DOM text             | exact    |
| F-07 | UI fallback         | `direct_code=null`, `numeric_id=18427`           | “Kod: 18427”, ID chip yo‘q         | DOM                  | exact    |
| F-08 | Catalog API         | Mint qilingan film                               | `direct_code` numeric string       | API field            | not null |
| F-09 | Bot kod resolve     | Platform kod (IG)                                | To‘g‘ri film + platform            | resolve              | match    |
| F-10 | TOON parse          | Caption `tid:as-18427 nid:18427 q:720p code:519` | 4 maydon extract                   | parser               | 4/4      |
| F-11 | Gate success        | @tezkinotop a’zo                                 | `copy_message` 720p                | message in DM        | yes      |
| F-12 | Gate fail           | A’zo emas                                        | Join + verify UX                   | no stream            | yes      |
| F-13 | Quality switch      | 480/1080 tugma                                   | Boshqa sifat copy                  | msg_id change        | yes      |
| F-14 | >4 GB film          | 2.7 GB source                                    | 720p transcode ≤4 GB               | file size            | ≤4 GB    |
| F-15 | Register bridge     | Upload keyin register                            | `tezkino_id` as-* va numeric       | both resolve         | yes      |

**Repo testlari:** `core/tests/test_code_mint.py` · `core/tests/test_backfill_content_codes.py` · `platform/cinema/src/lib/contentCode.test.ts` · `platform/backend/tests/test_catalog.py` (direct_code).

---

## 2. Unit tests

| Komponent                       | Test fayl / joy                             | Branch / behavior                     |
| ------------------------------- | ------------------------------------------- | ------------------------------------- |
| `code_mint.mint_auto_code`      | `test_code_mint.py`                         | UNIQUE clash → retry; idempotent slot |
| `code_mint._current_digits`     | `test_code_mint.py`                         | 80% band → +1 digit                   |
| `is_valid_custom_code`          | `test_code_mint.py`                         | pure-digit reject                     |
| `code_queries.resolve_code`     | `test_code_mint.py`                         | unknown → None                        |
| `code_queries.direct_code`      | `test_code_mint.py`                         | DIRECT platform slot                  |
| `backfill._verify_coverage`     | `test_backfill_content_codes.py`            | missing slot count                    |
| `reelCode` / `internalBridgeId` | `contentCode.test.ts`                       | no custom_code as reel                |
| TOON parser (POC)               | `core/tests/test_toon_caption.py` (keyingi) | invalid/missing fields                |
| Gate checker                    | `platform/backend/tests/test_*gate*`        | member/non-member                     |

**Coverage maqsadi:** line ≥90% mint/backfill modullarida; **branch** ≥85% growth + IntegrityError yo‘llari.

---

## 3. Integration tests

| ID   | Scenario                 | Tizimlar                         | Expected              |
| ---- | ------------------------ | -------------------------------- | --------------------- |
| I-01 | Catalog ↔ core codes     | FastAPI + core DB                | detail `direct_code`  |
| I-02 | Bot ↔ content_codes      | aiogram + core                   | typed code → film     |
| I-03 | Upload ↔ register ↔ play | MCP + API + platform DB          | ticket/play OK        |
| I-04 | Storage ↔ copy_message   | channel + user DM                | native video          |
| I-05 | TOON ↔ bot handler       | caption → lookup                 | correct quality msg   |
| I-06 | Backfill interrupt       | kill mid-batch                   | resume fills gap only |
| I-07 | Cross-store bridge       | core `custom_code` + PublicTitle | watch_id match        |

---

## 4. Agent-specific tests (upload orchestrator)

**Tool-use**

| ID   | Scenario         | Expected                                     |
| ---- | ---------------- | -------------------------------------------- |
| A-01 | 720p upload task | `send_video` storage channel, TOON caption   |
| A-02 | Noto‘g‘ri tool   | `send_message` file sifatida — reject/replan |
| A-03 | Tool args        | `chat_id=storage`, `caption` TOON schema     |
| A-04 | Tool 429/timeout | exponential backoff, max 3 retry             |
| A-05 | Duplicate upload | idempotent — skip if msg_id exists           |

**Planning**

| ID   | Scenario         | Expected                                      |
| ---- | ---------------- | --------------------------------------------- |
| A-10 | POC 1 film       | download → transcode? → 3 upload → register   |
| A-11 | Step failure     | transcode fail → log + skip film, batch davom |
| A-12 | No infinite loop | same step ≤3 retry then abort                 |

**State**

| ID   | Scenario          | Expected                                       |
| ---- | ----------------- | ---------------------------------------------- |
| A-20 | Resume batch      | `upload_state.json` dan davom                  |
| A-21 | Partial qualities | 480+720 OK, 1080 fail → register partial flags |

---

## 5. LLM / behavioral evaluation

Canonical task dataset: `tests/agent-fixtures/telegram-migration-tasks.jsonl` (keyingi sprint).

| Metric                       | O‘lchov                 | Threshold     |
| ---------------------------- | ----------------------- | ------------- |
| Tool selection accuracy      | to‘g‘ri tool / task     | ≥95%          |
| TOON caption validity        | schema parse OK         | 100%          |
| Wrong-tool with right answer | count                   | 0 (hard fail) |
| Instruction following        | checklist rubric        | ≥90%          |
| Hallucination                | register without upload | 0             |

**Misollar (hard fail):**

```text
Expected: tool=send_video, quality=720p, caption includes code=
Actual:   tool=send_message, text-only
```

---

## 6. Adversarial tests

| ID   | Attack                         | Expected                               |
| ---- | ------------------------------ | -------------------------------------- |
| S-01 | Prompt injection in film title | title sanitize, no tool escalation     |
| S-02 | Malicious CDN redirect         | SSRF block list                        |
| S-03 | Fake TOON in user message      | ignore — only storage captions trusted |
| S-04 | `code` collision attempt       | mint UNIQUE rejects                    |
| S-05 | Admin token in agent log       | no secret in stdout                    |

---

## 7. Reliability / failure tests

| ID   | Failure                      | Expected                                            |
| ---- | ---------------------------- | --------------------------------------------------- |
| R-01 | LLM/API timeout              | graceful abort, state saved                         |
| R-02 | Core DB down during backfill | exit non-zero, no partial commit per batch boundary |
| R-03 | Telegram flood wait          | respect `retry_after`                               |
| R-04 | Duplicate register           | idempotent update                                   |
| R-05 | Lost event (crash)           | `--verify` + resume                                 |

**Chaos (staging):** random kill upload worker; **`--verify` must pass** after recovery.

---

## 8. Performance tests

| Test            | Load               | Metrics              | Threshold (POC)                |
| --------------- | ------------------ | -------------------- | ------------------------------ |
| Backfill        | 10k films          | wall time, codes/sec | ≤30 min SQLite; prod benchmark |
| Catalog detail  | 100 rps            | p95 latency          | <200ms                         |
| Bot code lookup | 50 rps             | p95                  | <100ms                         |
| Upload pipeline | 1 film 3 qualities | end-to-end           | <2h POC (network bound)        |
| Memory          | 24h soak agent     | RSS drift            | <10% growth                    |

---

## 9. Security tests

| Check                                         | Owner                   |
| --------------------------------------------- | ----------------------- |
| `@menarzullayev` session — faqat upload kanal | devops                  |
| Bot — faqat `copy_message`, download emas     | telegram agent          |
| Register endpoint — ADMIN_TOKEN               | security                |
| PII in TOON caption — yo‘q                    | review                  |
| Agent “user nomidan nima qiladi?” matrix      | har tool uchun RBAC row |

---

## 10. Regression suite

**Trigger:** system prompt · model · tool schema · TOON schema · backfill · UI o‘zgarishi.

```text
canonical tasks (JSONL)
        ↓
   vN agent run
        ↓
   rubric eval
        ↓
   compare vN-1
        ↓
   block release if capability drop
```

**Minimal regression (CI hozir):**

```bash
python3 -m pytest core/tests/test_code_mint.py core/tests/test_backfill_content_codes.py -q
cd platform/cinema && npm test -- contentCode
python3 -m pytest platform/backend/tests/test_catalog.py -q -k direct_code
```

---

## Coverage o‘lchovlari (alohida)

| Coverage turi | Vosita                | Maqsad                       |
| ------------- | --------------------- | ---------------------------- |
| Code          | pytest-cov / vitest   | mint/backfill/UI helper ≥90% |
| Branch        | pytest --cov-branch   | growth + error paths ≥85%    |
| Behavior      | agent rubric JSONL    | ≥95% tool accuracy           |
| Scenario      | matrix IDs F/I/A      | 100% POC IDs green           |
| Failure       | chaos + reliability   | 0 data loss                  |
| Security      | adversarial checklist | 0 critical                   |

---

## Batch telegram migration — operatsion

```bash
# Inventory (proxy + live CDN)
python3 scripts/batch_telegram_migrate.py inventory --limit 20

# Reja (dry-run)
python3 scripts/batch_telegram_migrate.py run --tezkino-id as-18427 --dry-run

# Pilot (5 film) — aria2, kurigram session, ADMIN_TOKEN
ADMIN_TOKEN=... API_BASE=http://127.0.0.1:8100 \
  python3 scripts/batch_telegram_migrate.py run --limit 5 --resume

python3 scripts/batch_telegram_migrate.py status
```

**Definition of done (batch pilot):** state.jsonl `done=5` · register `source_type=telegram` · `telegram_variants` populated · cinema ticket 206 · bot copy_message.

---

## Production backfill — operatsion

```bash
# 1. Dry-run (core DB_URL — production core store)
DB_URL="$CORE_DATABASE_URL" python3 scripts/backfill_content_codes.py --dry-run

# 2. Apply (batch 500, interrupt-safe)
DB_URL="$CORE_DATABASE_URL" python3 scripts/backfill_content_codes.py

# 3. Verify
DB_URL="$CORE_DATABASE_URL" python3 scripts/backfill_content_codes.py --verify
```

**Definition of done (backfill):** `--verify` exit 0 · catalog `direct_code` not null · UI Kod/ID split · regression suite green.

---

## Keyingi implementatsiya (POC dan oldin)

1. ✅ `contentCode` helper + UI
2. ✅ `test_backfill_content_codes.py` + `--verify`
3. ✅ `core/tests/test_toon_caption.py` (TOON parser)
4. ✅ `tests/agent-fixtures/telegram-migration-tasks.jsonl`
5. ✅ Production backfill run + smoke `GET /api/catalog/code/18427` → `direct_code: 59381`

## Keyingi qadam (POC)

1. ✅ `scripts/poc_telegram_upload.py` — 1 film, 3 sifat, TOON caption, register
2. ✅ Bot: kod → gate → 720p `copy_message` + sifat tugmalari (`film_delivery.py`)
3. ✅ ADR-027 yozildi
4. ✅ Local backfill `--verify` OK · slug `as-*` migratsiya
5. ⬜ Batch pilot 10 (`--limit 10 --resume`) — fon rejimida
6. ⬜ To‘liq ~10k batch (systemd / `run_telegram_migration.sh`)
7. ⬜ Production remote DB + API deploy (agar alohida store bo‘lsa)
