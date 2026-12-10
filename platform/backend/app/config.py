"""
Configuration settings loaded from environment variables.
"""

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Telegram
    telegram_api_id: int = 0
    telegram_api_hash: str = ""
    telegram_bot_token: str = ""

    # Use string field to avoid JSON parsing issues with comma-separated env var
    telegram_helper_bot_tokens_str: str = Field("", alias="TELEGRAM_HELPER_BOT_TOKENS")

    # Authorized Users (optional - comma separated IDs)
    auth_users_str: str = Field("", alias="AUTH_USERS")

    @property
    def auth_users(self) -> list[int]:
        v = self.auth_users_str
        if not v:
            return []
        try:
            return [int(u.strip()) for u in v.split(",") if u.strip()]
        except ValueError:
            return []

    # Bot admins (comma-separated telegram_ids) — gate admin bot commands like /getme. Empty ⇒ FAIL-CLOSED
    # (no bot admins; admin commands are denied for everyone), mirroring the admin_token fail-closed API gate.
    bot_admin_ids_str: str = Field("", alias="BOT_ADMIN_IDS")

    @property
    def bot_admin_ids(self) -> list[int]:
        v = self.bot_admin_ids_str
        if not v:
            return []
        try:
            return [int(u.strip()) for u in v.split(",") if u.strip()]
        except ValueError:
            return []

    @property
    def telegram_helper_bot_tokens(self) -> list[str]:
        v = self.telegram_helper_bot_tokens_str
        if not v:
            return []
        return [t.strip() for t in v.split(",") if t.strip()]

    @property
    def all_bot_tokens(self) -> list[str]:
        tokens = []
        if self.telegram_bot_token:
            tokens.append(self.telegram_bot_token)
        tokens.extend(self.telegram_helper_bot_tokens)
        return tokens

    telegram_storage_channel_id: int = -1003925522438

    # Database
    database_url: str = "sqlite:///./data/tezkino.db"
    # Sprint 1.9 (Strangler Pattern): separate 'core store' the platform mirrors canonical
    # identity/resume into (core.db.models). Non-breaking; own DB avoids the users table-name collision.
    core_database_url: str = "sqlite:///./data/core.db"

    # Deployment environment — gates production-only safety checks
    environment: str = Field("development", alias="ENVIRONMENT")
    # Error reporting (empty = off). Secret: never printed, never logged.
    sentry_dsn: str = Field("", alias="SENTRY_DSN")
    # Ops endpoints (/health, /ready, /metrics) on 127.0.0.1 at this port. 0 = off.
    ops_port: int = Field(0, alias="OPS_PORT")
    # Healthchecks ping key (empty = no pings; the checks still run). Secret: never printed or logged.
    hc_ping_key: str = Field("", alias="HC_PING_KEY")

    # JWT
    jwt_secret: str = "change-me-in-production"  # noqa: S105
    jwt_expiry_minutes: int = 10080  # 7 days for persistent sessions
    # SEC6: refresh JWT lifetime (ledger row expires with the same window).
    refresh_token_days: int = Field(90, alias="REFRESH_TOKEN_DAYS", ge=1, le=365)
    # SEC3: after this many failed verifies on a claimed code (e.g. wrong client IP), lock the code.
    login_code_max_failures: int = Field(5, alias="LOGIN_CODE_MAX_FAILURES", ge=1, le=50)
    login_code_lockout_minutes: int = Field(15, alias="LOGIN_CODE_LOCKOUT_MINUTES", ge=1, le=1440)
    # SEC3: when the code was minted with a request_ip, only that client IP may consume it after claim.
    login_code_bind_ip: bool = Field(True, alias="LOGIN_CODE_BIND_IP")

    # Public cinema HMAC (stream-proxy compatible)
    stream_signing_secret: str = Field("", alias="STREAM_SIGNING_SECRET")
    admin_token: str = Field("", alias="ADMIN_TOKEN")
    ticket_ttl_sec: int = Field(900, alias="TICKET_TTL_SEC")
    # ADR-018 §a: viewer-bound (gated/paid) tickets are a per-viewer credential, so their freshness window is
    # CAPPED shorter than the free path (the anti-sharing lever — a leaked bound URL expires fast). The effective
    # bound-ticket TTL is min(ticket_ttl_sec, this). Default 3600 (1h ceiling from the ADR); at the default
    # ticket_ttl_sec=900 it is a no-op (900 < 3600) and only bites if TICKET_TTL_SEC is raised past 1h.
    bound_ticket_ttl_max_sec: int = Field(3600, alias="BOUND_TICKET_TTL_MAX_SEC")
    # §18.5 (b): ungated preview peek before the entitlement gate. Wall-clock TTL on the signed URL;
    # the cinema client also pauses at preview_max_seconds. Paid titles never mint preview tickets.
    preview_ticket_ttl_sec: int = Field(60, alias="PREVIEW_TICKET_TTL_SEC", ge=15, le=300)
    preview_max_seconds: int = Field(20, alias="PREVIEW_MAX_SECONDS", ge=5, le=120)
    # ADR-025 play-proof: parent domain for the httpOnly cookie issued with a viewer-bound ticket, so it
    # reaches /v1/play across subdomains (api. vs tezkino.). Leading dot optional. Empty → host-only cookie,
    # which is correct for a single-origin deploy and for tests. Never set this to a public suffix.
    play_proof_cookie_domain: str = Field("", alias="PLAY_PROOF_COOKIE_DOMAIN")
    # ADR-025 condition 2: the Login Widget freshness window, deliberately SEPARATE from
    # WEBAPP_INITDATA_MAX_AGE (86400). A widget payload is a static string the user can see and copy,
    # so it must be usable for seconds, not a day. ADR-025 hard-caps this at 60 (SEC15).
    login_widget_max_age_seconds: int = Field(60, alias="LOGIN_WIDGET_MAX_AGE_SECONDS", le=60, ge=1)
    # Browser Login Widget session lifetime. Short by design and with NO refresh token — re-auth is one
    # widget tap, whereas a long-lived browser session is the cheapest thing to share.
    web_session_expiry_minutes: int = Field(720, alias="WEB_SESSION_EXPIRY_MINUTES")
    # Parent domain for the web session cookie (same reasoning as PLAY_PROOF_COOKIE_DOMAIN).
    web_session_cookie_domain: str = Field("", alias="WEB_SESSION_COOKIE_DOMAIN")
    # SEC4: number of trusted reverse-proxy hops in front of the app. 0 = use peer address only.
    # 1 = typical single nginx/Caddy/CF tunnel; client IP = rightmost X-Forwarded-For entry.
    trusted_proxy_count: int = Field(0, alias="TRUSTED_PROXY_COUNT", ge=0)
    # Entitlement (ADR-011): CHANNEL_GATED titles require membership in this channel. 0 = unset →
    # CHANNEL_GATED fails closed (FREE_PUBLIC unaffected). Deploy config (ADR-010 §18.3).
    entitlement_channel_id: int = Field(0, alias="ENTITLEMENT_CHANNEL_ID")
    # ADR-018 step 4 (Stars adapter). These are DEV PLACEHOLDERS, NOT a business decision: the real price
    # ladder + free-limit model is a deferred PO sub-decision (ADR-018 §18.4). `start_star_purchase` takes an
    # explicit `price`; these only supply a fallback so the code is runnable without a caller-provided amount.
    # `stars_default_price_xtr` is the Stars minimum (1 XTR) on purpose — a neutral placeholder, not a chosen
    # price point. `stars_premium_duration_days` is the premium grant window used when a scope='premium' Stars
    # order is finalized (also a placeholder pending the PO subscription-term decision).
    stars_default_price_xtr: int = Field(1, alias="STARS_DEFAULT_PRICE_XTR")
    stars_premium_duration_days: int = Field(30, alias="STARS_PREMIUM_DURATION_DAYS")
    # ADR-016: public https://t.me/... link for the CHANNEL_GATED channel. Surfaced in the JOIN_CHANNEL 403 so
    # the Mini-App can render a "Kanalga qo'shil" button. May be empty in dev (frontend renders no button then);
    # it is a UX hint only — the server-side membership check stays the sole access boundary.
    entitlement_channel_url: str = Field("", alias="ENTITLEMENT_CHANNEL_URL")
    # Public https://t.me/<bot> link. Surfaced in a LOGIN 403 so the cinema SPA can offer a way OUT of the
    # dead end: a browser visitor has no Telegram `initData`, so any viewer-bound title (CHANNEL_GATED and
    # up) can never play there. Without this the gate copy says "open the Mini App" with nothing to click —
    # and since the whole catalog is CHANNEL_GATED (ADR-021 §18.15), that is every browser play attempt.
    # UX hint only; the server-side entitlement decision remains the sole boundary.
    bot_url: str = Field("", alias="BOT_URL")
    # ADR-021 measurement. `analytics_enabled` is the kill switch: if the event write ever becomes a problem
    # it can be turned off without a deploy, and the product keeps working (recording is fail-soft anyway).
    # Retention is mandatory, not optional — the store is SQLite and an unbounded event table is the one way
    # this measurement could itself cause an outage. 0 disables the sweep (kept for tests).
    analytics_enabled: bool = Field(True, alias="ANALYTICS_ENABLED")
    analytics_retention_days: int = Field(90, alias="ANALYTICS_RETENTION_DAYS")
    # Public key for the EXTERNAL product-analytics layer (SPA side). Empty → the SPA ships no tracker at all.
    # Never a secret: it is a write-only ingest key that reaches the browser regardless.
    analytics_public_key: str = Field("", alias="ANALYTICS_PUBLIC_KEY")
    analytics_host: str = Field("", alias="ANALYTICS_HOST")
    # Max accepted age of a Telegram WebApp initData `auth_date` (replay protection, ADR-011 §4). Older →
    # rejected → viewer treated as anonymous. Default 24h matches Telegram's own initData validity guidance.
    webapp_initdata_max_age_seconds: int = Field(86400, alias="WEBAPP_INITDATA_MAX_AGE")
    # Optional absolute base for playUrl (e.g. https://stream.bugvector.uz)
    public_stream_base_url: str = Field("", alias="PUBLIC_STREAM_BASE_URL")
    # Extra CORS origins (comma-separated), always merged with cinema + localhost defaults
    cors_origins_str: str = Field(
        "https://tezkino.bugvector.uz,https://library.tezkino.bugvector.uz",
        alias="CORS_ORIGINS",
    )

    # Server
    server_host: str = "0.0.0.0"  # noqa: S104
    server_port: int = 8000

    # Concurrency
    telegram_client_concurrency: int = 3

    # Web (library deep links from bot). 2nd-level subdomain (library.bugvector.uz) so Cloudflare's free
    # Universal SSL (*.bugvector.uz, one level) covers it — a 3rd-level library.tezkino.bugvector.uz has no
    # free edge cert (would need Pages custom-domain provisioning or ACM).
    web_base_url: str = "https://library.bugvector.uz"

    # Public Cinema SPA front door (the streaming web app). Matches the cinema origin already whitelisted in CORS
    # (main.py) — surfaced by the /getme config section as a WebApp-menu preset target (#23) and a live-surface
    # deep-link (#24). Config-driven so a re-host is an env change, not a code edit.
    cinema_base_url: str = Field("https://tezkino.bugvector.uz", alias="CINEMA_BASE_URL")

    # Public API base (for the /readyz live-surface deep-link, #24). Empty ⇒ the section omits the API button
    # (no fabricated URL). A deploy sets it to the API's public origin (e.g. https://api.tezkino.bugvector.uz).
    api_base_url: str = Field("", alias="API_BASE_URL")

    # Branded (premium) custom-emoji flags for the bot. When the owner has Telegram Premium, the bot renders ✅/❌
    # as branded <tg-emoji> custom emoji resolved from the prioritized base (app/presentation/bot/emoji_base.json — packs +
    # priority, editable; see docs/knowledge/bot/getme-panel.md). Default ON: plain ✅/❌ is the automatic fallback
    # for non-premium viewers / after the owner's Premium lapses, so ON is safe. Set false to force plain glyphs.
    bot_use_custom_emoji: bool = Field(True, alias="BOT_USE_CUSTOM_EMOJI")

    # Enable the /getme ledger section's Stars REFUND action (money-moving). Default OFF (fail-closed): the refund
    # mechanism ships fully built but disabled — a refund moves real Stars and is a monetization/policy decision that
    # needs PO / council sign-off (ADR-018). With this false the refund button renders greyed with a "PO approval
    # required" note; flip to true (BOT_ENABLE_REFUNDS=1) only after that sign-off. The read-only ledger view is
    # always available regardless of this flag.
    bot_enable_refunds: bool = Field(False, alias="BOT_ENABLE_REFUNDS")

    @model_validator(mode="after")
    def _require_prod_secrets(self) -> Settings:
        """SEC1: fail fast if a production deploy is running with an empty/placeholder JWT secret.

        The default `jwt_secret` is a non-empty, repo-known placeholder that "works" — a misconfigured
        prod would silently accept forged tokens for any telegram_id. Dev/test keep the default (no raise).
        """
        if self.environment == "production" and (not self.jwt_secret or self.jwt_secret == "change-me-in-production"):  # noqa: S105
            raise ValueError("JWT_SECRET must be a strong, non-default secret when ENVIRONMENT=production")
        return self

    @model_validator(mode="after")
    def _require_play_proof_domain_on_split_origin(self) -> Settings:
        """SEC13: split-origin play (PUBLIC_STREAM_BASE_URL on another host) needs a parent-domain cookie.

        Without PLAY_PROOF_COOKIE_DOMAIN, host-only `tz_pp` never reaches stream.* → bound play 403
        (fail-closed) or operators disable proof. Fail fast in production when the public stream base
        URL is set (implies a dedicated stream host in our deploys).
        """
        if self.environment != "production":
            return self
        base = (self.public_stream_base_url or "").strip()
        if not base:
            return self
        if not (self.play_proof_cookie_domain or "").strip():
            raise ValueError(
                "PLAY_PROOF_COOKIE_DOMAIN must be set (e.g. .bugvector.uz) when "
                "ENVIRONMENT=production and PUBLIC_STREAM_BASE_URL is configured (SEC13)"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
