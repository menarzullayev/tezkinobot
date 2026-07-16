"""
HMAC signing for public cinema play URLs.

Contract matches stream-proxy/src/sign.js:
  sig = HMAC-SHA256(secret, `${id}:${exp}`).hexdigest()
"""

from __future__ import annotations

import hashlib
import hmac
import time


def sign_play(secret: str, title_id: str, exp: str | int) -> str:
    payload = f"{title_id}:{exp}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def verify_play(secret: str, title_id: str, exp: str | None, sig: str | None) -> bool:
    if not title_id or not exp or not sig:
        return False
    try:
        exp_num = int(exp)
    except (TypeError, ValueError):
        return False
    if exp_num * 1000 < int(time.time() * 1000):
        return False
    expected = sign_play(secret, title_id, str(exp_num))
    try:
        a = bytes.fromhex(expected)
        b = bytes.fromhex(str(sig))
    except ValueError:
        return False
    if len(a) != len(b):
        return False
    return hmac.compare_digest(a, b)
