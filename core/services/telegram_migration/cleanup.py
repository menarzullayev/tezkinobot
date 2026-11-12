"""Remove local MP4 scratch files after Telegram upload (disk-safe batch)."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)


def delete_file(path: Path) -> None:
    if not path.is_file():
        return
    try:
        size_mb = path.stat().st_size / 1_048_576
    except OSError:
        size_mb = 0.0
    path.unlink()
    logger.info("deleted local %s (%.1f MB freed)", path.name, size_mb)


def cleanup_paths(*paths: Path) -> None:
    for p in paths:
        delete_file(p)


def cleanup_work_dir(work: Path) -> None:
    if not work.is_dir():
        return
    for child in work.iterdir():
        if child.is_file():
            delete_file(child)
    try:
        work.rmdir()
        logger.info("removed work dir %s", work)
    except OSError:
        remaining = list(work.iterdir())
        if remaining:
            logger.warning("work dir not empty %s (%d items left)", work, len(remaining))


def cleanup_work_dir_tree(work: Path) -> None:
    if work.is_dir():
        shutil.rmtree(work, ignore_errors=True)
        logger.info("removed work tree %s", work)
