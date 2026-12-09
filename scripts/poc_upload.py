#!/usr/bin/env python3
"""Upload or edit storage-channel video captions (kurigram @menarzullayev session)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

KURIGRAM = Path("/home/nsn/.claude/tools/kurigram-mcp")
sys.path.insert(0, str(KURIGRAM))
sys.path.insert(0, f"{str(KURIGRAM)}/core/src")

from accounts import get as get_account  # noqa: E402
from pyrogram import Client  # noqa: E402
from pyrogram.enums import ParseMode  # noqa: E402

STORAGE_CHAT = -1003925522438


async def upload(
    path: str, caption: str, width: int, height: int, duration: int, *, html: bool
) -> dict:
    acc = get_account("saidakbar")
    app = Client(
        name="poc_upload",
        api_id=acc["api_id"],
        api_hash=acc["api_hash"],
        session_string=acc["session"],
        in_memory=True,
    )
    kw: dict = {
        "chat_id": STORAGE_CHAT,
        "video": path,
        "caption": caption,
        "width": width,
        "height": height,
        "duration": duration,
        "supports_streaming": True,
    }
    if html:
        kw["parse_mode"] = ParseMode.HTML
    async with app:
        msg = await app.send_video(**kw)
        return {
            "message_id": msg.id,
            "file_id": msg.video.file_id if msg.video else None,
            "file_size": msg.video.file_size if msg.video else None,
            "caption": msg.caption,
        }


async def edit_caption(message_id: int, caption: str, *, html: bool) -> dict:
    acc = get_account("saidakbar")
    app = Client(
        name="poc_upload",
        api_id=acc["api_id"],
        api_hash=acc["api_hash"],
        session_string=acc["session"],
        in_memory=True,
    )
    kw: dict = {"chat_id": STORAGE_CHAT, "message_id": message_id, "caption": caption}
    if html:
        kw["parse_mode"] = ParseMode.HTML
    async with app:
        msg = await app.edit_message_caption(**kw)
        return {"message_id": msg.id, "caption": msg.caption}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--edit", type=int, metavar="MSG_ID", help="edit caption on existing message"
    )
    parser.add_argument(
        "--html", action="store_true", help="caption is HTML (storage rich format)"
    )
    parser.add_argument(
        "path_or_caption", nargs="?", help="video path (upload) or caption file/text"
    )
    parser.add_argument("caption", nargs="?", help="caption string or @file path")
    parser.add_argument("width", nargs="?", type=int)
    parser.add_argument("height", nargs="?", type=int)
    parser.add_argument("duration", nargs="?", type=int)
    args = parser.parse_args()

    def _read_caption(raw: str) -> str:
        if raw.startswith("@"):
            return Path(raw[1:]).read_text(encoding="utf-8")
        return raw

    if args.edit is not None:
        if not args.path_or_caption:
            parser.error("caption required for --edit")
        cap = _read_caption(args.path_or_caption)
        result = asyncio.run(edit_caption(args.edit, cap, html=args.html))
        print(json.dumps(result, ensure_ascii=False))
        return

    if not args.path_or_caption or not args.caption:
        print(
            "usage: poc_upload.py [--html] <video> <caption|@file> [w h dur]",
            file=sys.stderr,
        )
        raise SystemExit(2)
    cap = _read_caption(args.caption)
    result = asyncio.run(
        upload(
            args.path_or_caption,
            cap,
            args.width or 0,
            args.height or 0,
            args.duration or 0,
            html=args.html,
        )
    )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
