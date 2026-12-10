"""Viewer appearance values (layouts and skins): the one place the backend lists them.

Mirrors the frontend registries (platform/cinema/src/skins/registry.ts, layouts/index.ts); docs/design/
2026-11-13-appearance-system.md is the contract.
"""

LAYOUTS: tuple[str, ...] = ("classic", "afisha", "kod", "arxiv")
SKINS: tuple[str, ...] = (
    "native",
    "dashboard",
    "swiss",
    "flat",
    "material",
    "editorial",
    "neobrutalism",
    "terminal",
    "glass",
    "neumorphism",
    "clay",
    "aurora",
    "skeuomorphism",
)
DEFAULT_LAYOUT = "classic"
DEFAULT_SKIN = "native"
