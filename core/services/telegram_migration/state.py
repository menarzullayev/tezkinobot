"""Persist per-film migration progress (JSONL, resume-safe)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any


class JobStatus(str, Enum):
    PENDING = "pending"
    DOWNLOADING = "downloading"
    UPLOADING = "uploading"
    REGISTERING = "registering"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class QualityResult:
    quality: str
    url: str = ""
    local_path: str = ""
    file_size: int = 0
    message_id: int | None = None
    error: str | None = None


@dataclass
class JobRecord:
    tezkino_id: str
    status: JobStatus = JobStatus.PENDING
    title: str = ""
    numeric_id: int | None = None
    direct_code: str | None = None
    qualities: dict[str, QualityResult] = field(default_factory=dict)
    error: str | None = None
    attempts: int = 0
    updated_at: str = ""

    def touch(self, *, status: JobStatus | None = None, error: str | None = None) -> None:
        if status is not None:
            self.status = status
            if status == JobStatus.DONE:
                self.error = None
        if error is not None:
            self.error = error
        self.updated_at = datetime.now(UTC).isoformat()


def _record_to_dict(rec: JobRecord) -> dict[str, Any]:
    data = asdict(rec)
    data["status"] = rec.status.value
    qmap = {}
    for q, qr in rec.qualities.items():
        qmap[q] = asdict(qr)
    data["qualities"] = qmap
    return data


def _record_from_dict(data: dict[str, Any]) -> JobRecord:
    status = JobStatus(data.get("status", JobStatus.PENDING.value))
    qualities: dict[str, QualityResult] = {}
    raw_q = data.get("qualities") or {}
    if isinstance(raw_q, dict):
        for q, payload in raw_q.items():
            if isinstance(payload, dict):
                p = dict(payload)
                p.pop("quality", None)
                qualities[str(q)] = QualityResult(quality=str(q), **p)
    return JobRecord(
        tezkino_id=str(data["tezkino_id"]),
        status=status,
        title=str(data.get("title") or ""),
        numeric_id=data.get("numeric_id"),
        direct_code=data.get("direct_code"),
        qualities=qualities,
        error=data.get("error"),
        attempts=int(data.get("attempts") or 0),
        updated_at=str(data.get("updated_at") or ""),
    )


class StateStore:
    """JSONL store keyed by tezkino_id (last line wins on load)."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def ensure_parent(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load_all(self) -> dict[str, JobRecord]:
        if not self.path.is_file():
            return {}
        out: dict[str, JobRecord] = {}
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = _record_from_dict(json.loads(line))
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
            out[rec.tezkino_id] = rec
        return out

    def get(self, tezkino_id: str) -> JobRecord | None:
        return self.load_all().get(tezkino_id)

    def save(self, record: JobRecord) -> None:
        self.ensure_parent()
        record.touch()
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(_record_to_dict(record), ensure_ascii=False) + "\n")

    def summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for rec in self.load_all().values():
            counts[rec.status.value] = counts.get(rec.status.value, 0) + 1
        return counts
