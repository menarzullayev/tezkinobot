"""Admin console package — the ``/getme`` navigable, extensible dashboard + its self-registering sections.

Public surface for the dispatcher wiring (:func:`app.presentation.bot.build_dispatcher`):

* :data:`router` — the shell router (the ``/getme`` command + the nav/refresh callbacks). Kept as ``router`` so the
  legacy ``from .admincmd import router`` shim keeps working unchanged.
* :func:`build_admin_routers` — the shell router FOLLOWED BY every section's own router (the ``SECTION_ROUTERS`` each
  action-owning section appended to at import). The dispatcher includes them in this order, BEFORE the terminal
  fallback router, so a section callback is matched by its own router and never falls through to the fallback.
"""

from aiogram import Router

from .panel import router
from .sections import SECTION_ROUTERS


def build_admin_routers() -> list[Router]:
    """The shell router + every registered section router, in dispatcher-include order (shell first).

    Importing :mod:`app.presentation.bot.admin.panel` above already imported the sections package (self-registration), so
    :data:`SECTION_ROUTERS` is fully populated by the time this is called.
    """
    return [router, *SECTION_ROUTERS]


__all__ = ["build_admin_routers", "router"]
