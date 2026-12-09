"""
Streaming API endpoints for media playback.
"""

import logging
import re

from collections.abc import AsyncIterator

from pyrogram.types import Photo, Thumbnail
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from slowapi import Limiter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.presentation.api.deps.auth_deps import get_current_user
from app.client_ip import client_ip_key
from app.infrastructure.database import get_db
from app.infrastructure.models import File, User
from app.infrastructure.streaming import stream_file as stream_file_generator
from app.infrastructure.telegram import get_message_from_channel, tg_client

# Logger for internal debugging (not exposed to users)
logger = logging.getLogger(__name__)

# Rate limiter for public endpoints (SEC4)
limiter = Limiter(key_func=client_ip_key)

router = APIRouter(prefix="/stream", tags=["Streaming"])


def parse_range_header(range_header: str | None, file_size: int) -> tuple[int, int]:
    """Parse HTTP Range header for video seeking support."""
    if not range_header:
        return 0, file_size - 1

    match = re.match(r"bytes=(\d+)-(\d*)", range_header)
    if not match:
        return 0, file_size - 1

    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else file_size - 1

    return start, min(end, file_size - 1)


@router.get("/{file_id}", response_model=None)
async def stream_file(
    file_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    download: int = Query(0, description="Set to 1 to force download"),
) -> Response:
    """Stream file from Telegram with range request support for seeking."""
    # Get file from database
    result = await db.execute(select(File).where(File.id == file_id, File.user_id == current_user.id))
    file = result.scalar_one_or_none()

    if not file:
        raise HTTPException(status_code=404, detail="File not found")

    file_size = file.file_size

    # Parse range header
    range_header = request.headers.get("range")
    from_bytes, until_bytes = parse_range_header(range_header, file_size)

    # Validate range
    if (until_bytes > file_size) or (from_bytes < 0) or (until_bytes < from_bytes):
        return Response(
            status_code=416,
            content="416: Range not satisfiable",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    req_length = until_bytes - from_bytes + 1

    # Get message from channel
    message = await get_message_from_channel(file.channel_message_id)
    if not message:
        raise HTTPException(status_code=404, detail="Message not found in channel")

    async def file_streamer() -> AsyncIterator[bytes]:
        """Generator that streams file chunks from Telegram MTProto."""
        async for chunk in stream_file_generator(tg_client, message, from_bytes, until_bytes):
            yield chunk

    # Determine content disposition
    mime_type = file.mime_type or "application/octet-stream"
    disposition = (
        "attachment" if download else ("inline" if ("video/" in mime_type or "audio/" in mime_type) else "attachment")
    )

    from urllib.parse import quote

    encoded_filename = quote(file.file_name)

    headers = {
        "Content-Type": mime_type,
        "Content-Range": f"bytes {from_bytes}-{until_bytes}/{file_size}",
        "Content-Length": str(req_length),
        "Content-Disposition": f"{disposition}; filename*=utf-8''{encoded_filename}",
        "Accept-Ranges": "bytes",
    }

    return StreamingResponse(
        file_streamer(),
        status_code=206 if range_header else 200,
        media_type=mime_type,
        headers=headers,
    )


@router.get("/{file_id}/thumbnail", response_model=None)
async def get_thumbnail(
    file_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Get file thumbnail."""
    # Get file from database
    result = await db.execute(select(File).where(File.id == file_id, File.user_id == current_user.id))
    file = result.scalar_one_or_none()

    if not file or not file.thumbnail_file_id:
        raise HTTPException(status_code=404, detail="Thumbnail not found")

    try:
        # Get the message and download thumbnail
        message = await get_message_from_channel(file.channel_message_id)
        if not message:
            raise HTTPException(status_code=404, detail="Message not found")

        # Extract thumbnail object
        thumbnail: Thumbnail | Photo | None = None
        if message.video and message.video.thumbs:
            thumbnail = message.video.thumbs[0]
        elif message.document and message.document.thumbs:
            thumbnail = message.document.thumbs[0]
        elif message.audio and message.audio.thumbs:
            thumbnail = message.audio.thumbs[0]
        elif message.photo:
            thumbnail = message.photo  # pyrogram Photo: file_id is its best size

        if not thumbnail:
            # Try using the file_id directly if stored (fallback)
            if file.thumbnail_file_id:
                try:
                    thumb_bytes = await tg_client.download_media(file.thumbnail_file_id, in_memory=True)
                    return Response(content=thumb_bytes.getvalue(), media_type="image/jpeg")
                except Exception:  # noqa: S110
                    pass
            raise HTTPException(status_code=404, detail="Thumbnail not found in message")

        # Download thumbnail to memory
        thumb_bytes = await tg_client.download_media(thumbnail.file_id, in_memory=True)

        return Response(content=thumb_bytes.getvalue(), media_type="image/jpeg")
    except Exception as e:
        # Log error internally, don't expose details to users
        logger.error(f"Thumbnail error for file {file_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to get thumbnail")


@router.get("/s/{public_hash}", response_model=None)
@limiter.limit("60/minute")  # Rate limit public streaming to prevent abuse
async def stream_public_file(
    public_hash: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    download: int = Query(0, description="Set to 1 to force download"),
) -> Response:
    """Stream file via public link (no auth required)."""
    # Get file by hash
    result = await db.execute(select(File).where(File.public_hash == public_hash))
    file = result.scalar_one_or_none()

    if not file:
        raise HTTPException(status_code=404, detail="File not found or link revoked")

    file_size = file.file_size

    # Parse range header
    range_header = request.headers.get("range")
    from_bytes, until_bytes = parse_range_header(range_header, file_size)

    # Validate range
    if (until_bytes > file_size) or (from_bytes < 0) or (until_bytes < from_bytes):
        return Response(
            status_code=416,
            content="416: Range not satisfiable",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    req_length = until_bytes - from_bytes + 1

    # Get message from channel
    message = await get_message_from_channel(file.channel_message_id)
    if not message:
        raise HTTPException(status_code=404, detail="Message not found in channel")

    async def file_streamer() -> AsyncIterator[bytes]:
        """Generator that streams file chunks from Telegram MTProto."""
        async for chunk in stream_file_generator(tg_client, message, from_bytes, until_bytes):
            yield chunk

    # Determine content disposition
    mime_type = file.mime_type or "application/octet-stream"
    disposition = (
        "attachment" if download else ("inline" if ("video/" in mime_type or "audio/" in mime_type) else "attachment")
    )

    from urllib.parse import quote

    encoded_filename = quote(file.file_name)

    headers = {
        "Content-Type": mime_type,
        "Content-Range": f"bytes {from_bytes}-{until_bytes}/{file_size}",
        "Content-Length": str(req_length),
        "Content-Disposition": f"{disposition}; filename*=utf-8''{encoded_filename}",
        "Accept-Ranges": "bytes",
    }

    return StreamingResponse(
        file_streamer(),
        status_code=206 if range_header else 200,
        media_type=mime_type,
        headers=headers,
    )
