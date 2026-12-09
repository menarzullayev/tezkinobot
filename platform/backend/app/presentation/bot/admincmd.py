"""Backward-compat shim — the admin ``/getme`` console moved to the :mod:`app.presentation.bot.admin` package.

Phase 1 of the 24-feature console build refactored the single flat ``/getme`` panel into an extensible, navigable
dashboard: the shell lives in :mod:`app.presentation.bot.admin.panel`, the sections in :mod:`app.presentation.bot.admin.sections`. This
module stays only so any pre-existing ``from app.presentation.bot.admincmd import router`` (e.g. an older dispatcher wiring)
keeps resolving. New code should import from :mod:`app.presentation.bot.admin`.
"""

from .admin import build_admin_routers, router

__all__ = ["build_admin_routers", "router"]
