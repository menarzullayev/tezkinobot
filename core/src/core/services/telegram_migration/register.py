"""Register migrated title via POST /v1/admin/register."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from core.services.telegram_migration.constants import pick_default_quality


def register_telegram_title(
    *,
    api_base: str,
    admin_token: str,
    tezkino_id: str,
    telegram_variants: dict[str, int],
    title: str | None = None,
    duration: int | None = None,
    chat_id: int | None = None,
) -> dict[str, Any]:
    default_q = pick_default_quality(telegram_variants)
    if default_q is None:
        raise ValueError("telegram_variants is empty")
    message_id = telegram_variants[default_q]
    body: dict[str, Any] = {
        "id": tezkino_id,
        "messageId": message_id,
        "telegramVariants": telegram_variants,
    }
    if title:
        body["title"] = title
    if duration is not None:
        body["duration"] = duration
    if chat_id is not None:
        body["chatId"] = chat_id
    data = json.dumps(body).encode()
    req = urllib.request.Request(  # noqa: S310
        f"{api_base.rstrip('/')}/v1/admin/register",
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {admin_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "tezkino-batch-migrate/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
            payload: dict[str, Any] = json.loads(resp.read().decode())
            return payload
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()
        raise RuntimeError(f"register failed {exc.code}: {detail}") from exc
