"""
Public cinema HMAC endpoints (stream-proxy compatible contract).

POST /v1/ticket          → {playUrl, expiresAt, id, title}
GET  /v1/play/:id?exp&sig → MTProto Range stream
POST /v1/admin/register  → Bearer ADMIN_TOKEN register public title
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, cast

import hmac
import json
import logging
import re
import time
from urllib.parse import quote

from core.db.queries.media_queries import increment_views_by_custom_code
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field
from pydantic.config import ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure import analytics
from app.composition.access import gate_channels_for
from app.modules.access_entitlement.infrastructure import gate_intent
from app.modules.access_entitlement.domain.gate_slots import GateChannel
from app.config import get_settings
from app.infrastructure.core_store import get_core_db
from app.infrastructure.database import get_db
from app.modules.access_entitlement.domain.entitlement import (
    AccessPolicy,
    EntitlementContext,
    RequiredAction,
    ViewerIdentity,
    is_paid,
    is_viewer_bound,
    parse_access_policy,
    policy_allows_source,
)
from app.modules.identity_auth.domain.hmac_sign import (
    PLAY_PROOF_COOKIE,
    sign_play,
    sign_play_proof,
    verify_play,
    verify_play_proof,
)
from app.modules.notifications.infrastructure.jobs import enqueue_job
from app.modules.notifications.infrastructure.service import already_sent
from app.modules.access_entitlement.infrastructure.public_titles import (
    entry_to_fields,
    get_public_title,
    get_public_title_for_admin,
    list_public_title_ids,
    upsert_public_title,
)
from app.infrastructure.streaming import stream_file as stream_file_generator
from app.infrastructure.telegram import get_message_from_channel, tg_client
from app.infrastructure.telegram_variants import normalize_telegram_variants, parse_telegram_variants
from app.presentation.api.deps.viewer_resolve import resolve_verified_telegram_id

logger = logging.getLogger(__name__)
settings = get_settings()

# Stateless gate composition (ADR-011). Channel-id + membership check resolve lazily at evaluate-time.
from app.composition.access import entitlement_service

router = APIRouter(tags=["Public Cinema"])


class TicketRequest(BaseModel):
    id: str = Field(..., min_length=1)
    # Optional preferred quality label ("1080p"/"720p"/"480p"). UNSIGNED variant selector — it only picks among
    # the title's OWN authorized proxy variants (never a gate boundary), so it is not part of the HMAC payload.
    quality: str | None = None
    # §18.5 (b): short ungated preview before the channel/login gate. Paid policies refuse this flag.
    preview: bool = False


# Safe quality tokens: "480p", "1080p", plus AsilMedia server suffixes "480p-2", "1080p-3", "480p-2-2".
# Anything else is ignored so it can't be injected into a URL.
_QUALITY_RE = re.compile(r"^\d{3,4}p(?:-\d+)*$")


def _valid_quality(q: str | None) -> str | None:
    return q if q and _QUALITY_RE.match(q) else None


def _quality_num(label: str) -> int:
    m = re.match(r"(\d+)", label)
    return int(m.group(1)) if m else -1


def _pick_highest_label(labels: list[str]) -> str:
    """Highest resolution first; for ties (1080p vs 1080p-2) prefer the lexicographically last server tag."""
    return max(labels, key=lambda lab: (_quality_num(lab), lab))


def resolve_proxy_url(entry: object, requested_quality: str | None) -> str | None:
    """Pick the proxy stream URL for the requested quality from `stream_variants`, with graceful fallback:
    exact → nearest lower → highest available → the legacy single `stream_url`. Returns None if nothing usable.

    `requested_quality` is an UNSIGNED selector among this title's OWN variants (all already authorized by the
    verified ticket), so tampering only reselects a valid variant — not a security boundary.

    Known-dead proxy hosts (`dead_proxy_hosts`) are skipped so /v1/play never 302s to dead CDNs.
    """
    from app.infrastructure.dead_proxy_hosts import filter_live_stream_map, is_dead_proxy_url

    variants: dict[str, str] = {}
    raw = getattr(entry, "stream_variants", None)
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                variants = {str(k): v for k, v in parsed.items() if isinstance(v, str) and v}
        except ValueError, TypeError:
            variants = {}
    variants = filter_live_stream_map(variants)

    q = _valid_quality(requested_quality)
    if q and variants:
        if q in variants:
            return variants[q]
        target = _quality_num(q)
        lower = [v for v in variants if _quality_num(v) <= target]
        if lower:
            return variants[_pick_highest_label(lower)]
        return variants[min(variants, key=lambda lab: (_quality_num(lab), lab))]

    # No (valid) quality requested → live legacy URL, else highest live variant.
    default: str | None = getattr(entry, "stream_url", None)
    if default and not is_dead_proxy_url(default):
        return default
    if variants:
        return variants[_pick_highest_label(list(variants.keys()))]
    return None


class AdminRegisterRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(..., min_length=1)
    fileId: str | None = None
    chatId: int | None = None
    messageId: int | None = None
    fileUniqueId: str | None = None
    size: int | None = None
    mime: str | None = "video/mp4"
    title: str | None = None
    duration: int | None = None
    telegram_variants: dict[str, int] | None = Field(None, alias="telegramVariants")
    # Per-title watch-access policy (ADR-011). Omitted → do NOT change the stored policy (new rows default to
    # free_public via the column default). Provided → validated against AccessPolicy or 400 invalid_access_policy.
    access_policy: str | None = None


def parse_range_header(range_header: str | None, file_size: int) -> tuple[int, int]:
    if not range_header:
        return 0, file_size - 1
    match = re.match(r"bytes=(\d+)-(\d*)", range_header)
    if not match:
        return 0, file_size - 1
    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else file_size - 1
    return start, min(end, file_size - 1)


def public_base_url(request: Request) -> str:
    if settings.public_stream_base_url:
        return settings.public_stream_base_url.rstrip("/")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    return f"{proto}://{host}"


def require_signing_secret() -> str:
    secret = settings.stream_signing_secret
    if not secret:
        raise HTTPException(status_code=503, detail={"error": "signing_not_configured"})
    return secret


# The default only satisfies the annotation: FastAPI injects the real Response for this parameter.
_NO_RESPONSE: Response = cast(Response, None)


@router.post("/v1/ticket", response_model=None)
async def create_ticket(
    body: TicketRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    core_db: AsyncSession = Depends(get_core_db),
    x_telegram_init_data: str | None = Header(None),
    # Injected by FastAPI (it keys off the `Response` annotation, default or not). Declared LAST with a
    # default so the positional call shape stays stable — the tests drive these route coroutines directly.
    response: Response = _NO_RESPONSE,
) -> dict[str, Any]:
    secret = require_signing_secret()
    tezkino_id = body.id.strip()
    if not tezkino_id:
        raise HTTPException(status_code=400, detail={"error": "id_required"})

    entry = await get_public_title(db, tezkino_id)
    if not entry:
        raise HTTPException(status_code=404, detail={"error": "not_found"})

    # Known-dead proxy CDNs: do not mint a ticket that can only 302 to NXDOMAIN.
    if getattr(entry, "source_type", None) == "proxy":
        from app.infrastructure.dead_proxy_hosts import proxy_urls_all_dead

        if proxy_urls_all_dead(getattr(entry, "stream_url", None), getattr(entry, "stream_variants", None)):
            raise HTTPException(status_code=404, detail={"error": "not_found"})

    # ADR-011 §4 + ADR-025 SEC12: trusted viewer = Mini App initData OR browser tz_web/Bearer JWT
    # (auth_version-aware). Never a raw client-supplied id. FREE_PUBLIC ignores the viewer.
    viewer: ViewerIdentity | None = None
    tid = await resolve_verified_telegram_id(request, x_telegram_init_data, db)
    if tid is not None:
        viewer = ViewerIdentity(telegram_id=tid)

    # ADR-011 watch-boundary gate. FREE_PUBLIC (all existing titles) → allow → zero behavior-change; gated
    # policies consult the viewer above and 403 (with a required_action) until their deps land.
    policy = parse_access_policy(getattr(entry, "access_policy", None))
    if policy is None:  # unknown/misconfigured stored policy → fail closed
        logger.warning(
            "Ticket deny: unknown access_policy %r for %s", getattr(entry, "access_policy", None), tezkino_id
        )
        raise HTTPException(status_code=403, detail={"error": "forbidden", "required_action": None})

    # §18.5 (b): preview mint — skips entitlement for CHANNEL_GATED / FREE_PUBLIC only. Short TTL +
    # `id:exp:preview` HMAC; client pauses at preview_max_seconds then shows the real gate.
    if body.preview:
        if is_paid(policy):
            raise HTTPException(
                status_code=403,
                detail={"error": "forbidden", "required_action": "purchase_required"},
            )
        if getattr(entry, "source_type", "telegram") == "proxy" and is_viewer_bound(policy):
            # Preview of gated proxy titles is allowed (same stream URL, short TTL). Paid already denied.
            pass
        ttl = int(settings.preview_ticket_ttl_sec)
        exp = int(time.time()) + ttl
        sig = sign_play(secret, tezkino_id, str(exp), preview=True)
        play_url = f"{public_base_url(request)}/v1/play/{quote(tezkino_id, safe='')}?exp={exp}&sig={sig}&preview=1"
        q = _valid_quality(body.quality)
        if q:
            play_url += f"&quality={q}"
        return {
            "playUrl": play_url,
            "expiresAt": exp,
            "id": tezkino_id,
            "title": entry.title or tezkino_id,
            "preview": True,
            "previewSeconds": int(settings.preview_max_seconds),
        }

    # ADR-023 #5/#10: resolve THIS viewer's slice of the sold gate inventory (max 3, deterministic per
    # viewer). Done here, not in the gate, because the gate is deliberately DB-free — and because the same
    # list must be rendered on the deny below, so deriving it twice from one place keeps them identical.
    # The configured channel plus the viewer's sold slots (`required_gate_channels`, shared with the bot).
    gate_channels: list[GateChannel] = []
    if policy == AccessPolicy.CHANNEL_GATED:
        gate_channels = await gate_channels_for(db, viewer.telegram_id if viewer else None)

    ctx = EntitlementContext(
        content_id=tezkino_id,
        access_policy=policy,
        viewer=viewer,
        required_channels=tuple(c.chat_id for c in gate_channels),
    )
    decision = await entitlement_service.evaluate(ctx)
    if not decision.allow:
        # ADR-016: a rate-limited membership re-check (verify-spam pre-guard, fired BEFORE get_chat_member) →
        # 429 with a wait hint, distinct from a real gate deny. Still fail-closed: no ticket is issued.
        if decision.retry_after is not None:
            raise HTTPException(
                status_code=429,
                detail={"error": "rate_limited", "retry_after": decision.retry_after},
                headers={"Retry-After": str(decision.retry_after)},
            )
        action = decision.required_action.value if decision.required_action else None
        detail: dict[str, Any] = {"error": "forbidden", "required_action": action}
        # ADR-016: a JOIN_CHANNEL deny carries the public channel link so the Mini-App can render a
        # "Kanalga qo'shil" button. Additive/backward-compatible (empty string in dev when unset); the
        # membership check remains the sole server-side boundary — this is a UX hint only.
        if decision.required_action == RequiredAction.JOIN_CHANNEL:
            # `channel_url` must point at the chat that ACTUALLY blocked this viewer. The gate checks every chat in
            # `gate_channels` (the configured channel and the sold slots), so the blocker is one of them; advertising
            # a chat the gate does not check would send the viewer to join a channel that never releases the film.
            blocking = next((c for c in gate_channels if c.chat_id == decision.blocking_channel), None)
            detail["channel_url"] = blocking.url if blocking else settings.entitlement_channel_url
            # The full required set, but only when partner slots are involved: a slotless viewer's response is the
            # same as before (the configured channel alone, no `channels` key).
            if any(c.is_slot for c in gate_channels):
                detail["channels"] = [{"title": c.title, "url": c.url} for c in gate_channels]
            # ADR-023 #6/#7: remember what they were trying to watch. Joining the channel takes them OUT of
            # the Mini App, so the context they would come back to is already gone by then; the bot restores
            # it from here the moment Telegram reports the join. Best-effort — never blocks this 403.
            await gate_intent.remember(db, viewer.telegram_id if viewer else None, tezkino_id)
        # LOGIN deny: browser can recover via Login Widget (ADR-025 / SEC12). Still surface bot_url as a
        # Mini App deep-link fallback when the widget is unavailable — additive UX hint only.
        elif decision.required_action == RequiredAction.LOGIN:
            detail["bot_url"] = settings.bot_url
        # ADR-021: the deny REASON is the funnel's most valuable signal — it separates "never signed in"
        # (browser dead end) from "signed in but not a channel member" (the join step actually working).
        await analytics.record(
            db,
            analytics.EVT_GATE_DENIED,
            user_ref=viewer.telegram_id if viewer else None,
            content_ref=tezkino_id,
            required_action=action,
            reason=decision.reason,
            policy=policy.value,
        )
        raise HTTPException(status_code=403, detail=detail)

    # Best-effort watch-intent popularity signal (drives the "Top / mashhur" rail). NEVER blocks ticket issuance:
    # tezkino_id == MediaContent.custom_code (A1 bridge), so we bump views_count on the core row. Only runs with a
    # real core session (unit tests that call this coroutine directly may omit the injected dependency).
    if isinstance(core_db, AsyncSession):
        try:
            await increment_views_by_custom_code(core_db, tezkino_id)
            await core_db.commit()
        except Exception:
            await core_db.rollback()

    # ADR-017: first AUTHENTICATED watch → enqueue a one-time upsell CTA (follow + soft premium). The signal keys
    # off the VERIFIED telegram_id above, NEVER the inflatable views_count (no per-viewer dedup). The send-time
    # dedup key `first_watch_upsell:<tid>` is the structural once-per-user-forever guarantee; the already_sent
    # pre-check is just an optimization so repeat watches don't spam the queue. Best-effort like the publish hook:
    # a queue hiccup must never fail ticket issuance.
    if viewer is not None:
        try:
            key = f"first_watch_upsell:{viewer.telegram_id}"
            if not await already_sent(db, viewer.telegram_id, key):
                # NB: enqueue_job commits `db`. Safe today because only read-only queries precede it on this
                # session in create_ticket — if a write is ever added to `db` earlier, this hook would commit it.
                await enqueue_job(db, "first_watch_upsell", {"telegram_id": viewer.telegram_id})
        except Exception:
            logger.warning("first-watch upsell enqueue failed for %s", viewer.telegram_id, exc_info=True)

    # ADR-018 §a — ticket signing has TWO variants:
    #   FREE_PUBLIC → LEGACY payload `id:exp`, byte-identical to the external stream-proxy signer (two-way door,
    #                 ZERO behavior change: same TTL, no `tid` on the URL).
    #   gated/paid  → VIEWER-BOUND payload `id:exp:tid` (tid = verified telegram_id) + a shorter capped TTL, so
    #                 only the entitled viewer can MINT the ticket and a leaked URL expires fast.
    if is_viewer_bound(policy):
        # The gate above guarantees a verified viewer for any bound policy (CHANNEL_GATED denies LOGIN,
        # PREMIUM/PAY_PER_FILM deny outright without an entitled viewer), so `viewer` is non-None here.
        # Defensive fail-closed if that invariant is ever violated: NEVER mint an unbound (legacy) ticket for a
        # gated/paid title — that would silently downgrade it to a fully transferable URL.
        if viewer is None:  # pragma: no cover — unreachable while gates deny bound policies without a viewer
            logger.error(
                "Ticket deny: bound policy %s reached signing with no viewer (content_id=%s)", policy, tezkino_id
            )
            raise HTTPException(status_code=403, detail={"error": "forbidden", "required_action": None})
        ttl = min(settings.ticket_ttl_sec, settings.bound_ticket_ttl_max_sec)
        exp = int(time.time()) + ttl
        tid = viewer.telegram_id
        sig = sign_play(secret, tezkino_id, str(exp), tid=tid)
        play_url = f"{public_base_url(request)}/v1/play/{quote(tezkino_id, safe='')}?exp={exp}&sig={sig}&tid={tid}"
        # ADR-025 play-proof: the URL alone only proves this viewer MINTED the ticket. Pair it with an
        # httpOnly cookie carrying the same tid; /v1/play requires the two to match, so a copied URL — which
        # travels without the cookie — is refused. Scoped to the parent domain when configured, because the
        # SPA and the play endpoint sit on different subdomains of one registrable domain.
        if response is not None:
            response.set_cookie(
                key=PLAY_PROOF_COOKIE,
                value=sign_play_proof(secret, tid, exp),
                max_age=ttl,
                httponly=True,
                secure=True,
                samesite="lax",
                domain=settings.play_proof_cookie_domain or None,
                path="/v1/play",
            )
    else:
        exp = int(time.time()) + settings.ticket_ttl_sec
        sig = sign_play(secret, tezkino_id, str(exp))
        play_url = f"{public_base_url(request)}/v1/play/{quote(tezkino_id, safe='')}?exp={exp}&sig={sig}"
    # Preferred quality is appended UNSIGNED (variant selector only); the player may also swap it on the same
    # signed URL to change quality without a new ticket.
    q = _valid_quality(body.quality)
    if q:
        play_url += f"&quality={q}"
    # ADR-021: the allow side of the gate. Paired with gate.denied above this gives the conversion rate of the
    # single step the whole funnel turns on. `surface` distinguishes Mini App (verified viewer) from browser.
    await analytics.record(
        db,
        analytics.EVT_TICKET_ISSUED,
        user_ref=viewer.telegram_id if viewer else None,
        content_ref=tezkino_id,
        policy=policy.value,
        source=getattr(entry, "source_type", None),
        surface="miniapp" if viewer else "anonymous",
    )
    return {
        "playUrl": play_url,
        "expiresAt": exp,
        "id": tezkino_id,
        "title": entry.title or tezkino_id,
    }


# NB: deliberately NOT @limiter.limit'ed. /v1/play serves HTTP Range — one playback issues many requests and
# a seek issues many more, so a per-minute request cap throttles normal viewing long before it touches abuse.
# The anti-sharing control here is the play-proof cookie above (ADR-025); volumetric abuse belongs at the edge,
# where the request never reaches this process.
@router.get("/v1/play/{title_id}", response_model=None)
async def play_title(
    title_id: str,
    request: Request,
    exp: str | None = None,
    sig: str | None = None,
    tid: str | None = None,
    quality: str | None = None,
    preview: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> Response:
    secret = require_signing_secret()
    is_preview = preview in ("1", "true", "yes")
    # ADR-018 §a: a ticket carrying `tid` is VIEWER-BOUND → re-verify the bound variant (HMAC over id:exp:tid);
    # preview=1 → §18.5 `id:exp:preview`; else LEGACY free_public `id:exp`. Variants never cross-verify.
    if not verify_play(secret, title_id, exp, sig, tid=None if is_preview else tid, preview=is_preview):
        raise HTTPException(status_code=403, detail={"error": "forbidden"})

    # ADR-025 play-proof — the play-time half of the anti-sharing pair. A bound ticket (tid on the URL) is a
    # per-viewer credential, so require the httpOnly cookie minted alongside it and demand cookie.tid == url.tid.
    # A copied URL carries no cookie and stops here. Unbound (FREE_PUBLIC) URLs skip this entirely, so the
    # anonymous path is byte-for-byte unchanged and the external stream-proxy signer keeps working.
    # Preview tickets are deliberately unbound (short TTL) — no play-proof cookie.
    if (
        not is_preview
        and tid is not None
        and not verify_play_proof(secret, request.cookies.get(PLAY_PROOF_COOKIE), tid)
    ):
        logger.info("Play deny: missing or mismatched play-proof for %s", title_id)
        raise HTTPException(status_code=403, detail={"error": "forbidden", "required_action": "reopen"})

    # Play-proof is the anti-sharing half of ADR-018 §a / ADR-025: cookie.tid must equal URL tid.
    # Split-origin deploys need PLAY_PROOF_COOKIE_DOMAIN (parent domain); host-only cookies will not
    # reach stream.* and fail closed here — see SEC13.

    entry = await get_public_title(db, title_id)
    if not entry:
        raise HTTPException(status_code=404, detail={"error": "not_found"})

    # ADR-018 §a′ VETO (fail-closed backstop): a PAID title (PREMIUM/PAY_PER_FILM) must NEVER be served via a
    # `proxy` 302 to a raw public URL — that bypasses every ticket control. The register/policy-set boundary
    # already rejects this combination; this catches a row mis-set out of band (e.g. a future ingest path).
    # Unknown/misconfigured stored policy → deny too (consistent with the ticket-mint fail-closed).
    entry_policy = parse_access_policy(getattr(entry, "access_policy", None))
    entry_source = getattr(entry, "source_type", "telegram")
    if entry_policy is None or not policy_allows_source(entry_policy, entry_source):
        logger.error(
            "Play deny (VETO): policy=%r source=%r for %s — paid content must not use a proxy source",
            getattr(entry, "access_policy", None),
            entry_source,
            title_id,
        )
        raise HTTPException(status_code=403, detail={"error": "forbidden"})

    # ADR-013 hybrid serving: the HMAC `verify_play` gate above ALREADY authorized access (the ticket was
    # signed by tezkino_id behind the EntitlementService gate). Dispatch by source_type:
    #   - 'proxy' → 302 to the crawled public source URL. The gate is what protects access; the URL itself is a
    #     public source, so a post-verification redirect needs zero backend bandwidth. NOTE: if a source enforces
    #     hotlink protection (Referer/token/origin), this must become a full backend proxy stream instead.
    #   - 'telegram' (default) → the existing MTProto Range stream below (unchanged).
    # Anything else (unset/misconfigured source) → 404 fail-closed.
    if getattr(entry, "source_type", "telegram") == "proxy":
        # `quality` applies to PROXY sources only — the telegram MTProto Range path below is a single stored
        # stream and ignores it (fail-safe). Resolve among this title's OWN variants (exact→nearest→lowest→legacy).
        source_url = resolve_proxy_url(entry, quality)
        if not source_url:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        # Encode unsafe chars (crawled source URLs contain spaces / parens, e.g. ".../Film 2026 (host).mp4");
        # a raw space in the Location header breaks playback in many clients. `safe` keeps URL structure and
        # existing %XX intact (no double-encoding).
        safe_url = quote(source_url, safe=":/?#[]@!$&'()*+,;=~%")
        return RedirectResponse(safe_url, status_code=302)

    if entry.channel_message_id is None:
        raise HTTPException(status_code=404, detail={"error": "not_found"})

    if not getattr(tg_client, "is_connected", False):
        raise HTTPException(
            status_code=503,
            detail={"error": "telegram_unavailable"},
        )

    message = await get_message_from_channel(entry.channel_message_id)
    if not message or not (message.document or message.video or message.audio):
        raise HTTPException(status_code=404, detail={"error": "message_not_found"})

    media = message.document or message.video or message.audio
    file_size = entry.file_size or getattr(media, "file_size", None) or 0
    if not file_size:
        raise HTTPException(status_code=502, detail={"error": "unknown_size"})

    range_header = request.headers.get("range")
    from_bytes, until_bytes = parse_range_header(range_header, file_size)
    if until_bytes >= file_size or from_bytes < 0 or until_bytes < from_bytes:
        return Response(
            status_code=416,
            content="416: Range not satisfiable",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    req_length = until_bytes - from_bytes + 1
    mime_type = entry.mime_type or "video/mp4"
    encoded_name = quote(entry.title or title_id)

    async def file_streamer() -> AsyncIterator[bytes]:
        async for chunk in stream_file_generator(tg_client, message, from_bytes, until_bytes):
            yield chunk

    headers = {
        "Content-Type": mime_type,
        "Content-Range": f"bytes {from_bytes}-{until_bytes}/{file_size}",
        "Content-Length": str(req_length),
        "Content-Disposition": f"inline; filename*=utf-8''{encoded_name}",
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
    }
    return StreamingResponse(
        file_streamer(),
        status_code=206 if range_header else 200,
        media_type=mime_type,
        headers=headers,
    )


@router.post("/v1/admin/register", response_model=None)
async def admin_register(
    body: AdminRegisterRequest,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    admin_token = settings.admin_token
    token = ""
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    # constant-time compare on the admin secret (matches hmac_sign.verify_play; audit finding I).
    # `not admin_token` keeps the fail-closed behavior when ADMIN_TOKEN is unset.
    if not admin_token or not hmac.compare_digest(token.encode(), admin_token.encode()):
        raise HTTPException(status_code=401, detail={"error": "unauthorized"})

    tezkino_id = body.id.strip()
    file_id = (body.fileId or "").strip()
    if not tezkino_id or (not file_id and body.messageId is None):
        raise HTTPException(
            status_code=400,
            detail={"error": "id_and_fileId_or_messageId_required"},
        )

    raw: dict[str, Any] = {
        "chatId": body.chatId if body.chatId is not None else settings.telegram_storage_channel_id,
        "messageId": body.messageId,
        "fileId": file_id or None,
        "fileUniqueId": body.fileUniqueId,
        "size": body.size,
        "mime": body.mime or "video/mp4",
        "title": body.title or tezkino_id,
        "duration": body.duration,
    }
    if body.messageId is not None:
        raw["source_type"] = "telegram"
        raw["clear_proxy"] = True
        variants = normalize_telegram_variants(body.telegram_variants)
        if variants:
            raw["telegram_variants"] = variants
            raw["messageId"] = variants.get("720p") or body.messageId
    # access_policy (ADR-011): validate + normalize to the enum value only when the caller sends it. Omitted →
    # left out of `raw` so upsert keeps the stored value (new rows fall back to the column default free_public).
    if body.access_policy is not None:
        policy = parse_access_policy(body.access_policy)
        # Reject unknown strings AND blank ("" / whitespace): parse_access_policy coalesces ""→FREE_PUBLIC for the
        # READ path (NULL column = default), but at the WRITE boundary that would silently DOWNGRADE a gated title
        # to free_public. A caller who wants "leave unchanged" omits the field entirely (None), never sends blank.
        if policy is None or not body.access_policy.strip():
            raise HTTPException(status_code=400, detail={"error": "invalid_access_policy"})
        # ADR-018 §a′ VETO at the policy-set boundary: a PAID policy (PREMIUM/PAY_PER_FILM) may NOT be attached to
        # a `proxy`-sourced title (which would 302 to a raw public URL, bypassing the ticket). admin_register never
        # sets source_type itself (it writes telegram rows), so the concrete risk is flipping an EXISTING proxy row
        # to paid — check the stored source_type via the admin (unfiltered) lookup. New rows default to `telegram`.
        if is_paid(policy):
            existing = await get_public_title_for_admin(db, tezkino_id)
            existing_source = getattr(existing, "source_type", "telegram") if existing else "telegram"
            if not policy_allows_source(policy, existing_source):
                raise HTTPException(status_code=400, detail={"error": "policy_source_incompatible"})
        raw["access_policy"] = policy.value
    fields = entry_to_fields(tezkino_id, raw)
    row = await upsert_public_title(db, fields)
    return {
        "ok": True,
        "entry": {
            "id": row.tezkino_id,
            "sourceType": row.source_type,
            "chatId": row.chat_id,
            "messageId": row.channel_message_id,
            "telegramVariants": parse_telegram_variants(row.telegram_variants) or None,
            "fileId": "[set]" if row.file_id else None,
            "fileUniqueId": row.file_unique_id,
            "size": row.file_size,
            "mime": row.mime_type,
            "title": row.title,
            "duration": row.duration,
            "accessPolicy": row.access_policy,
        },
    }


async def public_health_payload(db: AsyncSession) -> dict[str, Any]:
    titles = await list_public_title_ids(db)
    tg_ok = bool(getattr(tg_client, "is_connected", False))
    signing_ok = bool(settings.stream_signing_secret)
    ok = signing_ok  # titles listable without Telegram; play needs tg_ok
    return {
        "ok": ok,
        "status": "healthy" if ok else "degraded",
        "telegram": tg_ok,
        "signing": signing_ok,
        "titles": titles,
    }
