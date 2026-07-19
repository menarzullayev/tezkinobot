#!/usr/bin/env python3
"""Tezkino AI-Engineering setup validator (stdlib-only).

Har bir setup artefaktini tekshiradi. Biror check FAIL bo'lsa exit 1.
Bu — Sprint 0 rejasining "testi": tasklar bajarilgani sari checklar yashil bo'ladi.
"""

from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_AGENTS = {
    "program-manager",
    "backend",
    "streaming",
    "frontend",
    "telegram",
    "reviewer",
    "security",
    "integration",
    "devops",
}
DENY_MUST_CONTAIN = [
    "rm -rf",
    "git push --force",
    "git reset --hard",
    "alembic downgrade",
    "docker system prune",
]

results: list[tuple[bool, str]] = []


def check(ok: bool, label: str) -> None:
    results.append((bool(ok), label))


def parse_frontmatter(text: str) -> dict[str, str]:
    """Minimal `---`...`---` key: value parser (list qiymatlar xom string sifatida)."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    fm: dict[str, str] = {}
    for line in text[3:end].splitlines():
        if ":" in line and not line.lstrip().startswith("#"):
            key, _, val = line.partition(":")
            fm[key.strip()] = val.strip()
    return fm


def main() -> int:
    # 1) Governance + root hujjatlar mavjud
    required = [
        "CONSTITUTION.md",
        "PRODUCT.md",
        "ARCHITECTURE.md",
        "CLAUDE.md",
        "docs/process/definition-of-done.md",
        "docs/ai/agent-matrix.md",
        "docs/adr/ADR-001-core-separation.md",
    ]
    for rel in required:
        check((ROOT / rel).is_file(), f"exists: {rel}")

    # 2) CONSTITUTION 8 qoidaga ega
    con = ROOT / "CONSTITUTION.md"
    if con.is_file():
        rules = [
            ln
            for ln in con.read_text(encoding="utf-8").splitlines()
            if ln.strip()[:2].rstrip(".").isdigit() and ln.strip()[1] in ".)"
        ]
        check(len(rules) >= 8, f"CONSTITUTION.md >=8 qoida (topildi: {len(rules)})")

    # 3) settings.json valid JSON + allow + deny
    sj = ROOT / ".claude/settings.json"
    if not sj.is_file():
        check(False, "exists: .claude/settings.json")
    else:
        try:
            data = json.loads(sj.read_text(encoding="utf-8"))
            perms = data.get("permissions", {})
            allow = perms.get("allow", [])
            deny = " ".join(perms.get("deny", []))
            check(
                isinstance(allow, list) and len(allow) >= 3,
                f".claude/settings.json allow >=3 (topildi: {len(allow)})",
            )
            for pat in DENY_MUST_CONTAIN:
                check(pat in deny, f"settings deny qamraydi: {pat!r}")
        except json.JSONDecodeError as e:
            check(False, f".claude/settings.json valid JSON ({e})")

    # 4) 9 doimiy agent, valid frontmatter, noyob nom, pipeline marker
    agents_dir = ROOT / ".claude/agents"
    files = sorted(agents_dir.glob("*.md")) if agents_dir.is_dir() else []
    names: list[str] = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
        name = fm.get("name", "")
        check(
            bool(name) and len(fm.get("description", "")) >= 20,
            f"agent frontmatter to'liq: {f.name}",
        )
        check("Definition of Ready" in text, f"agent pipeline marker: {f.name}")
        if name:
            names.append(name)
    check(len(names) == len(set(names)), "agent nomlari noyob")
    check(
        set(names) >= EXPECTED_AGENTS,
        f"9 doimiy agent mavjud (yetishmaydi: {sorted(EXPECTED_AGENTS - set(names))})",
    )

    # Natija
    passed = sum(1 for ok, _ in results if ok)
    for ok, label in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    print(f"\n{passed}/{len(results)} check yashil")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
