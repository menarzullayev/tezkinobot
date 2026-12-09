"""Transcode guard for >4 GB sources (POC policy: drop or re-encode 720p)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from core.services.telegram_migration.constants import MAX_TELEGRAM_BYTES


def file_size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else 0


def exceeds_telegram_limit(path: Path) -> bool:
    return file_size(path) > MAX_TELEGRAM_BYTES


def transcode_720p(src: Path, dest: Path) -> Path:
    """Re-encode to H.264 720p for Telegram upload (slow; use only when required)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src),
        "-vf",
        "scale=-2:720",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "23",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        str(dest),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)  # noqa: S603
    if not dest.is_file():
        raise FileNotFoundError(f"transcode output missing: {dest}")
    return dest
