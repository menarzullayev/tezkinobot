"""TOON captions for Telegram storage channel posts (ADR-024 migration).

Token-Oriented Object Notation: space-separated ``key:value`` tokens. Values with whitespace
are double-quoted (``title:"O'rgimchak odam: Yangi kun"``).

v:1 required keys (PO 2026-08-25):
  tid, nid, cid, q, code, title, ct, y, genre, lang, dur, size, v, ts
  + platform codes: code_ig, code_tt, code_yt, code_tg, code_fb (code = direct)
  + optional serial: season, ep, ep_title

v:2 optional keys (PO 2026-08-25):
  dir, rating, pub, src, likes, dislikes, country, msg_id
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any, Literal

_VALID_QUALITY = frozenset({"480p", "720p", "1080p"})
_SCHEMA_VERSION = 2

# token: bare word OR quoted string
_TOKEN_RE = re.compile(
    r'([a-z_]+):("(?:\\.|[^"\\])*"|[^\s]+)',
    re.ASCII,
)

_KNOWN_KEYS = frozenset(
    {
        "tid",
        "nid",
        "cid",
        "q",
        "code",
        "code_ig",
        "code_tt",
        "code_yt",
        "code_tg",
        "code_fb",
        "title",
        "ct",
        "y",
        "genre",
        "lang",
        "dur",
        "size",
        "v",
        "ts",
        "season",
        "ep",
        "ep_title",
        "dir",
        "rating",
        "pub",
        "src",
        "likes",
        "dislikes",
        "country",
        "msg_id",
    }
)

_REQUIRED_V1 = frozenset(
    {
        "tid",
        "nid",
        "cid",
        "q",
        "code",
        "title",
        "ct",
        "y",
        "genre",
        "lang",
        "dur",
        "size",
        "v",
        "ts",
    }
)

_LANG_LABEL = {
    "uz": "O'zbekcha",
    "uzbek": "O'zbekcha",
    "ru": "Ruscha",
    "russian": "Ruscha",
}


@dataclass(frozen=True, slots=True)
class ToonCaption:
    tid: str
    nid: int
    q: str
    code: str
    cid: int
    title: str
    ct: str
    y: int
    genre: str
    lang: str
    dur: int
    size: int
    v: int
    ts: int
    code_ig: str | None = None
    code_tt: str | None = None
    code_yt: str | None = None
    code_tg: str | None = None
    code_fb: str | None = None
    season: int | None = None
    ep: int | None = None
    ep_title: str | None = None
    # v:2 optional (TOON + human helpers)
    dir: str | None = None
    rating: float | None = None
    pub: str | None = None
    src: str | None = None
    likes: int | None = None
    dislikes: int | None = None
    country: str | None = None
    msg_id: int | None = None
    duration_text: str | None = None
    cast: str | None = None


class ToonParseError(ValueError):
    """Caption could not be parsed into a valid ToonCaption."""


def _escape_quoted(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _needs_quotes(value: str) -> bool:
    return any(ch in value for ch in ' ":')


def format_token(key: str, value: str | int) -> str:
    text = str(value)
    if _needs_quotes(text):
        return f'{key}:"{_escape_quoted(text)}"'
    return f"{key}:{text}"


def _decode_value(raw: str) -> str:
    if raw.startswith('"') and raw.endswith('"'):
        inner = raw[1:-1]
        return inner.replace('\\"', '"').replace("\\\\", "\\")
    return raw


def _build_toon_tokens(
    *,
    tid: str,
    nid: int,
    cid: int,
    q: str,
    code: str,
    title: str,
    ct: str,
    y: int,
    genre: str,
    lang: str,
    dur: int,
    size: int,
    ts: int | None,
    v: int,
    code_ig: str | None = None,
    code_tt: str | None = None,
    code_yt: str | None = None,
    code_tg: str | None = None,
    code_fb: str | None = None,
    season: int | None = None,
    ep: int | None = None,
    ep_title: str | None = None,
    dir: str | None = None,
    rating: float | None = None,
    pub: str | None = None,
    src: str | None = None,
    likes: int | None = None,
    dislikes: int | None = None,
    country: str | None = None,
    msg_id: int | None = None,
) -> list[str]:
    q_s = q.strip().lower()
    if not tid.strip():
        raise ValueError("tid is required")
    if not code.strip():
        raise ValueError("code is required")
    if q_s not in _VALID_QUALITY:
        raise ValueError(f"invalid quality: {q!r}")
    if nid <= 0 or cid <= 0:
        raise ValueError("nid and cid must be positive")
    if dur < 0 or size < 0:
        raise ValueError("dur and size must be non-negative")

    tokens = [
        format_token("tid", tid.strip()),
        format_token("nid", nid),
        format_token("cid", cid),
        format_token("q", q_s),
        format_token("code", code.strip()),
    ]
    for key, val in (
        ("code_ig", code_ig),
        ("code_tt", code_tt),
        ("code_yt", code_yt),
        ("code_tg", code_tg),
        ("code_fb", code_fb),
    ):
        if val:
            tokens.append(format_token(key, val.strip()))

    tokens.extend(
        [
            format_token("title", title.strip()),
            format_token("ct", ct.strip()),
            format_token("y", y),
            format_token("genre", genre.strip()),
            format_token("lang", lang.strip()),
            format_token("dur", dur),
            format_token("size", size),
            format_token("v", v),
            format_token("ts", ts if ts is not None else int(time.time())),
        ]
    )
    if season is not None:
        tokens.append(format_token("season", season))
    if ep is not None:
        tokens.append(format_token("ep", ep))
    if ep_title:
        tokens.append(format_token("ep_title", ep_title.strip()))
    if v >= 2:
        for key, val in (
            ("dir", dir),
            ("pub", pub),
            ("src", src),
            ("country", country),
        ):
            if val:
                tokens.append(format_token(key, val.strip()))
        if rating is not None:
            tokens.append(format_token("rating", f"{rating:.1f}".rstrip("0").rstrip(".")))
        if likes is not None:
            tokens.append(format_token("likes", likes))
        if dislikes is not None:
            tokens.append(format_token("dislikes", dislikes))
        if msg_id is not None:
            tokens.append(format_token("msg_id", msg_id))
    return tokens


def format_toon_block(
    *,
    tid: str,
    nid: int,
    cid: int,
    q: str,
    code: str,
    title: str,
    ct: str,
    y: int,
    genre: str,
    lang: str,
    dur: int,
    size: int,
    ts: int | None = None,
    v: int = _SCHEMA_VERSION,
    code_ig: str | None = None,
    code_tt: str | None = None,
    code_yt: str | None = None,
    code_tg: str | None = None,
    code_fb: str | None = None,
    season: int | None = None,
    ep: int | None = None,
    ep_title: str | None = None,
    dir: str | None = None,
    rating: float | None = None,
    pub: str | None = None,
    src: str | None = None,
    likes: int | None = None,
    dislikes: int | None = None,
    country: str | None = None,
    msg_id: int | None = None,
    layout: Literal["inline", "stack"] = "inline",
) -> str:
    """Machine-readable TOON block. ``stack`` = one token per line."""
    tokens = _build_toon_tokens(
        tid=tid,
        nid=nid,
        cid=cid,
        q=q,
        code=code,
        title=title,
        ct=ct,
        y=y,
        genre=genre,
        lang=lang,
        dur=dur,
        size=size,
        ts=ts,
        v=v,
        code_ig=code_ig,
        code_tt=code_tt,
        code_yt=code_yt,
        code_tg=code_tg,
        code_fb=code_fb,
        season=season,
        ep=ep,
        ep_title=ep_title,
        dir=dir,
        rating=rating,
        pub=pub,
        src=src,
        likes=likes,
        dislikes=dislikes,
        country=country,
        msg_id=msg_id,
    )
    return "\n".join(tokens) if layout == "stack" else " ".join(tokens)


def format_toon_caption(*, tid: str, nid: int, q: str, code: str, **kwargs: Any) -> str:
    """Backward-compatible alias — requires v:1 fields via kwargs or defaults."""
    defaults = {
        "cid": kwargs.get("cid", nid),
        "title": kwargs.get("title", tid),
        "ct": kwargs.get("ct", "movie"),
        "y": kwargs.get("y", 0),
        "genre": kwargs.get("genre", ""),
        "lang": kwargs.get("lang", "uz"),
        "dur": kwargs.get("dur", 0),
        "size": kwargs.get("size", 0),
    }
    merged = {**defaults, **kwargs}
    return format_toon_block(tid=tid, nid=nid, q=q, code=code, **merged)


def _lang_label(lang: str) -> str:
    return _LANG_LABEL.get(lang.lower(), lang)


def _human_storage_lines(meta: ToonCaption) -> list[str]:
    lines = [
        f"🎬 <b>{_html_escape(meta.title)}</b>",
        "",
        str(meta.y),
        _html_escape(meta.genre),
        _html_escape(_lang_label(meta.lang)),
        meta.q,
    ]
    if meta.duration_text:
        lines.append(_html_escape(meta.duration_text))
    if meta.rating is not None:
        lines.append(f"⭐ {meta.rating:.1f}")
    lines.append("")
    if meta.dir:
        lines.append(f"Rejissyor: {_html_escape(meta.dir)}")
    if meta.cast:
        lines.append(f"Aktyorlar: {_html_escape(meta.cast)}")
    if meta.dir or meta.cast:
        lines.append("")
    lines.extend(
        [
            f"Kod: {meta.code}",
            f"ID: {_html_escape(meta.tid)}",
            "Tezkino",
        ]
    )
    return lines


def _toon_kwargs(meta: ToonCaption) -> dict[str, Any]:
    return {
        "tid": meta.tid,
        "nid": meta.nid,
        "cid": meta.cid,
        "q": meta.q,
        "code": meta.code,
        "title": meta.title,
        "ct": meta.ct,
        "y": meta.y,
        "genre": meta.genre,
        "lang": meta.lang,
        "dur": meta.dur,
        "size": meta.size,
        "v": meta.v,
        "ts": meta.ts,
        "code_ig": meta.code_ig,
        "code_tt": meta.code_tt,
        "code_yt": meta.code_yt,
        "code_tg": meta.code_tg,
        "code_fb": meta.code_fb,
        "season": meta.season,
        "ep": meta.ep,
        "ep_title": meta.ep_title,
        "dir": meta.dir,
        "rating": meta.rating,
        "pub": meta.pub,
        "src": meta.src,
        "likes": meta.likes,
        "dislikes": meta.dislikes,
        "country": meta.country,
        "msg_id": meta.msg_id,
    }


def format_storage_caption(
    meta: ToonCaption | dict[str, Any],
    *,
    toon_block: str | None = None,
) -> str:
    """Rich human header + monospace TOON block (HTML parse_mode for Telegram)."""
    if isinstance(meta, dict):
        block = toon_block or format_toon_block(**meta, layout="stack")
        title = str(meta["title"])
        y = int(meta["y"])
        genre = str(meta["genre"])
        lang = str(meta["lang"])
        q = str(meta["q"])
        code = str(meta["code"])
        tid = str(meta["tid"])
        human_lines = [
            f"🎬 <b>{_html_escape(title)}</b>",
            "",
            str(y),
            _html_escape(genre),
            _html_escape(_lang_label(lang)),
            q,
            "",
            f"Kod: {code}",
            f"ID: {_html_escape(tid)}",
            "Tezkino",
        ]
    else:
        block = toon_block or format_toon_block(**_toon_kwargs(meta), layout="stack")
        human_lines = _human_storage_lines(meta)

    return "\n".join(human_lines) + f"\n\n<pre>{_html_escape(block)}</pre>"


def _html_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def extract_toon_block(text: str) -> str:
    """Pull TOON tokens from full caption (pre/code block or inline)."""
    if not text:
        return ""
    pre = re.search(r"<pre>(.*?)</pre>", text, re.DOTALL | re.IGNORECASE)
    if pre:
        return pre.group(1).strip()
    fence = re.search(r"```(?:toon)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return text.strip()


def _parse_tokens(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for match in _TOKEN_RE.finditer(text):
        key, raw = match.group(1), match.group(2)
        if key in _KNOWN_KEYS and key not in found:
            found[key] = _decode_value(raw)
    return found


def parse_toon_caption(text: str) -> ToonCaption:
    """Parse TOON from full storage caption or bare token line."""
    if not text or not text.strip():
        raise ToonParseError("empty caption")

    found = _parse_tokens(extract_toon_block(text))
    version = int(found.get("v", "0"))
    required = _REQUIRED_V1 if version >= 1 else frozenset({"tid", "nid", "q", "code"})
    missing = required - found.keys()
    if missing:
        raise ToonParseError(f"missing keys: {', '.join(sorted(missing))}")

    q = found["q"].lower()
    if q not in _VALID_QUALITY:
        raise ToonParseError(f"invalid quality: {found['q']!r}")

    def _int_field(name: str, *, positive: bool = False) -> int:
        try:
            val = int(found[name])
        except (KeyError, ValueError) as exc:
            raise ToonParseError(f"{name} must be an integer") from exc
        if positive and val <= 0:
            raise ToonParseError(f"{name} must be positive")
        return val

    tid = found["tid"].strip()
    code = found["code"].strip()
    if not tid:
        raise ToonParseError("tid is empty")
    if not code:
        raise ToonParseError("code is empty")

    nid = _int_field("nid", positive=True)
    optional_int: dict[str, int | None] = {"season": None, "ep": None}
    for name in ("season", "ep"):
        if name in found:
            optional_int[name] = _int_field(name, positive=True)

    ep_title = found.get("ep_title", "").strip() or None

    def _float_field(name: str) -> float | None:
        if name not in found:
            return None
        try:
            return float(found[name])
        except ValueError as exc:
            raise ToonParseError(f"{name} must be a number") from exc

    def _opt_int(name: str) -> int | None:
        if name not in found:
            return None
        try:
            return int(found[name])
        except ValueError as exc:
            raise ToonParseError(f"{name} must be an integer") from exc

    v2_dir = found.get("dir", "").strip() or None
    v2_rating = _float_field("rating")
    v2_pub = found.get("pub", "").strip() or None
    v2_src = found.get("src", "").strip() or None
    v2_likes = _opt_int("likes")
    v2_dislikes = _opt_int("dislikes")
    v2_country = found.get("country", "").strip() or None
    v2_msg_id = _opt_int("msg_id")

    if version >= 1:
        return ToonCaption(
            tid=tid,
            nid=nid,
            q=q,
            code=code,
            cid=_int_field("cid", positive=True),
            title=found["title"].strip(),
            ct=found["ct"].strip(),
            y=_int_field("y"),
            genre=found["genre"].strip(),
            lang=found["lang"].strip(),
            dur=_int_field("dur"),
            size=_int_field("size"),
            v=_int_field("v"),
            ts=_int_field("ts"),
            code_ig=found.get("code_ig"),
            code_tt=found.get("code_tt"),
            code_yt=found.get("code_yt"),
            code_tg=found.get("code_tg"),
            code_fb=found.get("code_fb"),
            season=optional_int["season"],
            ep=optional_int["ep"],
            ep_title=ep_title,
            dir=v2_dir,
            rating=v2_rating,
            pub=v2_pub,
            src=v2_src,
            likes=v2_likes,
            dislikes=v2_dislikes,
            country=v2_country,
            msg_id=v2_msg_id,
        )

    # Legacy minimal (pre-v1 POC posts)
    return ToonCaption(
        tid=tid,
        nid=nid,
        q=q,
        code=code,
        cid=nid,
        title=tid,
        ct="movie",
        y=0,
        genre="",
        lang="uz",
        dur=0,
        size=0,
        v=0,
        ts=0,
    )


def try_parse_toon_caption(text: str) -> ToonCaption | None:
    try:
        return parse_toon_caption(text)
    except ToonParseError:
        return None
