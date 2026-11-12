"""
HMAC signing for public cinema play URLs.

TWO payload VARIANTS (versioned by whether the ticket is bound to a viewer — ADR-018 §a):

  1. LEGACY / FREE_PUBLIC (tid is None):
        sig = HMAC-SHA256(secret, `${id}:${exp}`).hexdigest()
     Byte-identical to the external signer `stream-proxy/src/sign.js`. This branch is a TWO-WAY DOOR and
     MUST NOT change — the Node stream-proxy mints/verifies exactly this string for anonymous public titles.

  2. VIEWER-BOUND / gated + paid (tid given, CHANNEL_GATED/PREMIUM/PAY_PER_FILM):
        sig = HMAC-SHA256(secret, `${id}:${exp}:${tid}`).hexdigest()
     `tid` is the VERIFIED telegram_id (from mini-app initData) folded into the signed payload, so a signed
     URL cannot be re-verified for a different viewer and a stripped/tampered tid recomputes a different HMAC
     (fail-closed, no silent downgrade to the legacy variant).

The presence of `tid` on the /v1/play URL selects the variant. The bound tid alone does NOT prove the requester
is that viewer at PLAY time (the whole URL can be shared) — it only proves the entitled viewer MINTED the
ticket. The play-time viewer-proof (a per-viewer signed cookie whose tid must equal the URL tid) is the
remaining anti-sharing layer; see the note in `routers/public_stream.py::play_title` (ADR-018 §a gap).
"""

from __future__ import annotations

import hashlib
import hmac
import time

# Play-proof cookie (ADR-025) — the play-time half of the anti-sharing pair.
#
# A bound `tid` on the URL proves the entitled viewer MINTED the ticket; it does not prove the
# requester IS that viewer, so the URL is copyable for its whole TTL. This cookie closes that: it is
# issued httpOnly at ticket time, carries the same verified telegram_id, and /v1/play requires
# `cookie.tid == url.tid`. A copied URL travels without the cookie and is refused.
#
# Separate payload prefix so a play signature can never be replayed as a cookie or vice versa.
_PROOF_PREFIX = "pp"
PLAY_PROOF_COOKIE = "tz_pp"


def sign_play(
    secret: str,
    title_id: str,
    exp: str | int,
    tid: str | int | None = None,
    *,
    preview: bool = False,
) -> str:
    """Sign a play payload.

    - ``preview=True`` → ``id:exp:preview`` (§18.5 short ungated peek; NOT external-signer compatible).
    - ``tid=None`` → legacy ``id:exp`` (external-signer compatible, DO NOT change).
    - ``tid`` given → viewer-bound ``id:exp:tid`` (ADR-018 §a).
    """
    if preview:
        payload = f"{title_id}:{exp}:preview".encode()
    elif tid is None:
        payload = f"{title_id}:{exp}".encode()
    else:
        payload = f"{title_id}:{exp}:{tid}".encode()
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def sign_play_proof(secret: str, tid: str | int, exp: str | int) -> str:
    """Build the play-proof cookie value `tid.exp.sig` for a verified viewer (ADR-025)."""
    tid_str = str(tid).strip()
    payload = f"{_PROOF_PREFIX}:{tid_str}:{exp}".encode()
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return f"{tid_str}.{exp}.{sig}"


def verify_play_proof(secret: str, cookie_value: str | None, url_tid: str | int | None) -> bool:
    """True when the cookie is well-formed, unexpired, correctly signed AND its tid matches the URL's.

    Fail-closed on every path. The tid comparison is the point: it is what stops a copied play URL,
    which travels without the cookie, from playing for someone else.
    """
    if not cookie_value or url_tid is None:
        return False
    parts = cookie_value.split(".")
    if len(parts) != 3:
        return False
    tid_str, exp_str, sig = parts
    if not tid_str or not sig:
        return False
    if tid_str != str(url_tid).strip():
        return False
    try:
        exp_num = int(exp_str)
    except (TypeError, ValueError):
        return False
    if exp_num < int(time.time()):
        return False
    expected = sign_play_proof(secret, tid_str, str(exp_num)).rsplit(".", 1)[-1]
    try:
        a = bytes.fromhex(expected)
        b = bytes.fromhex(sig)
    except ValueError:
        return False
    if len(a) != len(b):
        return False
    return hmac.compare_digest(a, b)


def verify_play(
    secret: str,
    title_id: str,
    exp: str | None,
    sig: str | None,
    tid: str | int | None = None,
    *,
    preview: bool = False,
) -> bool:
    """Verify a play signature, fail-closed on every error path.

    Variant selection: ``preview`` → ``id:exp:preview``; else ``tid`` → bound; else legacy ``id:exp``.
    Never falls back across variants (a preview sig cannot verify as legacy or bound).
    """
    if not title_id or not exp or not sig:
        return False
    try:
        exp_num = int(exp)
    except (TypeError, ValueError):
        return False
    if exp_num * 1000 < int(time.time() * 1000):
        return False
    if preview:
        expected = sign_play(secret, title_id, str(exp_num), preview=True)
    elif tid is not None:
        # A bound ticket with an empty/blank tid is malformed → deny (never re-verify as the legacy variant).
        tid_str = str(tid).strip()
        if not tid_str:
            return False
        expected = sign_play(secret, title_id, str(exp_num), tid=tid_str)
    else:
        expected = sign_play(secret, title_id, str(exp_num))
    try:
        a = bytes.fromhex(expected)
        b = bytes.fromhex(str(sig))
    except ValueError:
        return False
    if len(a) != len(b):
        return False
    return hmac.compare_digest(a, b)
