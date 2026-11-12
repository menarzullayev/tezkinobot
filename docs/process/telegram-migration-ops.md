# Telegram storage migration — operatsion qo‘llanma

**Maqsad:** ~10.5k proxy filmlarni Tezkino Storage kanaliga ko‘chirish (`source_type=telegram`).

## Holatni ko‘rish

```bash
python3 scripts/batch_telegram_migrate.py status
sqlite3 platform/backend/data/tezkino.db \
  "SELECT source_type, COUNT(*) FROM public_titles GROUP BY source_type;"
tail -f data/migration/telegram/logs/batch-*.log
```

## Qo‘lda ishga tushirish

```bash
set -a && source platform/backend/.env && set +a
# Pilot (10 ta)
python3 scripts/batch_telegram_migrate.py --api-base http://127.0.0.1:8100 \
  run --limit 10 --resume --allow-transcode

# To‘liq batch (resume — done filmlarni o‘tkazadi)
MIGRATE_LIMIT=10571 scripts/run_telegram_migration.sh
```

## Doimiy fon (systemd)

```bash
cp deploy/vps/telegram-migration.service.example ~/.config/systemd/user/telegram-migration.service
# WorkingDirectory / ExecStart yo‘lini moslang
systemctl --user daemon-reload
systemctl --user enable telegram-migration.service   # reboot keyin avtomatik
systemctl --user start telegram-migration.service    # hozir ishga tushirish (batch yo‘q bo‘lsa)
journalctl --user -u telegram-migration.service -f
```

**Eslatma:** Batch allaqachon `nohup` da ishlayotgan bo‘lsa, `enable` yetarli — dublikat ochilmasin.

## Talablar

| Resurs        | Eslatma                                              |
| ------------- | ---------------------------------------------------- |
| API           | `http://127.0.0.1:8100` (admin register faqat local) |
| `ADMIN_TOKEN` | `platform/backend/.env`                              |
| Kurigram      | `saidakbar` session                                  |
| Disk          | Peak ~1 GB / film (ketma-ket upload → delete)        |
| Vaqt          | ~30–60 min/film · 10k ≈ 7–12 oy (24/7)               |

## Slug

Bridge id: `as-{numeric_id}` · migratsiya: `scripts/migrate_bridge_id_prefix.py`

## Definition of done

- `public_titles`: `source_type=telegram`, `telegram_variants` to‘ldirilgan
- `state.jsonl`: barcha inventory `done`
- `--verify` content codes OK
- Cinema `POST /v1/ticket` + `GET /v1/play` → 206 (free_public) yoki gate (channel_gated)
