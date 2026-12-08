"""Download proxy MP4s via aria2."""

from __future__ import annotations

import subprocess
from pathlib import Path
from urllib.parse import quote, urlparse, urlunparse


def encode_url(url: str) -> str:
    parsed = urlparse(url)
    path = quote(parsed.path, safe="/:@!$&'()*+,;=-._~")
    return urlunparse(parsed._replace(path=path))


def download_file(url: str, dest: Path, *, connections: int = 16) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    safe_url = encode_url(url)
    cmd = [
        "aria2c",
        "-x",
        str(connections),
        "-s",
        str(connections),
        "-k",
        "1M",
        "--file-allocation=none",
        "--continue=true",
        "-d",
        str(dest.parent),
        "-o",
        dest.name,
        safe_url,
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)  # noqa: S603
    if not dest.is_file():
        raise FileNotFoundError(f"download missing: {dest}")
    return dest
