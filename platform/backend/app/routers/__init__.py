"""
Router package initialization.
"""

from .files import router as files_router
from .folders import router as folders_router
from .streaming import router as streaming_router
from .auth import router as auth_router
from .tv import router as tv_router
from .public_stream import router as public_stream_router
from .catalog import router as catalog_router
from .admin_catalog import router as admin_catalog_router
from .promo_admin import router as promo_admin_router

__all__ = [
    "files_router",
    "folders_router",
    "streaming_router",
    "auth_router",
    "tv_router",
    "public_stream_router",
    "catalog_router",
    "admin_catalog_router",
    "promo_admin_router",
]
