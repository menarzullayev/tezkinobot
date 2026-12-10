"""
Database models for Tezkino streaming app.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from app.shared.time_utils import utcnow


class User(Base):
    """Platform account projection (H1 / ADR-004).

    Surrogate ``id`` stays the FK target for folders/files/watch_progress (non-breaking).
    Canonical identity lives in ``core.users`` (telegram_id PK); profile fields here are a mirror
    kept in sync via ``core_identity`` / ``get_or_create_user``.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    username: Mapped[str | None] = mapped_column(String(255))
    first_name: Mapped[str | None] = mapped_column(String(255))
    last_name: Mapped[str | None] = mapped_column(String(255))
    # Per-user bot UI language (ADR-019). NULL = never chosen → resolves to the default 'uz' (first contact is
    # ALWAYS uz; auto `language_code` detection is deliberately not used). New rows get the ORM-side default 'uz';
    # nullable + ORM default (NOT server_default) keeps `alembic check` clean and the add-column migration safe on
    # tables with existing rows. The `/language` settings command writes a `SUPPORTED_LOCALES` code here.
    language: Mapped[str | None] = mapped_column(String(8), default="uz")
    # `auth_version` -> platform auth/session domeniga ko'chirildi (Sprint 1.9 #3): `app/auth_session.py`.
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_active: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    # Relationships
    folders: Mapped[list[Folder]] = relationship(back_populates="user", cascade="all, delete-orphan")
    files: Mapped[list[File]] = relationship(back_populates="user", cascade="all, delete-orphan")
    watch_progress: Mapped[list[WatchProgress]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Folder(Base):
    """User-created folder for organizing files."""

    __tablename__ = "folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    # Relationships
    user: Mapped[User] = relationship(back_populates="folders")
    parent: Mapped[Folder | None] = relationship(back_populates="children", remote_side=[id])
    children: Mapped[list[Folder]] = relationship(back_populates="parent", cascade="all, delete-orphan")
    files: Mapped[list[File]] = relationship(back_populates="folder")

    # Indexes
    __table_args__ = (Index("idx_folder_user_parent", user_id, parent_id),)


class File(Base):
    """File stored in Telegram, metadata in database."""

    __tablename__ = "files"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id", ondelete="SET NULL"))

    # Telegram-specific identifiers
    file_id: Mapped[str] = mapped_column(String(255), nullable=False)
    file_unique_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    channel_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)

    # File metadata
    file_name: Mapped[str] = mapped_column(String(500), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(100))
    file_type: Mapped[str] = mapped_column(String(50), nullable=False)  # video, audio, document, image

    # Media-specific metadata
    duration: Mapped[int | None] = mapped_column(Integer)  # seconds
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    thumbnail_file_id: Mapped[str | None] = mapped_column(String(255))

    # Sharing
    public_hash: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    # Relationships
    user: Mapped[User] = relationship(back_populates="files")
    folder: Mapped[Folder | None] = relationship(back_populates="files")
    watch_progress: Mapped[list[WatchProgress]] = relationship(back_populates="file", cascade="all, delete-orphan")

    # Indexes
    __table_args__ = (
        Index("idx_file_user_folder", user_id, folder_id),
        Index("idx_file_type", file_type),
    )


class WatchProgress(Base):
    """Track video watch progress for continue watching feature."""

    __tablename__ = "watch_progress"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0)  # seconds
    duration: Mapped[int | None] = mapped_column(Integer)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    # Relationships
    user: Mapped[User] = relationship(back_populates="watch_progress")
    file: Mapped[File] = relationship(back_populates="watch_progress")

    # Unique constraint
    __table_args__ = (Index("idx_watch_user_file", user_id, file_id, unique=True),)


class LoginCode(Base):
    """Temporary login code for TV/Web auth."""

    __tablename__ = "login_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(8), unique=True, index=True, nullable=False)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # Request context of the device that ASKED for this code (ADR-022). Without it the /login confirmation
    # degrades to "Confirm? [Yes]" — the prompt people click through — and delivers little of the protection
    # it exists for. `/auth/generate-code` is unauthenticated, so this is the only signal the approver has
    # to tell their own TV apart from an attacker's browser. Nullable: rows minted before this column exists,
    # and any caller that supplies no headers, simply show "unknown".
    request_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)  # 45 = IPv6 max
    device_label: Mapped[str | None] = mapped_column(String(64), nullable=True)  # e.g. "Chrome · Windows"
    # SEC3: per-code lockout after failed verify attempts (wrong IP / abuse). TV polling of an
    # unclaimed code does NOT increment this.
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PublicTitle(Base):
    """Public cinema map: tezkino_id → Tezkino Storage channel message."""

    __tablename__ = "public_titles"

    id: Mapped[int] = mapped_column(primary_key=True)
    tezkino_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    # Per-title watch-access policy (ADR-011). Default 'free_public' → existing titles play anonymously
    # (zero behavior-change). Values are `app.modules.access_entitlement.domain.entitlement.AccessPolicy` members. server_default backfills
    # existing rows in migration 0004; NOT NULL keeps the ticket-path read total.
    access_policy: Mapped[str] = mapped_column(
        String(32), nullable=False, default="free_public", server_default=text("'free_public'")
    )
    # ADR-013 hybrid serving: which source backs this title's playback. `telegram` (default → existing rows like
    # merlin-65 stay on the proven MTProto Range path via `channel_message_id`), `proxy` (302-redirect to
    # `stream_url`, a crawled public source), `youtube_embed` (reserved for Phase 3, not wired yet). NOT NULL +
    # server_default backfills existing rows in migration 0005 so the ticket/play read stays total.
    source_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="telegram", server_default=text("'telegram'")
    )
    # Proxy source URL (crawled mp4/m3u8) for `source_type='proxy'`. Resolved server-side AFTER the ticket gate
    # (302 in /v1/play); never exposed on the public catalog DTO. NULL for telegram-sourced titles.
    stream_url: Mapped[str | None] = mapped_column(String(2048))
    # ADR-013 Faza 1b (quality selector): all crawled http(s) qualities as a JSON map
    # {"1080p": url, "720p": url, "480p": url} for source_type='proxy'; NULL for telegram titles. `stream_url`
    # above stays the DEFAULT (highest) quality for backward-compat. /v1/play picks a variant by the UNSIGNED
    # `quality` param — quality only selects among a title's OWN authorized variants, so it is not a gate
    # boundary and needs no HMAC. Migration 0008 adds it nullable (no server_default trap).
    stream_variants: Mapped[str | None] = mapped_column(Text)
    # ADR-027: per-quality storage-channel message ids for `source_type='telegram'`.
    # JSON map {"480p": 3, "720p": 4, "1080p": 5}; `channel_message_id` stays the default (720p) quality.
    telegram_variants: Mapped[str | None] = mapped_column(Text)
    # Serving suspension flag (ADR-013 Faza 2 takedown / BUSINESS.md §18.9). True = servable. A copyright `hide`
    # takedown sets this False so the film stops SERVING (`get_public_title` filters it → /v1/ticket + /v1/play
    # 404) in addition to leaving BROWSE (MediaContent.is_published=False) — hiding must never leave a title
    # directly streamable. NOT NULL, default True. Migration 0007 backfills existing rows to active via UPDATE
    # (no persisted server_default → dialect-safe, no boolean-default drift). Admin re-register does NOT reset it.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    chat_id: Mapped[int | None] = mapped_column(BigInteger)
    channel_message_id: Mapped[int | None] = mapped_column(BigInteger)
    file_id: Mapped[str | None] = mapped_column(String(512))
    file_unique_id: Mapped[str | None] = mapped_column(String(255))
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    mime_type: Mapped[str | None] = mapped_column(String(100), default="video/mp4")
    title: Mapped[str | None] = mapped_column(String(500))
    duration: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Complaint(Base):
    """User-submitted notice-and-takedown report against a catalog film (ADR-013 Faza 2 / BUSINESS.md §18.9).

    The legal safety valve for the auto-published AsilMedia proxy catalog: a user (or an anonymous visitor)
    flags a film by its PUBLIC numeric code; an admin reviews and either hides (unpublish), deletes, or
    dismisses. This row is the platform-side record of the report + the admin's disposition — the actual
    content takedown reaches into the SEPARATE core store's write layer (set_published / delete_content).

    `numeric_id` is the film's public code the user sees (indexed) — deliberately NOT a FK: the film lives in
    the separate core store (may already be gone), and submit accepts ANY numeric_id so we never leak whether a
    film exists. `reporter_ref` is a Telegram id, nullable (anonymous reports allowed). `status` is
    open|dismissed|actioned; `action_taken` is hidden|deleted (only once actioned). Naive-UTC timestamps to
    match the rest of the platform schema (DateTime without tz).
    """

    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(primary_key=True)
    numeric_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    reporter_ref: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    action_taken: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class NotificationPref(Base):
    """Per-user notification opt-in (EP-4). Default opt-in per category; users can turn categories off.
    Keyed by telegram_id (platform-layer retention concern; core stays content-only). Booleans are ORM-default
    True (fresh table → no server_default / boolean-migration trap)."""

    __tablename__ = "notification_prefs"

    user_telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    new_content: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    new_episode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    reminders: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    promos: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class ViewerAppearance(Base):
    """Per-viewer UI appearance (layout + skin), cross-device. Keyed by telegram_id like NotificationPref.
    Allowed values live in app/appearance.py (validated at the API; the column is plain text so adding a skin
    needs no migration)."""

    __tablename__ = "viewer_appearance"

    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    layout: Mapped[str] = mapped_column(String(16), nullable=False)
    skin: Mapped[str] = mapped_column(String(24), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class TitleFollow(Base):
    """A user following a specific title/series (EP-4) for targeted new-episode / availability alerts.

    `numeric_id` is the film's public code — NOT a FK (the film lives in the SEPARATE core store; ADR-004).
    Unique per (user, title)."""

    __tablename__ = "title_follows"
    __table_args__ = (UniqueConstraint("user_telegram_id", "numeric_id", name="uq_follow_user_title"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    numeric_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class NotificationLog(Base):
    """Dedup + audit of sent notifications (EP-4). `dedup_key` (e.g. 'new_content:as-18390') is unique per user,
    so the same event never double-sends and delivery is idempotent."""

    __tablename__ = "notification_log"
    __table_args__ = (UniqueConstraint("user_telegram_id", "dedup_key", name="uq_notiflog_user_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(128), nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class NotificationJob(Base):
    """Durable trigger for a notification/broadcast run (EP-4 reliability quick-win #4).

    The admin notify endpoints + the reminders cron ENQUEUE a row here (fast, crash-safe) instead of running a
    potentially large broadcast INLINE over HTTP — which has a request-timeout ceiling and is lost entirely if
    the process crashes mid-broadcast. A single in-process worker (`app.modules.notifications.infrastructure.jobs.drain_notification_jobs`,
    in `workers.DEFAULT_JOBS`) drains pending rows and executes them via `notifications.py`, whose `_deliver`
    checkpoint-commits every COMMIT_EVERY so partial progress survives a restart. A row left `running` by a crash
    is reclaimed on the next drain and retried, bounded by MAX_ATTEMPTS. Dedup is checkpoint-granular
    (COMMIT_EVERY=25): a crash can re-deliver up to COMMIT_EVERY-1 already-sent messages before the dedup log
    catches up.

    `params` is the JSON payload for the target notifications fn. `status` is pending|running|done|failed
    (indexed — the drain filters on it). No FK to users/content: kept intentionally standalone, like the rest of
    the EP-4 tables. Timestamps are naive-UTC to match the platform schema."""

    __tablename__ = "notification_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # reminders | new_content | broadcast
    params: Mapped[str] = mapped_column(Text, nullable=False, default="{}")  # JSON args for the notifications fn
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON delivery counts on success
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Transaction(Base):
    """Immutable payment ledger row (ADR-018 build step 2 / ADR-014 Hybrid). One row per provider payment event.

    Platform store (ADR-003 — core stays payment-agnostic). `user_ref` = telegram_id (platform-wide user id, same
    as promo/auth_sessions — deliberately NO cross-store FK). `content_id` = the catalog numeric_id for a PPV film
    (nullable; NULL for a premium/subscription payment) — a LOOSE numeric with no cross-store FK (the film lives in
    the SEPARATE core store, ADR-004), same idiom as PromoCode/Complaint. `scope` is film|premium; `status` is
    pending|paid|refunded. Naive-UTC timestamp like the rest of the platform schema.

    UNIQUE(provider, provider_ref) is the IDEMPOTENCY key (ADR-018 §d): a webhook replay of the same provider
    payment can never insert a second ledger row. All defaults are ORM-side (rows written via the ORM) → no
    server_default so `alembic check` sees no drift.
    """

    __tablename__ = "transactions"
    __table_args__ = (UniqueConstraint("provider", "provider_ref", name="uq_transaction_provider_ref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_ref: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)  # telegram_id (no cross-store FK)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)  # stars | payme | click
    provider_ref: Mapped[str] = mapped_column(String(255), nullable=False)  # the provider's own payment id
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)  # smallest currency unit (Stars = whole XTR)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)  # e.g. 'XTR', 'UZS'
    content_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # PPV catalog numeric_id; NULL=premium
    scope: Mapped[str] = mapped_column(String(16), nullable=False)  # film | premium
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")  # pending|paid|refunded
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EntitlementGrant(Base):
    """The single gate-read source of watch entitlement (ADR-018 build step 2). A LIVE row the paid gates read at
    ticket time (NOT a JWT flag) so clawback / expiry take effect immediately.

    Platform store (ADR-003). `user_ref` = telegram_id (indexed). `scope` ∈ {film, premium}. `content_id` = the
    catalog numeric_id for a film-scoped grant (NULL for a premium/broad grant) — a LOOSE numeric, no cross-store
    FK (the film lives in the core store). `source_transaction_id` FKs the platform-store `transactions.id`
    (provenance, an in-store FK) and is UNIQUE — one grant per transaction, which is exactly the idempotency key
    `entitlement_grants.apply_paid_transaction` keys on (INSERT-if-absent → a webhook replay never double-grants).
    `expires_at` NULL = perpetual (PPV); a dated value = a subscription/premium window. The composite index
    (user_ref, scope, content_id) serves the gate read. ORM-side defaults only → no `alembic check` drift.
    """

    __tablename__ = "entitlement_grants"
    __table_args__ = (
        # One grant per transaction — the DB-level idempotency guarantee (mirrors uq_promo_redemption_code_user).
        UniqueConstraint("source_transaction_id", name="uq_grant_source_transaction"),
        # Gate read: has_active_grant filters by (user_ref, scope, content_id).
        Index("ix_grant_user_scope_content", "user_ref", "scope", "content_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_ref: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)  # telegram_id
    scope: Mapped[str] = mapped_column(String(16), nullable=False)  # film | premium
    content_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # film numeric_id; NULL for premium
    source_transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id"), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # NULL = perpetual (PPV)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AnalyticsEvent(Base):
    """Server-side funnel event log (ADR-021 — the internal half, and the source of truth).

    Lives in the PLATFORM store, never in core: core stays measurement-agnostic for the same reason it stays
    payment-agnostic (ADR-003 D2). The external product-analytics layer is a convenience surface on top; when
    the two disagree, this table wins.

    Shape is deliberately generic (`name` + JSON `props`) rather than a column per metric: the funnel questions
    still open (§18.5 film-open UX, §18.10 exclusivity window, pricing) are not yet known in detail, and a
    schema migration per new question would guarantee the measurement never ships. `name` is a dotted event
    key (`ticket.requested`, `gate.denied`, `play.started`) so related events group with a prefix scan.

    `user_ref` is the telegram_id when a verified viewer is known and NULL for anonymous traffic — that NULL is
    itself a signal (browser vs Mini App). Storing the raw id here is fine: this is our own store. What must
    NEVER leave for the external provider is the raw id (ADR-021 privacy boundary).

    `created_at` is indexed because the retention sweep (ADR-021 requires one — SQLite must not grow unbounded)
    filters on it, and because every funnel query is time-windowed.
    """

    __tablename__ = "analytics_events"
    __table_args__ = (
        # Funnel queries are "this event, in this window" — the composite serves them in one scan.
        Index("ix_analytics_name_created", "name", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_ref: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)  # telegram_id or NULL
    content_ref: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # tezkino_id
    props: Mapped[str] = mapped_column(Text, nullable=False, default="{}")  # JSON, event-specific detail
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class GateIntent(Base):
    """The film a viewer was blocked on, so joining the channel can resume it (ADR-023 #6/#7).

    The funnel's worst moment is the gate: the viewer is inside the Mini App, taps play, is told to join a
    channel, LEAVES for Telegram — and the Mini App context is gone. Coming back means finding the film again.
    Every competitor bot observed on 2026-07-20 makes the user re-enter their code at this point; the one
    genuinely good invention in that ecosystem is carrying the requested id through the retry.

    This table is that memory, kept server-side rather than in a callback payload, because the return trip
    happens through Telegram's `chat_member` update — there is no callback to carry state in. The bot watches
    for the join and delivers the remembered film unprompted.

    One row per viewer (`telegram_id` unique): only the LAST blocked film matters — an older intent is stale
    intent, and resuming the wrong film is worse than resuming none. Rows are deleted once fulfilled and swept
    by age, so this never becomes a second analytics log; `analytics_events` already keeps the history.
    """

    __tablename__ = "gate_intents"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    content_ref: Mapped[str] = mapped_column(String(64), nullable=False)  # tezkino_id
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class GateSlot(Base):
    """A partner channel sold a place in the gate (ADR-023 #5/#10).

    ADR-023 turned the channel gate into REVENUE INVENTORY: channel, group and business owners buy a place in
    front of every viewer who wants to watch. That is how @Maxfiy_kinobot (127k users) and the rest of the
    observed market actually make money — six of the ten force channels, and the largest one's six gate
    channels are all private invite links, i.e. sold placements rather than its own audience.

    Inventory is unlimited but EXPOSURE is not: at most three are shown to any one viewer (#10). Beyond that
    the gate becomes a wall and conversion collapses for every partner at once, so the cap protects the
    product AND the thing being sold.

    `joins_count` is the billable number. ADR-023 recommends settling partners on ACTUAL joins (CPA) rather
    than a flat fee, precisely because premium viewers skip the gate — on CPA a skipped viewer simply does not
    bill, and nobody is quietly shortchanged as premium adoption grows.
    """

    __tablename__ = "gate_slots"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The channel/group Telegram id, used for the membership check. Unique: one slot per chat.
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False)  # button label the viewer sees
    invite_url: Mapped[str] = mapped_column(String(512), nullable=False)
    # Sold placements are usually PRIVATE invite links (`t.me/+...`), so the label carries the identity.
    # `true()` not `text("1")`: Postgres rejects an integer literal as a boolean DEFAULT, so a text("1")
    # server_default applies cleanly on SQLite and makes the migration unappliable in production — the same
    # class of silent SQLite-only defect as the 33-char revision id in 0008.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    # Campaign window. NULL expiry = runs until switched off; a past expiry drops it from rotation without
    # deleting the row, so its join history stays auditable for billing.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Ordering seed for rotation. Higher first; ties break on id so the sequence is stable across processes.
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    joins_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class GateSlotJoin(Base):
    """One viewer's join of one sold slot — the CPA line item, and the gate's progress marker (ADR-023 #5/#10).

    Two problems share one row.

    **Billing.** `GateSlot.joins_count` alone counts EVENTS, and Telegram sends a `chat_member` update on every
    leave/rejoin — so a single person cycling a channel could invoice a partner arbitrarily many times. CPA
    means unique people, so the unique (slot, viewer) constraint IS the invoice rule, not an optimisation.

    **Completion.** A viewer assigned three slots joins them one at a time, and each join arrives as its own
    update. Without a record of which are already done, the first join looks identical to the last — and
    resuming the film then promises something the gate will still refuse. These rows say how far along they
    are, with no extra Telegram calls.
    """

    __tablename__ = "gate_slot_joins"
    __table_args__ = (UniqueConstraint("chat_id", "telegram_id", name="uq_gate_slot_join"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class LoginWidgetReplay(Base):
    """ADR-025 / SEC14 — single-use Login Widget payload hashes (shared across workers).

    Keyed on the Telegram signature hex. Rows expire after the widget freshness window (<= 60s).
    """

    __tablename__ = "login_widget_replays"

    hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
