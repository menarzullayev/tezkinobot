"""Upload local MP4 to Tezkino Storage via Pyrogram session."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Any


def _kurigram_path() -> Path:
    return Path(os.environ.get("KURIGRAM_MCP_PATH", "/home/nsn/.claude/tools/kurigram-mcp"))


async def upload_video(
    path: Path,
    caption: str,
    *,
    storage_chat_id: int,
    account: str,
    html: bool = True,
    width: int = 0,
    height: int = 0,
    duration: int = 0,
    thumb: Path | None = None,
) -> dict[str, Any]:
    import logging

    logging.getLogger("pyrogram").setLevel(logging.WARNING)
    kurigram = _kurigram_path()
    if str(kurigram) not in sys.path:
        sys.path.insert(0, str(kurigram))
    from accounts import get as get_account
    from pyrogram import Client
    from pyrogram.enums import ParseMode

    acc = get_account(account)
    app = Client(
        name="batch_migrate_upload",
        api_id=acc["api_id"],
        api_hash=acc["api_hash"],
        session_string=acc["session"],
        in_memory=True,
    )
    kw: dict[str, Any] = {
        "chat_id": storage_chat_id,
        "video": str(path),
        "caption": caption,
        "supports_streaming": True,
    }
    if width:
        kw["width"] = width
    if height:
        kw["height"] = height
    if duration > 0:
        kw["duration"] = duration
    if thumb and thumb.is_file():
        kw["thumb"] = str(thumb)
    if html:
        kw["parse_mode"] = ParseMode.HTML
    async with app:
        msg = await app.send_video(**kw)
        video = msg.video
        return {
            "message_id": msg.id,
            "file_id": video.file_id if video else None,
            "file_size": video.file_size if video else path.stat().st_size,
        }


def upload_video_sync(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return asyncio.run(upload_video(*args, **kwargs))
