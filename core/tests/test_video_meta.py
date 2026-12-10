"""Video thumbnail and metadata helpers: ffmpeg/ffprobe and poster download are faked (no binaries, no network)."""

from __future__ import annotations

import json
import subprocess
import urllib.request
from pathlib import Path
from types import TracebackType
from typing import Any

import pytest

from core.services.telegram_migration import video_meta
from core.services.telegram_migration.video_meta import (
    MAX_THUMB_BYTES,
    VideoMeta,
    download_poster_thumb,
    extract_thumbnail,
    normalize_jpeg_thumb,
    prepare_thumbnail,
    probe_video,
)

SUBPROCESS_RUN = "core.services.telegram_migration.video_meta.subprocess.run"


class _Run:
    """Stand-in for subprocess.run: writes `sizes` (bytes per call) to the output path, or fails when None."""

    def __init__(self, sizes: list[int | None]) -> None:
        self.sizes = list(sizes)
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        size = self.sizes.pop(0)
        if size is None:
            raise subprocess.CalledProcessError(1, cmd, stderr="boom")
        Path(cmd[-1]).write_bytes(b"x" * size)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")


def _quality(cmd: list[str]) -> str:
    return cmd[cmd.index("-q:v") + 1]


def _completed(stdout: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")


def test_normalize_jpeg_thumb_converts_at_first_quality(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _Run([1000])
    monkeypatch.setattr(SUBPROCESS_RUN, run)
    src = tmp_path / "poster.png"
    src.write_bytes(b"png")
    out = normalize_jpeg_thumb(src, tmp_path / "thumb")
    assert out == tmp_path / "thumb.jpg" and out.is_file()
    assert _quality(run.calls[0]) == "5"
    assert not src.exists()  # the source is replaced by the converted thumb


def test_normalize_jpeg_thumb_retries_with_lower_quality(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _Run([None, 1000])  # first quality fails, second works
    monkeypatch.setattr(SUBPROCESS_RUN, run)
    out = normalize_jpeg_thumb(tmp_path / "a.webp", tmp_path / "t.jpg")
    assert out is not None
    assert [_quality(c) for c in run.calls] == ["5", "8"]


def test_normalize_jpeg_thumb_gives_up_when_both_conversions_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(SUBPROCESS_RUN, _Run([None, None]))
    assert normalize_jpeg_thumb(tmp_path / "a.png", tmp_path / "t") is None
    assert not (tmp_path / "t.tmp.jpg").exists()


def test_normalize_jpeg_thumb_recompresses_oversized_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _Run([MAX_THUMB_BYTES + 1, 1000])  # too big at q5, small enough at q12
    monkeypatch.setattr(SUBPROCESS_RUN, run)
    out = normalize_jpeg_thumb(tmp_path / "a.png", tmp_path / "t")
    assert out is not None and out.stat().st_size == 1000
    assert _quality(run.calls[-1]) == "12"


def test_normalize_jpeg_thumb_rejects_when_still_oversized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(SUBPROCESS_RUN, _Run([MAX_THUMB_BYTES + 1, MAX_THUMB_BYTES + 1]))
    assert normalize_jpeg_thumb(tmp_path / "a.png", tmp_path / "t") is None


def test_normalize_jpeg_thumb_rejects_when_recompression_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(SUBPROCESS_RUN, _Run([MAX_THUMB_BYTES + 1, None]))
    assert normalize_jpeg_thumb(tmp_path / "a.png", tmp_path / "t") is None


def test_probe_video_reads_stream_then_format_duration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = {"streams": [{"width": 1280, "height": 720, "duration": "12.7"}], "format": {}}
    monkeypatch.setattr(SUBPROCESS_RUN, lambda cmd, **_: _completed(json.dumps(payload)))
    assert probe_video(tmp_path / "v.mp4") == VideoMeta(duration=12, width=1280, height=720)


def test_probe_video_falls_back_to_format_duration_and_minimum_one_second(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = {"streams": [], "format": {"duration": "0.2"}}
    monkeypatch.setattr(SUBPROCESS_RUN, lambda cmd, **_: _completed(json.dumps(payload)))
    assert probe_video(tmp_path / "v.mp4") == VideoMeta(duration=1, width=0, height=0)


def test_extract_thumbnail_seeks_and_normalizes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _Run([500, 1000])  # frame grab, then normalize_jpeg_thumb converts it
    monkeypatch.setattr(SUBPROCESS_RUN, run)
    out = extract_thumbnail(tmp_path / "v.mp4", tmp_path / "frame.jpg", at_sec=-3.0)
    assert out is not None
    assert run.calls[0][run.calls[0].index("-ss") + 1] == "0.0"  # negative seek clamps to 0


def test_extract_thumbnail_returns_none_on_ffmpeg_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(SUBPROCESS_RUN, _Run([None]))
    assert extract_thumbnail(tmp_path / "v.mp4", tmp_path / "frame.jpg") is None


def test_extract_thumbnail_returns_none_for_empty_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(SUBPROCESS_RUN, _Run([0]))
    assert extract_thumbnail(tmp_path / "v.mp4", tmp_path / "frame.jpg") is None


class _Response:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self) -> bytes:
        return self._data

    def __enter__(self) -> _Response:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None


def test_download_poster_thumb_rejects_non_http_urls(tmp_path: Path) -> None:
    assert download_poster_thumb("", tmp_path / "p") is None
    assert download_poster_thumb("ftp://x/y.jpg", tmp_path / "p") is None


def test_download_poster_thumb_rejects_tiny_bodies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: _Response(b"short"))
    assert download_poster_thumb("https://img.example/p.jpg", tmp_path / "p") is None
    assert not (tmp_path / "p.raw").exists()


def test_download_poster_thumb_converts_the_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: _Response(b"y" * 500))
    monkeypatch.setattr(SUBPROCESS_RUN, _Run([800]))
    out = download_poster_thumb("https://img.example/p.jpg", tmp_path / "p")
    assert out == tmp_path / "p.jpg"
    assert not (tmp_path / "p.raw").exists()


def test_download_poster_thumb_swallows_network_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _fail(*_args: Any, **_kwargs: Any) -> _Response:
        raise OSError("unreachable")

    monkeypatch.setattr(urllib.request, "urlopen", _fail)
    assert download_poster_thumb("https://img.example/p.jpg", tmp_path / "p") is None


@pytest.mark.parametrize(("duration", "expected_at"), [(10, 5.0), (100, 5.0), (1000, 30.0)])
def test_prepare_thumbnail_seek_point_follows_duration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, duration: int, expected_at: float
) -> None:
    seen: list[float] = []

    def _grab(video: Path, dest: Path, *, at_sec: float) -> Path:
        seen.append(at_sec)
        return dest

    monkeypatch.setattr(video_meta, "extract_thumbnail", _grab)
    prepare_thumbnail(tmp_path / "v.mp4", tmp_path / "t", duration_sec=duration)
    assert seen == [expected_at]


def test_prepare_thumbnail_prefers_the_catalog_poster(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "poster.jpg"

    def _no_frame(*_args: Any, **_kwargs: Any) -> Path:
        pytest.fail("frame grab not expected")

    monkeypatch.setattr(video_meta, "download_poster_thumb", lambda url, d: d)
    monkeypatch.setattr(video_meta, "extract_thumbnail", _no_frame)
    result = prepare_thumbnail(tmp_path / "v.mp4", dest, poster_url="https://img.example/p.jpg")
    assert result == dest


def test_prepare_thumbnail_falls_back_to_a_frame_when_poster_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "frame.jpg"
    seen: list[float] = []

    def _grab(video: Path, d: Path, *, at_sec: float) -> Path:
        seen.append(at_sec)
        return d

    monkeypatch.setattr(video_meta, "download_poster_thumb", lambda url, d: None)
    monkeypatch.setattr(video_meta, "extract_thumbnail", _grab)
    assert prepare_thumbnail(tmp_path / "v.mp4", dest, poster_url="https://x") == dest
    assert seen == [5.0]
