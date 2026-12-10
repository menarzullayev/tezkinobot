"""Every API router in one place; app.main includes them from here."""

from app.modules.catalog.presentation.admin_catalog import router as admin_catalog_router
from .auth import router as auth_router
from app.modules.catalog.presentation.catalog import router as catalog_router
from .complaints import admin_router as admin_complaints_router
from .complaints import router as complaints_router
from app.modules.storage.presentation.files import router as files_router
from app.modules.storage.presentation.folders import router as folders_router
from .promo_admin import router as promo_admin_router
from .public_stream import router as public_stream_router
from .streaming import router as streaming_router
from .tv import router as tv_router

__all__ = [
    "admin_catalog_router",
    "admin_complaints_router",
    "auth_router",
    "catalog_router",
    "complaints_router",
    "files_router",
    "folders_router",
    "promo_admin_router",
    "public_stream_router",
    "streaming_router",
    "tv_router",
]
