# Changelog

Notable changes to Tezkino. Format: [Keep a Changelog](https://keepachangelog.com/) · Versioning:
[SemVer](https://semver.org/). A `vMAJOR.MINOR.PATCH` tag triggers `.github/workflows/release.yml` —
GHCR image publish + an auto-generated GitHub Release (from commits since the previous tag) + gated deploy.

## [Unreleased]
### Added
- **Catalog + Search** module (public, ADR-006/007/009) — browse / search / random / by-code / detail over `core`.
- **Admin Panel** module (ADR-008) — content management; constant-time `ADMIN_TOKEN` RBAC (fail-closed).
- **Background Workers** (expired login-code sweeper); **Observability** — `/livez`, `/readyz` (both stores),
  request-id access logging, Prometheus `/metrics`.
- **Cinema** frontend (`platform/cinema`, parchment design) over the public catalog; catalog API client in `web`.
- **CI**: `docker-build`+boot smoke + `cinema-build` jobs. **CD**: `release.yml` (GHCR publish + gated SSH deploy);
  `docs/DEPLOYMENT.md` runbook; `scripts/seed_catalog.py` demo seeder.
- **BUSINESS.md** — business architecture (funnel, monetization, promo codes, access policy, analytics, PO decisions).
- Platform **alembic** migration governance (dual store) + Postgres/SQLite round-trip; core dialect-aware baseline.

### Fixed
- **HIGH** — backend image never booted (missing `core` in image + import-time crash); now builds/boots/serves (verified).
- **HIGH** — enum stored as member name vs. lowercase value (Postgres ORM insert failure); FTS→substring search parity.
- Security — SEC1 (prod JWT-secret fail-fast), SEC2 (missing-`ver` fail-safe), SEC3 (8-char login codes),
  SEC7 (code sweeper + rate-limit + collision-retry); admin mass-assignment allowlist + DTO `extra=forbid`.
- Audit — folder-delete recursive reparent (C), `file_count` consistency (D), search dev/prod parity (F), tv N+1 (H),
  `get_db_url()` crash + password-mask (A), `get_random` dialect guard (B), rating `nulls_last` (E).

### Changed
- Catalog read is **public** (ADR-009, public cinema surface); search is **substring ILIKE** (ADR-007, supersedes FTS).
- `datetime.utcnow()` → naive-UTC helper; Pydantic `class Config` → `SettingsConfigDict`.

_History note: this line reflects the `feature/core-boundary-analysis` work; cut the first tag (`v0.1.0`) to release it._
