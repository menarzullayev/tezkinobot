"""Video metadata + thumbnail for Telegram send_video (duration, cover)."""

from __future__ import annotations

import json
import logging
import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

# Telegram sendVideo thumb: JPEG only, ≤200 KB (Bot API / MTProto).
MAX_THUMB_BYTES = 200 * 1024


def normalize_jpeg_thumb(src: Path, dest: Path) -> Path | None:
    """Convert any image (webp/png/jpeg) to a Telegram-compatible JPEG thumb."""
    out = dest.with_suffix(".jpg")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.jpg")

    def _run(q: str) -> bool:
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(src),
            "-vf",
            "scale=320:-2",
            "-frames:v",
            "1",
            "-q:v",
            q,
            str(tmp),
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)  # noqa: S603
        except subprocess.CalledProcessError as exc:
            err = exc.stderr or ""
            logger.warning("jpeg thumb convert failed: %s", err[:200] if err else exc)
            return False
        return tmp.is_file() and tmp.stat().st_size > 0

    if not _run("5") and not _run("8"):
        tmp.unlink(missing_ok=True)
        return None
    if tmp.stat().st_size > MAX_THUMB_BYTES and not _run("12"):
        tmp.unlink(missing_ok=True)
        return None
    if tmp.stat().st_size > MAX_THUMB_BYTES:
        logger.warning("thumb still >200KB: %s bytes", tmp.stat().st_size)
        tmp.unlink(missing_ok=True)
        return None
    tmp.replace(out)
    if src.resolve() != out.resolve() and src.is_file():
        src.unlink(missing_ok=True)
    return out


@dataclass(frozen=True, slots=True)
class VideoMeta:
    duration: int  # seconds (Telegram UI)
    width: int
    height: int


def probe_video(path: Path) -> VideoMeta:
    """Read duration and dimensions from local MP4 via ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,duration",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(path),
    ]
    raw = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout  # noqa: S603
    data = json.loads(raw)
    streams = data.get("streams") or []
    stream = streams[0] if streams else {}
    fmt = data.get("format") or {}
    dur_raw = stream.get("duration") or fmt.get("duration") or "0"
    duration = max(1, int(float(dur_raw)))
    width = int(stream.get("width") or 0)
    height = int(stream.get("height") or 0)
    return VideoMeta(duration=duration, width=width, height=height)


def extract_thumbnail(path: Path, dest: Path, *, at_sec: float = 5.0) -> Path | None:
    """Grab one JPEG frame for Telegram video cover."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        str(max(0.0, at_sec)),
        "-i",
        str(path),
        "-vframes",
        "1",
        "-q:v",
        "2",
        "-vf",
        "scale=320:-2",
        str(dest),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)  # noqa: S603
    except subprocess.CalledProcessError as exc:
        logger.warning(
            "thumbnail extract failed %s: %s", path.name, exc.stderr[:200] if exc.stderr else exc
        )
        return None
    if not dest.is_file() or dest.stat().st_size == 0:
        return None
    return normalize_jpeg_thumb(dest, dest)


def download_poster_thumb(url: str, dest: Path, *, timeout: int = 30) -> Path | None:
    if not url or not url.startswith("http"):
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = dest.with_suffix(".raw")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "tezkino-batch-migrate/1.0"})  # noqa: S310
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            data = resp.read()
        if len(data) < 100:
            return None
        raw.write_bytes(data)
        out = normalize_jpeg_thumb(raw, dest)
        return out
    except Exception as exc:
        logger.warning("poster download failed: %s", exc)
        return None
    finally:
        raw.unlink(missing_ok=True)


def prepare_thumbnail(
    video: Path,
    dest: Path,
    *,
    poster_url: str | None = None,
    duration_sec: int = 0,
) -> Path | None:
    """Prefer catalog poster; fallback to ffmpeg frame grab."""
    if poster_url and download_poster_thumb(poster_url, dest):
        return dest
    at = 5.0
    if duration_sec > 30:
        at = min(30.0, duration_sec * 0.05)
    return extract_thumbnail(video, dest, at_sec=at)
