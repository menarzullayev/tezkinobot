"""Orchestrate one-film download → upload → register."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from core.services.telegram_migration.cleanup import cleanup_paths, cleanup_work_dir
from core.services.telegram_migration.constants import (
    CANONICAL_QUALITIES,
    DEFAULT_STATE_PATH,
    DEFAULT_WORK_ROOT,
    pick_default_quality,
)
from core.services.telegram_migration.download import download_file
from core.services.telegram_migration.plan import FilmPlan, build_caption, build_plan, fetch_film
from core.services.telegram_migration.register import register_telegram_title
from core.services.telegram_migration.state import JobRecord, JobStatus, QualityResult, StateStore
from core.services.telegram_migration.transcode import exceeds_telegram_limit, transcode_720p
from core.services.telegram_migration.upload import upload_video_sync
from core.services.telegram_migration.video_meta import prepare_thumbnail, probe_video

logger = logging.getLogger(__name__)


@dataclass
class MigrationConfig:
    api_base: str
    admin_token: str = ""
    platform_db: Path = Path("platform/backend/data/tezkino.db")
    core_db: Path = Path("platform/backend/data/core.db")
    state_path: Path = Path(DEFAULT_STATE_PATH)
    work_root: Path = Path(DEFAULT_WORK_ROOT)
    storage_chat_id: int = -1003925522438
    upload_account: str = "saidakbar"
    qualities: tuple[str, ...] = CANONICAL_QUALITIES
    dry_run: bool = False
    download_only: bool = False
    upload_only: bool = False
    register_only: bool = False
    skip_done: bool = True
    sleep_sec: float = 2.0
    aria2_connections: int = 16
    allow_transcode: bool = False


def _work_dir(cfg: MigrationConfig, tezkino_id: str) -> Path:
    return cfg.work_root / tezkino_id.replace("/", "_")


def _prepare_record(store: StateStore, tezkino_id: str, plan_title: str) -> JobRecord:
    existing = store.get(tezkino_id)
    if existing and existing.status == JobStatus.DONE and existing.qualities:
        return existing
    rec = existing or JobRecord(tezkino_id=tezkino_id, title=plan_title)
    rec.title = plan_title or rec.title
    rec.attempts += 1
    return rec


def run_one(cfg: MigrationConfig, tezkino_id: str, store: StateStore | None = None) -> JobRecord:
    store = store or StateStore(cfg.state_path)
    if cfg.skip_done:
        prev = store.get(tezkino_id)
        if prev and prev.status == JobStatus.DONE:
            logger.info("skip done %s", tezkino_id)
            return prev

    if cfg.register_only:
        prev = store.get(tezkino_id)
        if prev and any(qr.message_id for qr in prev.qualities.values()):
            record = _prepare_record(store, tezkino_id, prev.title)
            record.numeric_id = prev.numeric_id
            record.direct_code = prev.direct_code
            record.qualities = prev.qualities
            plan = FilmPlan(
                tezkino_id=tezkino_id,
                numeric_id=int(prev.numeric_id or 0),
                title=prev.title,
                direct_code=str(prev.direct_code or ""),
                duration_sec=0,
                variants={q: qr.url for q, qr in prev.qualities.items() if qr.url},
            )
            qualities = tuple(
                q for q in cfg.qualities if q in prev.qualities and prev.qualities[q].message_id
            )
            if not qualities:
                qualities = tuple(q for q, qr in prev.qualities.items() if qr.message_id)
        else:
            plan = build_plan(
                tezkino_id,
                api_base=cfg.api_base,
                platform_db=cfg.platform_db,
                core_db=cfg.core_db,
            )
            record = _prepare_record(store, tezkino_id, plan.title)
            record.numeric_id = plan.numeric_id
            record.direct_code = plan.direct_code
            qualities = tuple(q for q in cfg.qualities if q in plan.variants)
    else:
        plan = build_plan(
            tezkino_id,
            api_base=cfg.api_base,
            platform_db=cfg.platform_db,
            core_db=cfg.core_db,
        )
        record = _prepare_record(store, tezkino_id, plan.title)
        record.numeric_id = plan.numeric_id
        record.direct_code = plan.direct_code
        qualities = tuple(q for q in cfg.qualities if q in plan.variants)

    record.touch(status=JobStatus.PENDING, error=None)
    if not qualities:
        record.touch(status=JobStatus.SKIPPED, error="no variants in selected qualities")
        store.save(record)
        return record

    if cfg.dry_run:
        logger.info(
            "dry-run %s · %s · qualities=%s · code=%s",
            tezkino_id,
            plan.title,
            qualities,
            plan.direct_code,
        )
        record.touch(status=JobStatus.PENDING)
        store.save(record)
        return record

    film_payload = {} if cfg.register_only else fetch_film(cfg.api_base, tezkino_id)
    work = _work_dir(cfg, tezkino_id)
    msg_ids: dict[str, int] = {}

    def _upload_one(q: str, qr: QualityResult, path: Path) -> None:
        nonlocal msg_ids
        upload_path = path
        if exceeds_telegram_limit(path):
            if not cfg.allow_transcode:
                qr.error = "file exceeds 4GB and transcode disabled"
                record.qualities[q] = qr
                return
            upload_path = work / f"{q}-720p-transcoded.mp4"
            logger.warning("transcode %s %s (>4GB)", tezkino_id, q)
            transcode_720p(path, upload_path)
            qr.file_size = upload_path.stat().st_size

        try:
            meta = probe_video(upload_path)
        except Exception as exc:
            logger.warning("ffprobe failed %s: %s", upload_path, exc)
            meta = None
        duration = meta.duration if meta else (plan.duration_sec or 0)
        thumb_path = work / f"{q}-thumb.jpg"
        thumb = prepare_thumbnail(
            upload_path,
            thumb_path,
            poster_url=film_payload.get("poster_url") if film_payload else None,
            duration_sec=duration,
        )
        caption = build_caption(
            film_payload,
            quality=q,
            file_size=qr.file_size or upload_path.stat().st_size,
            duration_sec=duration,
            core_db=cfg.core_db,
        )
        logger.info(
            "upload %s %s dur=%ss thumb=%s (%s bytes)",
            tezkino_id,
            q,
            duration,
            bool(thumb),
            thumb.stat().st_size if thumb and thumb.is_file() else 0,
        )
        result = upload_video_sync(
            upload_path,
            caption,
            storage_chat_id=cfg.storage_chat_id,
            account=cfg.upload_account,
            duration=duration,
            width=meta.width if meta else 0,
            height=meta.height if meta else 0,
            thumb=thumb,
        )
        qr.message_id = int(result["message_id"])
        qr.file_size = int(result.get("file_size") or qr.file_size)
        msg_ids[q] = qr.message_id
        record.qualities[q] = qr
        to_remove = [upload_path]
        if upload_path != path and path.is_file():
            to_remove.append(path)
        if thumb and thumb.is_file():
            to_remove.append(thumb)
        cleanup_paths(*to_remove)

    try:
        if cfg.register_only:
            for q in qualities:
                qr = record.qualities.get(q)
                if qr and qr.message_id:
                    msg_ids[q] = qr.message_id
        elif cfg.download_only:
            record.touch(status=JobStatus.DOWNLOADING)
            store.save(record)
            for q in qualities:
                qr = record.qualities.get(q) or QualityResult(quality=q, url=plan.variants[q])
                qr.url = plan.variants[q]
                dest = work / f"{q}.mp4"
                qr.local_path = str(dest)
                logger.info("download %s %s", tezkino_id, q)
                download_file(qr.url, dest, connections=cfg.aria2_connections)
                qr.file_size = dest.stat().st_size
                record.qualities[q] = qr
            store.save(record)
            record.touch(status=JobStatus.DONE)
            store.save(record)
            return record
        elif cfg.upload_only:
            record.touch(status=JobStatus.UPLOADING)
            store.save(record)
            for q in qualities:
                qr = record.qualities.get(q) or QualityResult(quality=q, url=plan.variants[q])
                dest = work / f"{q}.mp4"
                qr.local_path = str(dest)
                record.qualities[q] = qr
                if qr.message_id:
                    msg_ids[q] = qr.message_id
                    continue
                path = Path(qr.local_path)
                if not path.is_file():
                    raise FileNotFoundError(f"missing local file: {path}")
                _upload_one(q, qr, path)
            store.save(record)
        else:
            # One quality at a time: download → upload → delete (minimal disk peak).
            for q in qualities:
                qr = record.qualities.get(q) or QualityResult(quality=q, url=plan.variants[q])
                qr.url = plan.variants[q]
                dest = work / f"{q}.mp4"
                qr.local_path = str(dest)
                record.qualities[q] = qr
                if qr.message_id:
                    msg_ids[q] = qr.message_id
                    continue
                record.touch(status=JobStatus.DOWNLOADING)
                store.save(record)
                logger.info("download %s %s", tezkino_id, q)
                download_file(qr.url, dest, connections=cfg.aria2_connections)
                qr.file_size = dest.stat().st_size
                record.touch(status=JobStatus.UPLOADING)
                store.save(record)
                _upload_one(q, qr, dest)
                store.save(record)

        if cfg.upload_only and not cfg.register_only:
            record.touch(status=JobStatus.DONE if msg_ids else JobStatus.FAILED)
            store.save(record)
            return record

        if not cfg.admin_token:
            raise RuntimeError("ADMIN_TOKEN required for register phase")

        for q in qualities:
            qr = record.qualities.get(q)
            if qr and qr.message_id:
                msg_ids[q] = qr.message_id
        if not msg_ids:
            raise RuntimeError("no telegram variants uploaded")
        default_q = pick_default_quality(msg_ids)
        if default_q is None:
            raise RuntimeError("no telegram variants uploaded")

        record.touch(status=JobStatus.REGISTERING)
        store.save(record)
        logger.info("register %s variants=%s", tezkino_id, msg_ids)
        register_telegram_title(
            api_base=cfg.api_base,
            admin_token=cfg.admin_token,
            tezkino_id=tezkino_id,
            telegram_variants=msg_ids,
            title=plan.title,
            duration=plan.duration_sec or None,
            chat_id=cfg.storage_chat_id,
        )
        record.touch(status=JobStatus.DONE, error=None)
        cleanup_work_dir(work)
    except Exception as exc:
        logger.exception("failed %s", tezkino_id)
        record.touch(status=JobStatus.FAILED, error=str(exc)[:500])
    store.save(record)
    if cfg.sleep_sec > 0:
        time.sleep(cfg.sleep_sec)
    return record


def run_batch(
    cfg: MigrationConfig,
    tezkino_ids: list[str],
    store: StateStore | None = None,
) -> list[JobRecord]:
    store = store or StateStore(cfg.state_path)
    results: list[JobRecord] = []
    for i, tid in enumerate(tezkino_ids, 1):
        logger.info("batch %d/%d · %s", i, len(tezkino_ids), tid)
        results.append(run_one(cfg, tid, store))
    return results
