#!/usr/bin/env python3
"""Contrast and completeness gate for the appearance-system skin stylesheets.

Parses platform/cinema/src/skins/*.css, extracts the --sk-* tokens declared for
every [data-skin="x"][data-theme="light|dark"] block, and checks:

  * every required token of docs/design/2026-11-13-appearance-system.md s1.1 exists
  * ink / bg >= 7, ink / surface >= 7 (and ink / each colour stop of a solid or
    gradient --sk-card-bg, composited over --sk-bg)
  * text-2 / bg >= 4.5, text-2 / surface >= 4.5
  * text-3 / bg >= 3
  * accent-ink / accent >= 4.5

Rules inside @media / @supports (e.g. the glass backdrop-filter upgrade) are merged
over the base block, and both the base ("fallback") and the merged ("enhanced")
token sets are checked. Stdlib only.

Usage:
  python scripts/skin_contrast.py            # check every skin, exit 1 on failure
  python scripts/skin_contrast.py --self-test  # prove the checker catches bad input
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKINS_DIR = REPO / "platform" / "cinema" / "src" / "skins"

REQUIRED = [
    # colour
    "bg", "surface", "surface-2", "ink", "text-2", "text-3", "line", "line-strong",
    "accent", "accent-ink", "accent-wash", "live", "scrim",
    # shape
    "radius-sm", "radius", "radius-lg", "border-w", "shadow-1", "shadow-2",
    "shadow-inset", "blur",
    # surface paint
    "card-bg", "backdrop",
    # type
    "font-display", "font-body", "font-mono", "display-weight", "display-tracking",
    "label-case",
]

# (foreground token, background token, minimum ratio)
PAIRS = [
    ("ink", "bg", 7.0),
    ("ink", "surface", 7.0),
    ("text-2", "bg", 4.5),
    ("text-2", "surface", 4.5),
    ("text-3", "bg", 3.0),
    ("accent-ink", "accent", 4.5),
]

SELECTOR_RE = re.compile(r'\[data-skin="([a-z0-9-]+)"\]\s*\[data-theme="(light|dark)"\]')

# ---------------------------------------------------------------- CSS parsing


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def split_top(s: str, sep: str) -> list[str]:
    """Split on `sep` outside parentheses."""
    out, depth, cur = [], 0, []
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == sep and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def parse_rules(s: str, conditional: bool, out: list) -> None:
    pos = 0
    while True:
        idx = s.find("{", pos)
        if idx < 0:
            return
        prelude = s[pos:idx].strip()
        depth, j = 1, idx + 1
        while j < len(s) and depth:
            if s[j] == "{":
                depth += 1
            elif s[j] == "}":
                depth -= 1
            j += 1
        body = s[idx + 1 : j - 1]
        pos = j
        if prelude.startswith("@"):
            if re.match(r"@(media|supports|layer)\b", prelude):
                parse_rules(body, True, out)
            # @keyframes / @property / @font-face carry no skin tokens
            continue
        decls = {}
        for d in split_top(body, ";"):
            if ":" not in d:
                continue
            k, v = d.split(":", 1)
            k = k.strip()
            if k.startswith("--sk-"):
                decls[k[5:]] = v.strip()
        out.append((prelude, decls, conditional))


def extract(css: str) -> dict:
    """-> {(skin, mode): {"base": {token: value}, "enhanced": {...}}}"""
    rules: list = []
    parse_rules(strip_comments(css), False, rules)
    result: dict = {}
    for prelude, decls, conditional in rules:
        for sel in split_top(prelude, ","):
            m = SELECTOR_RE.search(sel)
            if not m or not decls:
                continue
            slot = result.setdefault((m.group(1), m.group(2)), {"base": {}, "enhanced": {}})
            if not conditional:
                slot["base"].update(decls)
            slot["enhanced"].update(decls)
    for slot in result.values():  # enhanced = base + conditional overrides, in file order
        merged = dict(slot["base"])
        merged.update({k: v for k, v in slot["enhanced"].items()})
        slot["enhanced"] = merged
    return result


# ------------------------------------------------------------------- colours

NAMED = {"white": (255, 255, 255, 1.0), "black": (0, 0, 0, 1.0), "transparent": (0, 0, 0, 0.0)}
COLOR_RE = re.compile(
    r"#[0-9a-fA-F]{8}\b|#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3,4}\b|rgba?\([^)]*\)|hsla?\([^)]*\)|\b(?:white|black|transparent)\b"
)


def _num(tok: str, scale: float) -> float:
    tok = tok.strip()
    if tok.endswith("%"):
        return float(tok[:-1]) / 100.0 * scale
    return float(tok)


def parse_color(text: str):
    """-> (r, g, b, a) with channels 0..255, or None when not a plain colour."""
    t = text.strip().lower()
    if t in NAMED:
        return NAMED[t]
    if t.startswith("#"):
        h = t[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) not in (6, 8) or not re.fullmatch(r"[0-9a-f]+", h):
            return None
        r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
        a = int(h[6:8], 16) / 255.0 if len(h) == 8 else 1.0
        return (r, g, b, a)
    m = re.fullmatch(r"(rgba?|hsla?)\((.*)\)", t)
    if not m:
        return None
    parts = [p for p in re.split(r"[\s,/]+", m.group(2).strip()) if p]
    if len(parts) not in (3, 4):
        return None
    try:
        a = _num(parts[3], 1.0) if len(parts) == 4 else 1.0
        if m.group(1).startswith("rgb"):
            r, g, b = (_num(p, 255.0) for p in parts[:3])
        else:
            h = float(parts[0].replace("deg", ""))
            s, l = _num(parts[1], 1.0), _num(parts[2], 1.0)
            r, g, b = _hsl(h, s, l)
    except ValueError:
        return None
    return (r, g, b, max(0.0, min(1.0, a)))


def _hsl(h: float, s: float, l: float):
    h = (h % 360) / 360.0
    q = l * (1 + s) if l < 0.5 else l + s - l * s
    p = 2 * l - q

    def f(t):
        t %= 1.0
        if t < 1 / 6:
            return p + (q - p) * 6 * t
        if t < 1 / 2:
            return q
        if t < 2 / 3:
            return p + (q - p) * (2 / 3 - t) * 6
        return p

    return (f(h + 1 / 3) * 255, f(h) * 255, f(h - 1 / 3) * 255)


def composite(fg, bg):
    a = fg[3]
    return tuple(fg[i] * a + bg[i] * (1 - a) for i in range(3)) + (1.0,)


def luminance(c) -> float:
    def lin(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2])


def ratio(a, b) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# -------------------------------------------------------------------- checks


def check_block(skin: str, mode: str, variant: str, tokens: dict) -> list[tuple]:
    """-> list of failure rows (skin, mode, variant, check, detail)."""
    rows = []
    where = (skin, mode, variant)
    for name in REQUIRED:
        if name not in tokens or not tokens[name].strip():
            rows.append(where + (f"--sk-{name}", "missing"))
    if rows:
        return rows  # contrast needs the tokens; report completeness first

    bg = parse_color(tokens["bg"])
    if bg is None or bg[3] < 1.0:
        return [where + ("--sk-bg", f"must be an opaque plain colour, got {tokens['bg']!r}")]

    def solid(name):
        c = parse_color(tokens[name])
        if c is None:
            rows.append(where + (f"--sk-{name}", f"unparseable colour {tokens[name]!r}"))
            return None
        return composite(c, bg) if c[3] < 1.0 else c

    resolved = {n: solid(n) for n in ("bg", "surface", "ink", "text-2", "text-3", "accent", "accent-ink")}
    if any(v is None for v in resolved.values()):
        return rows
    # translucent text is judged on the surface it sits on, not the page
    for fg, back, minimum in PAIRS:
        f = resolved[fg]
        b = resolved[back]
        if f is None or b is None:
            continue
        if parse_color(tokens[fg])[3] < 1.0:
            f = composite(parse_color(tokens[fg]), b)
        r = ratio(f, b)
        if r < minimum:
            rows.append(where + (f"{fg} on {back}", f"{r:.2f}:1 < {minimum}:1  ({tokens[fg]} on {tokens[back]})"))

    # --sk-card-bg: every colour stop it paints, composited over the page, must carry ink
    stops = COLOR_RE.findall(tokens["card-bg"])
    for stop in COLOR_RE.finditer(tokens["card-bg"]):
        c = parse_color(stop.group(0))
        if c is None:
            continue
        b = composite(c, bg) if c[3] < 1.0 else c
        r = ratio(resolved["ink"], b)
        if r < 7.0:
            rows.append(where + ("ink on card-bg stop", f"{r:.2f}:1 < 7:1  ({stop.group(0)})"))
        r2 = ratio(resolved["text-2"], b)
        if r2 < 4.5:
            rows.append(where + ("text-2 on card-bg stop", f"{r2:.2f}:1 < 4.5:1  ({stop.group(0)})"))
    del stops
    return rows


def check_files(files: list[Path], expected_skins: list[str] | None = None):
    failures, count = [], 0
    for f in files:
        data = extract(f.read_text(encoding="utf-8"))
        skin_id = f.stem
        for mode in ("light", "dark"):
            slot = data.get((skin_id, mode))
            if slot is None:
                failures.append((skin_id, mode, "-", "block", f'no [data-skin="{skin_id}"][data-theme="{mode}"] block'))
                continue
            count += 1
            seen = set()
            for variant in ("base", "enhanced"):
                tk = slot[variant]
                key = tuple(sorted(tk.items()))
                if variant == "enhanced" and key in seen:
                    continue
                seen.add(key)
                failures.extend(check_block(skin_id, mode, variant, tk))
        stray = {k for k in data if k[0] != skin_id}
        for k in stray:
            failures.append((skin_id, k[1], "-", "block", f"file declares tokens for foreign skin {k[0]!r}"))
    return failures, count


def print_table(failures) -> None:
    header = ("skin", "mode", "variant", "check", "detail")
    rows = [header] + [tuple(str(c) for c in r) for r in failures]
    widths = [max(len(r[i]) for r in rows) for i in range(5)]
    for n, r in enumerate(rows):
        print("  ".join(c.ljust(widths[i]) for i, c in enumerate(r)))
        if n == 0:
            print("  ".join("-" * w for w in widths))


# ----------------------------------------------------------------- self-test

_GOOD = """
[data-skin="demo"][data-theme="light"] {
  --sk-bg: #ffffff; --sk-surface: #f5f5f5; --sk-surface-2: #eeeeee; --sk-ink: #111111;
  --sk-text-2: #333333; --sk-text-3: #666666; --sk-line: #dddddd; --sk-line-strong: #111111;
  --sk-accent: #1a56db; --sk-accent-ink: #ffffff; --sk-accent-wash: #dbe6fb; --sk-live: #d00;
  --sk-scrim: rgba(0, 0, 0, 0.5); --sk-radius-sm: 2px; --sk-radius: 4px; --sk-radius-lg: 8px;
  --sk-border-w: 1px; --sk-shadow-1: 0 0 0 0 transparent; --sk-shadow-2: 0 0 0 0 transparent;
  --sk-shadow-inset: 0 0 0 0 transparent; --sk-blur: 0px; --sk-card-bg: #f5f5f5;
  --sk-backdrop: none; --sk-font-display: serif; --sk-font-body: sans-serif;
  --sk-font-mono: monospace; --sk-display-weight: 600; --sk-display-tracking: 0;
  --sk-label-case: none;
}
[data-skin="demo"][data-theme="dark"] {
  --sk-bg: #000000; --sk-surface: #0a0a0a; --sk-surface-2: #141414; --sk-ink: #ffffff;
  --sk-text-2: #cccccc; --sk-text-3: #999999; --sk-line: #222222; --sk-line-strong: #ffffff;
  --sk-accent: #8ab4ff; --sk-accent-ink: #000000; --sk-accent-wash: #112244; --sk-live: #f55;
  --sk-scrim: rgba(0, 0, 0, 0.7); --sk-radius-sm: 2px; --sk-radius: 4px; --sk-radius-lg: 8px;
  --sk-border-w: 1px; --sk-shadow-1: 0 0 0 0 transparent; --sk-shadow-2: 0 0 0 0 transparent;
  --sk-shadow-inset: 0 0 0 0 transparent; --sk-blur: 0px; --sk-card-bg: #0a0a0a;
  --sk-backdrop: none; --sk-font-display: serif; --sk-font-body: sans-serif;
  --sk-font-mono: monospace; --sk-display-weight: 600; --sk-display-tracking: 0;
  --sk-label-case: none;
}
"""


def self_test() -> int:
    import tempfile

    def run(css: str):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "demo.css"
            p.write_text(css, encoding="utf-8")
            return check_files([p])

    ok = True

    fails, n = run(_GOOD)
    good_ok = not fails and n == 2
    print(f"[self-test] valid skin passes ................ {'ok' if good_ok else 'FAIL'}")
    ok &= good_ok

    missing = _GOOD.replace("--sk-live: #d00;", "", 1)
    fails, _ = run(missing)
    caught = any(r[3] == "--sk-live" and r[4] == "missing" for r in fails)
    print(f"[self-test] missing token is caught .......... {'ok' if caught else 'FAIL'}")
    ok &= caught

    low = _GOOD.replace("--sk-ink: #111111", "--sk-ink: #777777", 1)
    fails, _ = run(low)
    caught = any(r[3] in ("ink on bg", "ink on surface") for r in fails)
    print(f"[self-test] low-contrast ink is caught ....... {'ok' if caught else 'FAIL'}")
    ok &= caught

    badacc = _GOOD.replace("--sk-accent-ink: #ffffff", "--sk-accent-ink: #cccccc", 1)
    fails, _ = run(badacc)
    caught = any(r[3] == "accent-ink on accent" for r in fails)
    print(f"[self-test] low-contrast accent-ink caught ... {'ok' if caught else 'FAIL'}")
    ok &= caught

    noblock = _GOOD.split('[data-skin="demo"][data-theme="dark"]')[0]
    fails, _ = run(noblock)
    caught = any(r[3] == "block" for r in fails)
    print(f"[self-test] missing mode block is caught ..... {'ok' if caught else 'FAIL'}")
    ok &= caught

    # a conditional override that breaks contrast must be caught on the 'enhanced' variant
    sneaky = _GOOD + '@supports (backdrop-filter: blur(1px)) { [data-skin="demo"][data-theme="light"] { --sk-ink: #888888; } }'
    fails, _ = run(sneaky)
    caught = any(r[2] == "enhanced" and r[3].startswith("ink") for r in fails)
    print(f"[self-test] bad @supports override caught .... {'ok' if caught else 'FAIL'}")
    ok &= caught

    print("self-test:", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    if "--self-test" in argv:
        return self_test()
    files = sorted(SKINS_DIR.glob("*.css"))
    if not files:
        print(f"no skin stylesheets found in {SKINS_DIR}", file=sys.stderr)
        return 2
    failures, count = check_files(files)
    if failures:
        print_table(failures)
        print(f"\nFAILED: {len(failures)} problem(s) across {len(files)} skin file(s)")
        return 1
    print(f"PASSED: {count} (skin, mode) blocks across {len(files)} skins meet the contrast gate")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
