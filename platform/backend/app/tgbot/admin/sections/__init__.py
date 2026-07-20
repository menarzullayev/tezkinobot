"""The console's section package — importing it SELF-REGISTERS every section.

The shell (:mod:`app.tgbot.admin.panel`) imports :data:`SECTIONS` / :data:`SECTION_ROUTERS` from here; that import
runs the submodule imports below, and each submodule's module-level ``register(Section(...))`` / ``SECTION_ROUTERS
.append(router)`` populates the registry. So adding a section = a new ``admin/sections/<id>.py`` module + one import
line HERE — no edit to a shared list inside another module, so two section-builder agents never merge-conflict.

Order of the imports below is NOT load-bearing (nav order comes from ``Section.order``; router order among sections
does not matter because each section's callbacks are a disjoint ``getme:sec:<id>:*`` namespace). Keep it alphabetical.
"""

from .base import SECTION_ROUTERS, SECTIONS, PanelContext, Section, ordered_sections, register

# ── Section modules — importing each triggers its self-registration. Alphabetical. ────────────────────────────
from . import config  # noqa: E402,F401 — imported for its import-time register() side effect
from . import diagnostics  # noqa: E402,F401 — imported for its import-time register() side effect
from . import fleet  # noqa: E402,F401 — imported for its import-time register() side effect
from . import ledger  # noqa: E402,F401 — imported for its import-time register() side effect
from . import metrics  # noqa: E402,F401 — imported for its import-time register() side effect
from . import overview  # noqa: E402,F401 — imported for its import-time register() side effect
from . import slots  # noqa: E402,F401 — imported for its import-time register() side effect
from . import security  # noqa: E402,F401 — imported for its import-time register() side effect

__all__ = [
    "SECTIONS",
    "SECTION_ROUTERS",
    "PanelContext",
    "Section",
    "ordered_sections",
    "register",
]
