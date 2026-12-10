"""Notification categories, pacing constants and message texts (pure, no I/O)."""

from __future__ import annotations

from app.config import get_settings

settings = get_settings()

# The per-category default when a user has no explicit preference row → opted in.
PREF_FIELDS = ("new_content", "new_episode", "reminders", "promos")

# Delivery pacing: a small gap between sends keeps well under Telegram's ~30 msg/s bot limit; a batch commit
# every N persists dedup-log rows incrementally so a mid-batch crash only re-sends the current chunk, not all.
SEND_GAP_SECONDS = 0.05
COMMIT_EVERY = 25


def _watch_url(numeric_id: int) -> str:
    """Deep link to a title. ``/code/:numericId`` is a CINEMA route — it does not exist in the library SPA,
    so this must build on ``cinema_base_url``, never ``web_base_url`` (that one is the File Manager surface)."""
    return f"{settings.cinema_base_url.rstrip('/')}/code/{numeric_id}"


def compose_new_content(*, title: str, numeric_id: int, content_type: str) -> str:
    """The new-arrival message (Uzbek) with a deep link to the title."""
    kind = {"series": "Yangi serial", "cartoon": "Yangi multfilm"}.get(content_type, "Yangi kino")
    url = _watch_url(numeric_id)
    return f"🎬 {kind}: {title}\nEndi tomosha qilsa bo'ladi 👉 {url}"


def compose_reminder(*, title: str, numeric_id: int) -> str:
    url = _watch_url(numeric_id)
    return f'⏳ "{title}" ni tomosha qilishni tugatmadingiz. Davom eting 👉 {url}'


def compose_first_watch_upsell() -> str:
    """ADR-017 first-watch CTA (Uzbek). GENERIC on purpose — it never names the title watched (over-the-shoulder
    privacy: the DM is often visible on a shared screen). Peak-intent follow + a SOFT premium mention framed
    'tez orada' (D3 payments isn't live yet, so no purchase flow is promised). Plain text like the other
    compose_* messages (sent verbatim via `send_to`, no markup)."""
    channel = settings.entitlement_channel_url.strip()
    follow = (
        f"Kanalga a'zo bo'lib, yangi kinolarni birinchi bo'lib ko'ring 👉 {channel}"
        if channel
        else "Kanalga a'zo bo'lib, yangi kinolarni birinchi bo'lib ko'ring."
    )
    return f"Yoqdimi? 🍿\n{follow}\n\nTez orada — Premium: reklamasiz va yuqori sifat."
